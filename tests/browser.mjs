// Chromium smoke test for the LAN page. Apple's translation menu requires an iPad.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {existsSync} from "node:fs";
import {mkdtemp, readFile, realpath, rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join, dirname} from "node:path";
import {createInterface} from "node:readline";
import {once} from "node:events";
import {setTimeout as delay} from "node:timers/promises";

const chrome = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const edge = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const executable = process.env.BROWSER_PATH || (existsSync(chrome) ? chrome : edge);
const profile = await mkdtemp(join(tmpdir(), "tw-browser-"));
const server = spawn(process.env.PYTHON || "python", ["-X", "utf8", "-u", "-c", String.raw`
import json, sys, tempfile
from pathlib import Path
from translation_workspace.network import LocalService, LOOPBACK
from translation_workspace.store import Store
with tempfile.TemporaryDirectory() as tmp:
    store = Store(Path(tmp) / 'test.sqlite3')
    service = LocalService(store, LOOPBACK, ports=(0,), poll_timeout=0.6)
    try:
        store.start_pairing()
        print(json.dumps([service.url, store.device_status()['code']]))
        for line in sys.stdin:
            command = json.loads(line)
            if 'automation' in command:
                store.save_settings({'auto_translate': command['automation']})
                result = store.settings()
            elif command.get('source'):
                result = store.create(command['source'])
            else:
                result = store.task(command['id'])
            print(json.dumps(result))
    finally:
        service.stop()
        store.db.close()
`], {stdio: ["pipe", "pipe", "inherit"]});
const lines = createInterface({input: server.stdout})[Symbol.asyncIterator]();
const browser = spawn(executable, [
  "--headless=new", "--no-first-run", "--no-default-browser-check",
  "--disable-background-networking", "--disable-crash-reporter", "--no-proxy-server",
  "--remote-debugging-address=127.0.0.1",
  "--remote-debugging-port=0", `--user-data-dir=${profile}`, "about:blank",
], {stdio: "ignore", windowsHide: true});
let socket;
let stopBrowser;

async function until(check, name) {
  const deadline = Date.now() + 10_000;
  let error;
  while (Date.now() < deadline) {
    try {
      const value = await check();
      if (value) return value;
    } catch (exc) { error = exc; }
    await delay(80);
  }
  throw new Error(name, {cause: error});
}

try {
  const [url, code] = JSON.parse((await Promise.race([
    lines.next(), delay(5000, {}, {ref: false}),
  ])).value);
  assert.equal((await fetch(url)).status, 200, "HTTP fixture did not serve its page");
  const port = await until(async () =>
    (await readFile(join(profile, "DevToolsActivePort"), "utf8")).split("\n")[0], "Browser did not launch");
  // Edge can put extension background pages ahead of the blank test tab.
  const tab = await until(async () => {
    const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    return targets.find(t => t.type === "page" && t.url === "about:blank");
  }, "Blank browser test tab did not open");
  socket = new WebSocket(tab.webSocketDebuggerUrl);
  await once(socket, "open");
  const replies = new Map();
  const navigationEvents = [];
  let sequence = 0;
  socket.addEventListener("message", event => {
    const reply = JSON.parse(event.data);
    if (reply.method === "Network.loadingFailed") navigationEvents.push(reply.params.errorText);
    if (reply.method === "Network.responseReceived") {
      const {status, url, mimeType} = reply.params.response;
      navigationEvents.push({status, url, mimeType});
    }
    const callback = replies.get(reply.id);
    if (callback) {
      replies.delete(reply.id);
      callback(reply);
    }
  });
  function cdp(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++sequence;
      const timeout = setTimeout(() => {
        replies.delete(id);
        reject(new Error(`Timed out: ${method}`));
      }, 5000);
      replies.set(id, reply => {
        clearTimeout(timeout);
        if (reply.error) reject(new Error(reply.error.message));
        else resolve(reply.result);
      });
      socket.send(JSON.stringify({id, method, params}));
    });
  }
  async function run(expression) {
    const reply = await cdp("Runtime.evaluate", {expression, returnByValue: true});
    if (reply.exceptionDetails) throw new Error(reply.exceptionDetails.exception?.description);
    return reply.result.value;
  }
  stopBrowser = () => socket.send(JSON.stringify({id: ++sequence, method: "Browser.close"}));
  async function control(command) {
    server.stdin.write(JSON.stringify(command) + "\n");
    return JSON.parse((await lines.next()).value);
  }
  async function shortcut(path, authorization, data) {
    const response = await fetch(new URL("/api/shortcut/" + path, url), {
      method: "POST", headers: {Authorization: authorization, "Content-Type": "application/json"},
      body: JSON.stringify(data),
    });
    assert.equal(response.status, 200);
    return response.json();
  }
  const offline = value => cdp("Network.emulateNetworkConditions", {
    offline: value, latency: 0, downloadThroughput: -1, uploadThroughput: -1,
  });
  const fill = text => run(`
    document.querySelector("#translation").value = ${JSON.stringify(text)};
    document.querySelector("#translation").dispatchEvent(new Event("input", {bubbles: true}));
  `);

  await cdp("Page.enable");
  await cdp("Network.enable");
  const navigation = await cdp("Page.navigate", {url});
  if (navigation.errorText) {
    throw new Error(JSON.stringify({navigation, navigationEvents}));
  }
  await until(() => run('document.querySelector("#pair-panel")?.hidden === false'), "Pair form did not open");
  await run(`document.querySelector("#code").value = "${code}";
    document.querySelector("#pair-form").requestSubmit();`);
  await until(() => run('document.querySelector("#status").classList.contains("online")'), "Pairing failed");

  const firstText = "第一段 🧪 <script>\n\n第二段";
  const first = await control({source: firstText});
  await until(() => run(`document.querySelector("#source").textContent === ${JSON.stringify(firstText)}`),
              "The first document did not arrive");
  const translation = "First paragraph 🧪\n\nSecond paragraph.";
  await fill(translation);
  const second = await control({source: "新的原文"});
  await until(() => run('!document.querySelector("#latest").hidden'), "New task indicator did not appear");
  assert.equal(await run('document.querySelector("#translation").value'), translation);
  assert.equal(await run('document.querySelector("#source").textContent'), firstText);

  await offline(true);
  await run('document.querySelector("#send").click()');
  await until(() => run('document.querySelector("#send").textContent === "等待发送"'), "Outbox did not queue");
  assert.equal((await control({id: first.id})).completed_at, null);
  await offline(false);
  await until(async () => (await control({id: first.id})).completed_at, "Outbox did not retry");
  await until(() => run('/已送达|已保存在电脑/.test(document.querySelector("#message").textContent)'),
              "The browser did not acknowledge delivery");
  assert.equal((await control({id: first.id})).translation, translation);
  assert.equal((await control({id: second.id})).completed_at, null);

  await run('document.querySelector("#latest").click()');
  await until(() => run('document.querySelector("#source").textContent === "新的原文"'), "New task did not open");
  await fill("Draft preserved after reload.");
  await cdp("Page.reload");
  await until(() => run('document.querySelector("#translation").value === "Draft preserved after reload."'),
              "Draft did not survive reload");
  for (const [width, height, scheme] of [[1024, 768, "light"], [768, 1024, "dark"], [560, 850, "dark"]]) {
    await cdp("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile: true});
    await cdp("Emulation.setEmulatedMedia", {features: [{name: "prefers-color-scheme", value: scheme}]});
    assert.equal(await run('document.documentElement.scrollWidth <= innerWidth'), true);
    assert.equal(await run(`matchMedia("(prefers-color-scheme: ${scheme})").matches`), true);
  }
  await control({automation: true});
  await until(() => run('!document.querySelector("#shortcut-settings").hidden'), "Shortcut setup did not appear");
  await run('document.querySelector("#shortcut-settings").open = true; document.querySelector("#create-shortcut-key").click()');
  const authorization = await until(() => run('document.querySelector("#shortcut-key").value'), "Shortcut key did not appear");
  assert.equal(await run('document.querySelector("#claim-url").value'), new URL("/api/shortcut/claim", url).href);
  const auto = await control({source: "苹果翻译流程样本。"});
  await until(() => run('!document.querySelector("#latest").hidden'), "Automatic task did not arrive");
  await run('document.querySelector("#latest").click()');
  await until(() => run('!document.querySelector("#run-shortcut").hidden'), "Shortcuts launcher did not open");
  assert.equal(await run('document.querySelector("#run-shortcut").getAttribute("href")'),
               "shortcuts://run-shortcut?name=Translation%20Workspace&input=text&text=" + auto.id);
  const claimed = await shortcut("claim", authorization, {task_id: auto.id});
  assert.equal(claimed.source, auto.source);
  await until(() => run('document.querySelector("#task-status").textContent === "翻译中"'), "Running status did not appear");
  const result = await shortcut("result", authorization, {
    id: claimed.id, attempt: claimed.attempt, translation: "Fixture result for the Apple Translate workflow.",
  });
  assert.equal(result.status, "completed");
  await until(() => run('document.querySelector("#task-status").textContent === "翻译完成"'), "Completion status did not appear");
  assert.equal(await run('document.querySelector("#source").textContent'), auto.source);
  assert.equal(await run('document.querySelector("#translation").value'),
               "Fixture result for the Apple Translate workflow.");
  console.log("Browser: manual flow, Shortcuts setup and simulated round trip, offline retry and layout passed.");
} finally {
  if (socket?.readyState === WebSocket.OPEN && stopBrowser) {
    stopBrowser();
    await delay(500);
  }
  socket?.close();
  server.stdin.end();
  if (browser.exitCode === null && browser.signalCode === null) {
    const exited = once(browser, "exit");
    browser.kill();
    await Promise.race([exited, delay(2500, {}, {ref: false})]);
  }
  const checkedProfile = await realpath(profile);
  if (dirname(checkedProfile) === await realpath(tmpdir())) {
    await rm(checkedProfile, {recursive: true, force: true, maxRetries: 8, retryDelay: 100}).catch(error => {
      console.warn("Temporary browser profile could not be removed:", error.message);
    });
  }
}
