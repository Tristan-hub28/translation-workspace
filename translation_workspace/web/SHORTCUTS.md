# iPad 快捷指令配置

已生成经过签名的 Translation Workspace.shortcut，安装时只需要两个配置项。Windows 服务、授权和任务状态已在本机测试。iPad 上的导入、授权提示、动作执行和回传仍待真机验收。

Windows 核对专用密钥与任务批次。翻译引擎来源以苹果发布说明与 iPad 上所选的动作核对。

## 直接导入

1. Windows 启动最新版工作台，在「设置」打开「自动翻译」。iPad 在同一 Wi-Fi 打开已配对的 Safari 页面。展开「配置苹果快捷指令」，点「下载已签名的快捷指令」。
2. 在同一区域点「生成 / 重置密钥」。保留网页供抄填，避免重复生成导致授权失效。
3. 在 iPad 的「文件 → 下载项」打开 Translation Workspace.shortcut，按系统提示添加。如果已有同名快捷指令，可先把旧版改名。
4. 填第一个问题「电脑地址」，使用配对网页显示的完整值，包含 http:// 和端口。填第二个问题「快捷指令授权值」，使用网页的完整 Authorization 值，包含 Bearer 和空格。8 位配对码用于 Safari 网页配对。
5. Windows 发送一段新的中文。iPad 回到 Safari 点「用快捷指令翻译」。首次运行时查看系统提示，允许快捷指令访问你的电脑地址。检查原文仍在左栏，英文出现在右栏。若也想用主屏幕小组件，再发送新任务并点一次小组件。

签名服务只收到空白模板。实际电脑地址和授权值在 iPad 添加快捷指令时填写。开发者若需重建文件，可用 shortcuts 目录中的 Cherri 源文件重新编译，或用 Apple 在 macOS 提供的 `shortcuts sign` 对未签名模板签名。分发文件应保持两个导入问题为空。苹果分享与签名说明 https://support.apple.com/zh-cn/guide/shortcuts-mac/apd455c82f02/mac

## 无法导入时的配置方式

若 iPadOS 27 或更新版本的快捷指令编辑器显示「描述快捷指令」，可以打开同一工作台地址的 /shortcut-draft，复制整段描述并在编辑器里生成。生成后核对两个请求及苹果「翻译文本」动作，再在开头两个「文本」动作填电脑地址和授权值。Apple 智能可用性取决于机型和系统设置。苹果说明 https://support.apple.com/zh-hans/guide/shortcuts/apd84c576f8c/10.0/ios/27

### 1. 准备 iPad 和电脑

1. 使用 iPadOS 15.4 或更新版本。苹果自 15.4 起将系统「快捷指令」里的「翻译文本」切换至 Apple Translate。选择快捷指令自带的「翻译文本」（Translate Text）动作。若系统列出旧版 Microsoft 动作或其他 App 的动作，请跳过它们。苹果发布说明 https://support.apple.com/zh-cn/106430
2. Windows 打开「设置」中的「自动翻译」。iPad 使用同一可信 Wi-Fi，在 Safari 打开「设备管理」显示的地址并配对。
3. 在 iPad 配对网页展开「配置苹果快捷指令」，点「生成 / 重置密钥」。这次生成会替换旧密钥。暂时保持网页打开，将显示的两个 URL 和完整 Authorization 值填入下方动作。授权值包含 Bearer 和一个空格。
4. 首次试跑若出现本地网络访问或连接电脑地址的提示，请仅允许当前这台受信任的电脑。也可在 iPad「设置 → 隐私与安全性 → 本地网络」检查权限。苹果权限说明 https://support.apple.com/zh-cn/102229

需要测试离线能力时，先在 iPad「设置 → App → 翻译」下载中文和英文，按所用版本开启「设备端模式」或相应的始终在设备上翻译选项，再在能访问电脑的无互联网局域网执行一次实际翻译。离线能力以目标 iPad 的测试结果为准。苹果设置说明 https://support.apple.com/zh-cn/guide/ipad/ipade986d147/ipados

### 2. 手动创建并配置快捷指令

打开 iPad 的「快捷指令」，按「＋」创建，名称填 Translation Workspace，保留中间的空格。按顺序添加以下动作。动作的中文名称可能随系统版本略有差异。

#### 选择要翻译的任务

1. 添加「如果」（If），条件设为「快捷指令输入」有任何值。点变量栏或「选择变量」插入「快捷指令输入」，无需读取剪贴板。
2. 在「如果」分支，用「设定变量」（Set Variable）把快捷指令输入存为变量「任务选择」。
3. 在「否则」分支，添加「文本」（Text），填入 latest，然后把此文本设为同一个变量「任务选择」。
4. 在「结束如果」下面，添加「获取 URL 内容」（Get Contents of URL）。地址填网页的「领取任务 URL」，即电脑地址加 /api/shortcut/claim。展开「显示更多」，把方法设为 POST、请求正文设为 JSON。添加下面的标头与正文。

   标头
   - Authorization → 网页显示的完整授权值
   - Content-Type → application/json

   JSON 正文
   - task_id（文本）→ 变量「任务选择」

5. 用「从输入获取字典」（Get Dictionary from Input）转换刚才的响应，把得到的字典设为变量「任务回执」。用「获取字典值」（Get Dictionary Value）从这个字典读取 status。
6. 添加「如果」，判断 status 是否等于 claimed。其他状态可直接停止。empty 表示没有待领任务，busy 表示已有任务在运行，disabled 表示电脑关闭了自动翻译。

#### 翻译并回传

在 status 等于 claimed 的分支中，添加下列动作。

1. 用三个「获取字典值」分别从同一个「任务回执」读取 id、attempt、source。分别用「设定变量」命名为「任务 ID」「翻译批次」「中文原文」。每次都在动作的字典输入里明确选择「任务回执」。
2. 添加系统「翻译文本」（Translate Text）。输入选变量「中文原文」，源语言选择简体中文（部分版本显示为普通话或中文），目标语言明确选英语。把动作输出设为变量「英文译文」。
3. 添加「获取 URL 内容」。地址填网页的「回传译文 URL」，即电脑地址加 /api/shortcut/result。方法设为 POST、请求正文设为 JSON，标头与领取时相同。新增三个文本字段。

   - id → 变量「任务 ID」
   - attempt → 变量「翻译批次」
   - translation → 变量「英文译文」

4. 可选。在回传后用「获取字典值」检查响应的 status。completed 表示电脑上该任务已完成。failed 表示译文为空或无效。stale 表示任务已删除或此前的尝试已被替换。可以只对后两种状态显示通知。
5. 结束「如果」后保存。成功流程无需添加「拷贝至剪贴板」「打开 App」或「显示结果」动作。

如翻译动作能结束但输出为空，回传空文本会让电脑立即显示「翻译失败」。若 iPadOS 因权限、语言下载或翻译错误中止了整条快捷指令，电脑约 3 分钟后会将迟迟未回传的任务标为失败。可在配对网页点「重试苹果翻译」，也可使用同页的手动译文框。

苹果的快捷指令 API 请求配置说明 https://support.apple.com/zh-cn/guide/shortcuts/apd58d46713f/ios

## 3. 平时使用和可触发范围

- 网页入口。在 Windows 发送一条新原文后，在已配对的 Safari 页面点「用快捷指令翻译」。网页通过苹果公开的 URL 方案启动快捷指令，只传任务 ID。翻译结束后由快捷指令直接回传，Windows 会更新右栏。首次打开时 Safari 或快捷指令可能要求系统确认。URL 方案说明 https://support.apple.com/zh-cn/guide/shortcuts/apd624386f42/ios
- 主屏幕入口。将 Translation Workspace 加进快捷指令小组件或添加到主屏幕。轻点一次会领取最新一条等待自动翻译的任务。该入口也可用于避免 Safari 反复提示打开快捷指令。苹果小组件说明 https://support.apple.com/zh-cn/guide/shortcuts/apd029b36d05/ios
- 可选个人自动化。可以在「快捷指令 → 自动化」选择加入你家中的 Wi-Fi 或每天固定时刻，添加「运行快捷指令」并选择 Translation Workspace。若你的版本提供「立即运行」，可启用并在真机确认。它只在选定事件发生时尝试领取新任务。苹果公开的个人自动化没有「收到 Windows 局域网任务」这个触发条件，锁屏和后台表现也需按目标 iPad 实测。触发条件说明 https://support.apple.com/zh-cn/guide/shortcuts/apde31e9638b/ios
- 切换模式。关闭 Windows 的「自动翻译」会停止领取。已经开始的翻译仍可回传。新发送的任务走手动模式。手动已完成的译文不会被稍后到达的自动结果替换。
- 换地址或撤销。Windows 的 IP 或端口变更时，更新快捷指令里的两个 URL。重新配对、断开配对或生成新密钥都会使旧的快捷指令密钥失效。含真实授权值的快捷指令请勿公开分享。

## 4. 真机验收

1. 用一段含中文标点与换行的公开样本文字做首次测试。Windows 应依次显示「等待翻译」「翻译中」「翻译完成」，右栏获得英文，左栏保持原文。短文本可能很快跨过中间状态。
2. 分别测试 Safari 按钮及主屏幕入口。核对没有手动复制译文、点击传回按钮或切回 Safari 的步骤。记下是否出现首次系统确认。
3. 单独测试翻译动作来源。检查动作是否是苹果系统「翻译文本」、语言是否设为中文到英文。若还要求设备端处理，用已下载的中英文语言包，在有局域网但无互联网的环境验证同一条流程。
4. 领取任务后中断快捷指令或 Wi-Fi，检查 Windows 出现「翻译失败」，重试可恢复。自动翻译运行期间手动提交时，以先完成并保存的译文为准。
5. 关闭自动翻译，用原来的 Safari 文本选取和英文输入框提交一条任务，确认手动模式工作。

## 如果目标 iPad 的快捷指令动作不可用

下一步可评估用 SwiftUI 与苹果 Translation Framework 编写一个 iPad App。iPadOS 18 起的 SwiftUI translationTask / TranslationSession 可以取得译文字符串，再经同一局域网接口回传。应用可在前台监听 Windows 新任务，并用系统界面处理首次下载语种。此备选方案需要 macOS、Xcode、应用签名和真实 iPad；即使采用原生 App，挂起或锁屏时的无条件即时执行也不属于可保证的系统能力。苹果官方示例 https://developer.apple.com/documentation/translation/translating-text-within-your-app
