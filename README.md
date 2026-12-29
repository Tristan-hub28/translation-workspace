# Translation Workspace v1.2.0

在 Windows 上整理待翻译的中文和收到的英文译文，在 iPad 上用苹果自带的翻译功能完成翻译。电脑与 iPad 在同一局域网内交接任务，历史保存在电脑上。

## 下载与启动

在 [GitHub Releases](https://github.com/Tristan-hub28/translation-workspace/releases/latest) 下载 Windows 10/11 x64 版本。安装版和免安装版都已内置 Python，任选一种即可。

- **安装版**　运行 `Translation-Workspace-Setup.exe`，按提示安装，从开始菜单打开。
- **免安装版**　将 `Translation-Workspace-Portable.zip` 完整解压到新文件夹，双击其中的 `Translation Workspace.exe`。
- **从源码运行**　安装 Python 3.10 或更新版本及 Tkinter 后，双击 [Start Translation Workspace.cmd](Start%20Translation%20Workspace.cmd)，或在项目目录运行 `python launch.py`。无需额外安装 Python 包。

### 从 v1.1.0 更新

1. 保存当前编辑，从系统托盘菜单退出翻译工作台。关闭窗口只会将程序收起到托盘。
2. 使用安装版时，先在 Windows「已安装的应用」中卸载旧版，再安装新版本。使用免安装版时，解压到新的文件夹。两种方式都会沿用当前 Windows 用户的历史记录和设置。
3. 启动后查看窗口标题中的版本号。已打开的 iPad 页面请先保存草稿，再刷新页面以加载新样式。

首次启动会在 `%LOCALAPPDATA%\Translation Workspace` 创建数据库及日志。程序没有开机自启动设置。

浅色外观采用浅蓝底色、圆角卡片和蓝色主按钮，也可切换深色模式。窄窗口下左侧导航会自动收起为图标。点侧栏底部的连接状态可进入「设备管理」。工作台会按显示器的 DPI 绘制字体和控件。若更新时程序已经在运行，请先保存未完成的编辑，从系统托盘退出后重新启动。无需调整 Windows 缩放比例。

## 连接 iPad

1. 使电脑与 iPad 加入同一个可信 Wi‑Fi。打开 Windows 工作台的「设备管理」。
2. 用 iPad 相机扫描二维码，在 Safari 中打开。也可以手动输入 Windows 显示的完整 `http://…` 地址。
3. 输入 Windows 显示的 8 位配对码。配对成功后，网页与电脑均会显示连接状态。配对码仅可成功使用一次，5 分钟内有效。
4. 换 iPad 时点击「刷新配对码」。新设备配对成功后，旧设备的访问凭据就会失效。点击「断开配对」可立即撤销已有凭据。

电脑会优先选择带默认网关的私有 IPv4 接口。若地址对应虚拟网卡，可在「设备管理」切换到当前 Wi‑Fi 或以太网。如果显示 `127.0.0.1`，页面仅能在电脑上用于测试。

## 翻译一段文字

1. 在 Word 选中中文，按下并松开 `Ctrl+Alt+T`。也可以把中文粘贴到工作台左栏，再点「发送原文」。
2. iPad 收到原文后，在 Safari 长按并选中要翻译的文字。在文本选取菜单中点「翻译」，选择英文，再点「拷贝翻译」。菜单中找不到「翻译」时，可查看更多选项。
3. 长按网页的「英文译文」输入框，粘贴译文并点「发送译文」。也可以在 iPad 上分屏打开苹果「翻译」App，手动拷贝原文与译文。
4. Windows 将译文显示在右栏。按 `Ctrl+Alt+V` 将最近完成的译文复制到剪贴板，然后按 `Ctrl+V` 粘贴进 Word 或 Obsidian。若要复制当前右栏中的修改，点「复制译文」。修改完可点「保存译文」。

苹果系统翻译菜单和语言可用性取决于 iPadOS 与所选语言。网页适用普通文本选择与手动粘贴。操作示例见 [Apple 的 iPad 文本翻译手册](https://support.apple.com/en-ie/guide/ipad/ipadb72416e7/ipados)。

## Apple Translate 快捷指令

如果升级前的工作台仍在运行，请先保存需要保留的编辑，再从系统托盘退出，然后双击启动入口。首次启动会升级本地数据库，保留原有历史和设置。

在 Windows「设置」打开「自动翻译」。在 iPad 配对网页展开「配置苹果快捷指令」，下载 [已签名的 Translation Workspace 快捷指令](shortcuts/Translation%20Workspace.shortcut)，并生成专用授权值。打开文件添加时只填写电脑地址和完整的 Authorization 值。安装后点网页「用快捷指令翻译」或点主屏幕的快捷指令。配置步骤和真机验收项见 [iPad 快捷指令配置](translation_workspace/web/SHORTCUTS.md)，也可在配对网页直接打开。

自动翻译默认关闭。开启后新发送的任务显示「等待翻译」，随后更新为「翻译中」「翻译完成」或「翻译失败」。手动模式随时可用。当前版本已在本机验证任务领取、回传和状态更新，真实 iPad 上的原生动作执行仍待验收。

## 编辑和查找

- **重新翻译**会创建新任务。可以在历史中重新打开此前的译文。
- **清空**会清空工作台的编辑区域。若要删除已保存的内容，请在「历史记录」中选择记录并确认删除。
- **历史记录**支持搜索中文原文或英文译文。选中记录可查看完成时间、复制译文或重新翻译。
- **设置**可选择跟随系统、浅色或深色，并修改快捷键。快捷键使用 Ctrl、Alt 或 Shift 与字母、数字或 F1–F11 的组合，例如 `Ctrl+Shift+F9`。
- iPad 正在编辑某条译文时，新原文仍会到达。点「查看最新任务」可以切换，稍后通过任务列表回到保留的草稿。
- 单个原文或译文最多支持 100,000 个字符。

## 断线与故障排查

- **断网时正在翻译**  
  iPad 将草稿保存在当前 Safari 网站的本地存储中。如果这时点击发送，网页会排队并在重连后补发。发送时若 Windows 已保存了同一提交，补发只会返回当前结果。Safari 清理网站数据或局域网地址变化时，建议先手动拷贝未发送的草稿。
- **地址打不开**  
  核对 Wi‑Fi 和设备管理中的 IP。部分访客或校园 Wi‑Fi 会隔离同一网络内的设备，可换到允许设备互访的可信网络。若受 Windows 防火墙或组织策略限制，请保持防火墙开启，并在符合组织策略时仅允许所显示 TCP 端口在可信专用网络内接收入站连接。
- **换网络后连接失效**  
  Windows 会定期检查网卡地址。地址变化时，请查看电脑端更新的二维码和 URL，在 Safari 中打开新地址并配对。
- **发出的选区为空**  
  确认 Word 正在前台并选中了正文。应用在你主动按下发送快捷键时发送一次复制操作，从更新后的 Windows 剪贴板读取选区。对于管理员权限运行的 Word 或无法模拟复制的窗口，可手动复制，再从工作台发送。
- **局域网安全**  
  配对验证用于限制设备访问。局域网传输使用 HTTP 明文，适合可信的 Wi‑Fi 或以太网。保持路由器端口转发关闭。Windows 本地历史是普通 SQLite 数据库，文件访问由当前 Windows 用户权限管理。

## 测试

| 本机验收项 | 结果 |
| --- | --- |
| Windows 启动 | 用交付的启动入口启动。确认当前局域网接口可以提供页面，并创建了本地 SQLite 数据库。 |
| Word 与 Windows 工作台 | 用真实 Word 测试选区发送。在应用缩到托盘时，用浏览器接口回传译文，然后用全局快捷键复制。核对了中文、英文、特殊字符和多段落。 |
| 工作台历史和显示 | 验证了保存、搜索、重启恢复及删除。Windows 四个页面在最小窗口下均通过浅色和深色布局检查。 |
| 浏览器同步 | 用 Chrome 测试配对、实时读取、草稿保留、断线补发以及多种屏幕尺寸下的浅色与深色布局。 |
| 二维码 | 用本机二维码解码器验证访问地址。真实 iPad 相机扫码仍待验证。 |
| 快捷指令接入 | 在 Windows 和 Chrome 中用模拟客户端验证领取、状态、去重、超时、密钥撤销、回传和手动备用流程。Apple Translate 执行与 Safari 跳转待真实 iPad 验收。 |

自动检查可从项目目录运行以下命令。Windows 桌面测试会注册快捷键、打开临时测试窗口并短暂使用剪贴板。

```powershell
python -m unittest discover -s tests -v
python -m tests.desktop_layout
python -m tests.windows_smoke
python -m tests.windows_smoke --word
node tests/browser.mjs
```

`--word` 需要安装桌面版 Word。浏览器测试使用已安装的 Chrome 或 Edge，可通过 `BROWSER_PATH` 指定路径。需要支持原生 WebSocket 的 Node.js（建议 22 或更新版本）。测试使用临时浏览器配置、本机回环地址及临时数据库。

### 真实 iPad 验收步骤

以下项目需要在实际 iPad 上验证。

| 项目 | 操作和预期结果 |
| --- | --- |
| 扫码和连接 | 让 iPad 加入同一 Wi‑Fi，相机扫码，在 Safari 打开并输入配对码。两端显示已连接。Safari 无痕窗口访问同一地址时应要求配对。 |
| 原生翻译 | 在 Windows Word 选中两段中文，用快捷键发送。确认 Safari 收到完整原文，长按选中文字，通过苹果系统菜单翻成英文，拷贝后粘贴到右栏。 |
| 分屏备用方式 | 通过苹果「翻译」App 翻译拷贝出的中文，将译文手动粘贴回 Safari。原网页中的中文应保持原样。 |
| 译文回传 | 点「发送译文」，Windows 应显示英文。按 Windows 的复制快捷键，把译文粘贴到 Word 或 Obsidian，核对段落与标点。 |
| 断线和草稿 | 录入译文后断开 iPad 的 Wi‑Fi，点发送，再重连原网络。等待状态恢复，确认 Windows 对应任务完成且历史中只有一条该任务。 |
| 横竖屏和外观 | 切换 iPad 横竖屏和系统浅色、深色，检查中文选区、键盘输入和发送按钮。 |

## 源码结构

| 路径 | 用途 |
| --- | --- |
| `launch.py` | Windows 启动、日志与数据目录 |
| `translation_workspace/desktop.py` | 工作台、历史、设备管理与设置 |
| `translation_workspace/windows.py` | Windows 全局热键、剪贴板与系统托盘 |
| `translation_workspace/network.py` | 局域网监听、配对验证和长轮询接口 |
| `translation_workspace/store.py` | SQLite 任务、配对凭据与首个译文提交 |
| `translation_workspace/qr.py` | 局域网访问地址二维码 |
| `translation_workspace/web/` | Safari 页面、任务状态与本地草稿 |
| `shortcuts/` | 已签名快捷指令、无凭据的源文件与可重签名模板 |
| `tests/` | 服务、浏览器与 Windows 验证 |
