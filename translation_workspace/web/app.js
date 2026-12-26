"use strict";

const get = id => document.getElementById(id);
const statusPill = get("status");
const source = get("source");
const editor = get("translation");
const tasks = get("tasks");
const send = get("send");
const latestButton = get("latest");
const message = get("message");
const tokenKey = "translation-workspace:device";
const draftsKey = "translation-workspace:drafts";
const activeKey = "translation-workspace:active";
const shortcutSetup = get("shortcut-settings");
const shortcutButton = get("run-shortcut");
const shortcutLabels = {waiting: "等待翻译", running: "翻译中", completed: "翻译完成", failed: "翻译失败"};

function read(key) {
  try { return localStorage.getItem(key) || ""; }
  catch { return ""; }
}

function write(key, value) {
  try { localStorage.setItem(key, value); return true; }
  catch { return false; }
}

let drafts;
try { drafts = JSON.parse(read(draftsKey)) || {}; }
catch { drafts = {}; }
let token = read(tokenKey);
let active = read(activeKey);
let pending = [];
let latest = "";
let task = null;
let online = false;
let automationEnabled = false;
let shortcutReady = false;
let loadNumber = 0;
let loading = false;
const sending = new Set();

function connection(label, connected = false) {
  online = connected;
  statusPill.textContent = label;
  statusPill.classList.toggle("online", connected);
}

function showPair(text = "") {
  token = "";
  write(tokenKey, "");
  get("workspace").hidden = true;
  get("pair-panel").hidden = false;
  get("pair-message").textContent = text;
  clearShortcutSetup();
  automationEnabled = shortcutReady = false;
  connection("未配对");
}

function showWorkspace() {
  get("pair-panel").hidden = true;
  get("workspace").hidden = false;
  connection("正在连接");
  render();
}

async function request(path, data, credential = token) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 25_000);
  const options = {cache: "no-store", signal: controller.signal, headers: {}};
  if (credential) options.headers.Authorization = "Bearer " + credential;
  if (data !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  try {
    const response = await fetch(path, options);
    const result = await response.json();
    if (!response.ok) throw Object.assign(new Error(result.error), {status: response.status});
    return result;
  } finally {
    clearTimeout(timeout);
  }
}

function updateButtons() {
  const draft = drafts[active];
  editor.readOnly = !active || loading || Boolean(task?.completed_at) || Boolean(draft?.outbox);
  send.disabled = !task || loading || Boolean(task.completed_at) || !editor.value.trim()
    || sending.has(active) || Boolean(draft?.outbox);
  send.textContent = sending.has(active) && online ? "正在发送…" : draft?.outbox ? "等待发送" : "发送译文";
  editor.placeholder = loading ? "正在读取任务…" : task ? "在这里粘贴英文译文" : "等待原文到达";
  get("paste-hint").textContent = task?.completed_at ? "任务已完成，可长按选中译文并拷贝。"
    : draft?.outbox ? "发送完成前，译文暂时只读。" : "长按粘贴译文，也可分屏使用苹果「翻译」。";
}

function clearShortcutSetup() {
  get("shortcut-key").value = "";
  get("shortcut-credentials").hidden = true;
  get("shortcut-message").textContent = "";
}

function renderShortcut() {
  shortcutSetup.hidden = !automationEnabled;
  const label = shortcutLabels[task?.status];
  get("auto-bar").hidden = !label;
  get("task-status").dataset.state = task?.status || "";
  get("task-status").textContent = label ? [label, task.error].filter(Boolean).join(" · ") : "";
  const canRun = automationEnabled && shortcutReady && online
    && (task?.status === "waiting" || task?.status === "failed");
  shortcutButton.hidden = !canRun;
  if (canRun) {
    shortcutButton.textContent = task.status === "failed" ? "重试苹果翻译" : "用快捷指令翻译";
    shortcutButton.href = "shortcuts://run-shortcut?name=Translation%20Workspace&input=text&text="
      + encodeURIComponent(task.id);
  } else {
    shortcutButton.removeAttribute("href");
  }
}

function render() {
  const options = [...pending];
  if (latest && !options.some(item => item.id === latest)) {
    options.push({id: latest, preview: "最新任务"});
  }
  if (active && !options.some(item => item.id === active)) {
    options.push({id: active, preview: task?.completed_at ? "已完成的任务" : "当前草稿"});
  }
  for (const id of Object.keys(drafts)) {
    if (!options.some(item => item.id === id)) options.push({id, preview: "保留的草稿"});
  }
  tasks.replaceChildren(...options.map(item =>
    new Option(item.preview.replace(/\s+/g, " ").slice(0, 40) || "翻译任务", item.id)));
  if (!options.length) tasks.add(new Option("等待电脑发送原文", ""));
  if (active) tasks.value = active;
  latestButton.hidden = !latest || latest === active;
  updateButtons();
  renderShortcut();
}

async function select(id) {
  const sequence = ++loadNumber;
  active = id;
  task = null;
  loading = Boolean(id);
  write(activeKey, id);
  message.textContent = "";
  const draft = drafts[id];
  source.textContent = id ? "正在读取原文…" : "在 Windows 上发送中文原文后，这里会自动显示。";
  source.classList.add("empty");
  editor.value = draft?.text || "";
  render();
  if (!id) return;
  try {
    const data = await request("/api/tasks/" + id);
    if (sequence !== loadNumber) return;
    task = data;
    source.textContent = data.source;
    source.classList.remove("empty");
    editor.value = drafts[id]?.text ?? data.translation;
    if (data.completed_at) message.textContent = drafts[id]
      ? "任务已完成。此处仍保留你的草稿，可长按拷贝。"
      : "译文已保存在电脑。";
  } catch (error) {
    if (sequence !== loadNumber) return;
    if (error.status === 401) return showPair(error.message);
    if (error.status === 404) {
      source.textContent = error.message;
      message.textContent = "可长按拷贝保留的译文。";
    } else {
      source.textContent = "暂时无法读取原文，连接恢复后会重试。";
      connection("正在重连");
      return;
    }
  }
  loading = false;
  render();
}

function saveDrafts() {
  if (!write(draftsKey, JSON.stringify(drafts))) {
    message.textContent = "浏览器无法保存草稿，刷新前请先手动拷贝译文。";
  }
}

async function flush(id) {
  const draft = drafts[id];
  if (!draft?.outbox || sending.has(id) || !token) return;
  sending.add(id);
  updateButtons();
  try {
    const result = await request("/api/tasks/" + id, {translation: draft.text});
    delete drafts[id];
    saveDrafts();
    if (id === active) {
      ++loadNumber;
      loading = false;
      task = result;
      editor.value = result.translation;
      message.textContent = "译文已送达 Windows。";
    }
  } catch (error) {
    if (error.status === 401) showPair(error.message);
    else if (error.status && error.status < 500) {
      draft.outbox = false;
      saveDrafts();
      if (id === active) message.textContent = error.message;
    } else {
      connection("正在重连");
      if (id === active) message.textContent = "译文已排队，连接恢复后会自动重试。";
    }
  } finally {
    sending.delete(id);
    render();
  }
}

async function follow(credential) {
  let cursor = "";
  let delay = 500;
  while (token === credential) {
    try {
      const state = await request("/api/state?cursor=" + encodeURIComponent(cursor), undefined, credential);
      if (token !== credential) return;
      connection("电脑已连接", true);
      if (state.pending) {
        cursor = state.cursor;
        const before = new Set(pending.map(item => item.id));
        pending = state.pending;
        latest = state.latest || "";
        automationEnabled = Boolean(state.automation_enabled);
        shortcutReady = Boolean(state.shortcut_ready);
        if (!automationEnabled) clearShortcutSetup();
        const current = pending.find(item => item.id === active);
        if (current && task && current.status) {
          task.status = current.status;
          task.error = current.error;
        }
        const newest = pending[0]?.id || latest;
        if (!active || (!drafts[active] && !sending.has(active) && newest && newest !== active
          && (!task || !before.has(newest) && pending[0]?.id === newest))) {
          await select(newest);
        } else if (active && (loading || !task || (!task.completed_at && before.has(active)
          && !pending.some(item => item.id === active)))) {
          await select(active);
        }
        render();
      } else if (loading && active) {
        await select(active);
      }
      for (const id of Object.keys(drafts)) await flush(id);
      delay = 500;
    } catch (error) {
      if (token !== credential) return;
      if (error.status === 401) return showPair(error.message);
      connection("正在重连");
      cursor = "";
      await new Promise(resolve => setTimeout(resolve, delay));
      delay = Math.min(delay * 2, 3500);
    }
  }
}

get("pair-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button");
  button.disabled = true;
  button.textContent = "配对中…";
  get("pair-message").textContent = "";
  try {
    const result = await request("/api/pair", {code: get("code").value}, "");
    token = result.token;
    write(tokenKey, token);
    get("code").value = "";
    showWorkspace();
    follow(token);
  } catch (error) {
    get("pair-message").textContent = error.status ? error.message : "暂时无法连接电脑，请检查 Wi-Fi。";
  } finally {
    button.disabled = false;
    button.textContent = "配对";
  }
});

get("create-shortcut-key").addEventListener("click", async event => {
  const button = event.currentTarget;
  if (shortcutReady && !window.confirm("生成新密钥会撤销旧密钥。是否继续？")) return;
  button.disabled = true;
  clearShortcutSetup();
  try {
    const result = await request("/api/shortcut/setup", {});
    get("shortcut-host").value = location.origin;
    get("claim-url").value = location.origin + "/api/shortcut/claim";
    get("result-url").value = location.origin + "/api/shortcut/result";
    get("shortcut-key").value = "Bearer " + result.token;
    get("shortcut-credentials").hidden = false;
    get("shortcut-message").textContent = "请将电脑地址与完整授权值填入快捷指令。刷新此页后会隐藏授权值。";
    shortcutReady = true;
    renderShortcut();
  } catch (error) {
    if (error.status === 401) return showPair(error.message);
    get("shortcut-message").textContent = error.status ? error.message : "连接未成功，请稍后再试。";
  } finally {
    button.disabled = false;
  }
});

tasks.addEventListener("change", () => select(tasks.value));
latestButton.addEventListener("click", () => select(latest));
editor.addEventListener("input", () => {
  if (!active || editor.readOnly) return;
  if (editor.value) drafts[active] = {text: editor.value, outbox: false};
  else delete drafts[active];
  saveDrafts();
  updateButtons();
});
send.addEventListener("click", () => {
  if (send.disabled) return;
  drafts[active] = {text: editor.value, outbox: true};
  message.textContent = online ? "正在发送译文…" : "正在等待连接…";
  saveDrafts();
  flush(active);
});

if (token) {
  showWorkspace();
  follow(token);
} else {
  showPair();
}
