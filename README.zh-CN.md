# Cuthere · 剪这儿

**先粗剪播客、审阅文字剪辑稿，再在 Premiere 里说出修改意见。**

按住录音快捷键说话，松开后自动保存录音、转写和时间线位置。提完一批意见，交给本地 Codex 等智能体，结合工程与音视频内容生成新的剪辑版本。

当前版本：**1.1.0-alpha.9（实验性候选）**，Windows **1.0.1** 仍为稳定版。alpha.9 的验证是 Windows 真实素材的 180 秒、25 fps、单机位、独立 A/B 麦样本（非整期/全部硬件）；使用已有安装面板，清洁命令行安装另有记录。录音工作流已在真实 Mac 硬件上验证（alpha.8 历史 Intel 记录），alpha.9 未新增 Mac 实测。转写误识别和主观取舍仍需人工判断，完整范围见[测试与兼容范围](docs/RELEASE_STATUS.md)。[Windows 稳定版](https://github.com/ceidei/cuthere/releases/latest) · [播客预览版 · Windows / macOS](https://github.com/ceidei/cuthere/releases/tag/v1.1.0-alpha.9) · [测试与兼容范围](docs/RELEASE_STATUS.md) · [English README](README.md)

## 功能

- **播客粗剪**：对齐一个机位和一至两个麦克风，保留 A/B 发言证据与原片、新片的时间对应。
- **自动审阅文字剪辑稿**：让智能体结合带时间的对白检查取舍，核验返回结果，保留待确认问题。

- **边看边提意见**：按住录音、松开保存，关联播放头、所选片段或时间区间。
- **自己的录音键**：Windows 默认 **F8**，macOS 默认 **右 Option**；也可换成其他支持的功能键、字母、数字或组合。面板里能改，本地智能体也能用 `cuthere shortcut set ...` 改，两者共用同一份设置。
- **自动转写**：在本机将语音转成文字，支持回听和修订。
- **批量交给智能体**：保留每条意见的录音、文字和位置，方便统一处理。
- **按意见改片**：智能体结合工程、相关音视频和上下文制定修改方案，调用编辑工具生成新版本。
- **保留原片**：使用新的工作工程与序列，支持结果核对和恢复。

意见可以涉及声音、画面或音画关系。具体能完成的修改取决于所用智能体、可读取的媒体和可执行的编辑动作，详见[智能体工作流](docs/AGENT_WORKFLOW.md)。

## 1.1.0-alpha.9 修复

- **Windows 安装和原生媒体更顺**：Windows 包使用固定的依赖清单；24-bit extensible PCM WAV 可直接读取，不需要先转格式。
- **时间和区间修改更可靠**：负预录与跨边界段落落在真实 master 时钟上，拆段删除保留来源覆盖，不再丢原段身份。
- **审阅交接更安全**：模型审阅不能清掉当前技术阻断；预览和最终发布重新检查当前证据，拆段文字也明确标为原段上下文，不冒充逐词片段。

## 安装

### 环境要求

| 组件 | 要求 |
|---|---|
| 操作系统 | Windows 10/11 |
| 剪辑软件 | 支持 CEP 扩展的 Adobe Premiere Pro；已测试 25.6.4 |
| Python | 3.11，包含 `py` 启动器 |
| 媒体处理 | FFmpeg，供智能体处理和检查音视频 |
| 智能体 | 可访问本机文件并执行命令的 Codex 或其他本地智能体 |

### 交给本地智能体安装

使用播客粗剪和文字剪辑稿审阅，请下载 [1.1.0-alpha.9 实验版](https://github.com/ceidei/cuthere/releases/tag/v1.1.0-alpha.9)中对应系统的源码安装包。解压后，把文件夹交给能够读取本机文件、运行命令的智能体，发送：

> 请阅读 README.md，帮我安装 Cuthere，准备转写模型，并检查录音、转写和 Premiere 连接。使用独立测试工程验证，保留现有工程和插件备份。

按提示保存当前工作、重启 Premiere、选择麦克风，并用默认快捷键（Windows 为 F8）试录一次。首次安装需要联网下载依赖和转写模型。

### 手动安装

在解压目录运行 PowerShell：

```powershell
# 查看安装计划
.\install.ps1
# 安装并下载默认转写模型
.\install.ps1 -Apply -DownloadModel
```

已有模型缓存时可省略 `-DownloadModel`。安装后重启 Premiere，打开 **窗口 → 扩展 → Cuthere · 剪这儿**，等待录音助手与剪辑连接就绪。部分 Premiere 版本将菜单显示为“扩展（旧版）”。

安装器使用当前用户的独立 Python 环境，并备份已有安装。当前版本以未签名的 CEP 扩展提供，安装时会启用相应的开发扩展加载设置。[卸载与恢复](docs/TROUBLESHOOTING.md#卸载与恢复)

### macOS（实验性）

候选源码包解压后，在包含 `install.sh` 的目录运行：

```bash
unzip cuthere-1.1.0-alpha.9-macos-source.zip -d cuthere-1.1.0-alpha.9-macos-source
cd cuthere-1.1.0-alpha.9-macos-source

./install.sh --check-only   # 检查 Python 3.11、FFmpeg、CEP 目录、磁盘与主机范围
./install.sh                # 默认：只打印计划，不写盘
./install.sh --apply        # 为当前用户安装
```

本候选支持 **Apple silicon（arm64）且系统为 macOS 14 或更新版本** 的 Mac，并提供 **macOS 13.0 或更新版本的 Intel（x86_64）条件兼容配置**（使用独立的依赖锁定文件）。安装器按 CPU 选择配置，并在写入任何文件之前拒绝不支持的 CPU 或系统版本。权限、功能键冲突与排查见 [docs/MACOS.md](docs/MACOS.md)。

本源码树中的安装器默认同时写入 **CEP 11（Premiere Pro 2024）** 与 **CEP 12（Premiere Pro 2025）** 的开发扩展加载设置，覆盖两个版本所需的加载设置；面板不出现仍可能有其他原因。`./install.sh --apply --cep-version 11`（或 `12`）可只改其中一个。

旧版 **1.1.0-alpha.6** 安装包默认只写 CEP 12。如果仍在 Premiere Pro 2024 中使用该包，可运行其安装器 `./install.sh --apply --cep-version 11`，或执行 `defaults write com.adobe.CSXS.11 PlayerDebugMode -string 1`。当前安装器会同时设置两项。随后完整退出（⌘Q）并重新打开 Premiere。

录音无论用录音快捷键还是面板自己的“开始/停止”按钮，都需要 macOS 的**麦克风**权限。按住说话还需要系统为按键监听要求的权限——通常是**辅助功能**，部分系统还会要求**输入监控**。缺少按键监听权限时，面板按钮仍可录音；缺少麦克风权限时则无法录音。Cuthere 不能代替用户授权，请按系统提示或面板“连接诊断”中请求的权限授予。

macOS 默认为**右 Option**（面板显示“右 Option”），F8/F9 仍可用，旧的 F9 选择会被沿用一次。macOS 的按键监听只观察、不拦截，因此 Premiere 或系统已占用的键仍会照常执行原动作，请选一个空闲的键。支持范围、左右 Option 的区别，以及“单独修饰键”的唯一限制见 [docs/MACOS.md](docs/MACOS.md)。

## 使用

1. 打开已保存的 Premiere 工程，并打开 Cuthere 面板。
2. 播放或停在需要修改的位置，按住录音快捷键（Windows 默认 F8，macOS 默认右 Option）说出意见，松开保存。
3. 回听并校对文字，继续记录其他意见。
4. 点 **发送本批意见**，在工具目录生成交接说明：

   ```powershell
   .\f8.ps1 handoff --project-root 'D:\Projects\Example'
   ```

5. 把命令返回的 `AGENT_HANDOFF.md` 路径交给本地智能体，告诉它：**“意见提完了，请按这批意见修改，生成新版本并核对结果。”**

也可以自己改键，或让智能体代改：

```powershell
cuthere shortcut show                  # 当前生效的按键、来源与诊断
cuthere shortcut set "Ctrl+Shift+K"    # 与打开的面板共用同一份设置
cuthere shortcut reset                 # 恢复 F8 / 右 Option
```

真实按键和麦克风仍需本机手动按一次确认；命令成功只证明设置已保存并被读回。

`--project-root` 为当前 `.prproj` 所在文件夹。智能体先列出修改计划，再处理意见。剪辑时请保持 Cuthere 面板打开。

“发送本批意见”会生成本地意见包；接下来需要在智能体中发出修改指令。录音和转写默认在本机处理，交给智能体后的数据处理方式取决于所选产品与模型。

## 支持范围

- **已测试流程**：Windows 11、Premiere Pro 25.6.4、Python 3.11、Codex 桌面应用；覆盖录音、自动转写、意见交接、剪辑写回、结果核对与恢复。
- **WorkBuddy 样本范围**：真实素材的 180 秒、25 fps、一个机位、独立 A/B 麦 Windows 样本，完成安装检查、分析、本地 ASR、文字稿审阅、音画区间删除、Premiere 导入读回与 checkpoint 回退。使用已有安装面板；清洁命令行安装另有记录。完整范围见[测试记录](docs/RELEASE_STATUS.md)。
- **内置固定命令**：25 fps 普通序列中，最长 10 秒的明确区间删除。样本里的 5–6 秒切点只是机制测试，不是节目编辑建议。
- **复杂意见**：由智能体检查相关音视频、制定方案并调用工具处理，完成后需要审片核对。
- **其他智能体**：提供通用文件与命令行交接方式；WorkBuddy 已有一条 Windows 样本路径记录，不等同于所有产品的完整验收。见[兼容说明](docs/AGENT_COMPATIBILITY.md)。

语音转写可能有误，请先校对。其他帧率、复杂效果、嵌套、多机位及变速工程需要单独验证。完整测试范围见[测试记录](docs/RELEASE_STATUS.md)。后续版本计划完善镜头分析、素材检索与跨镜头剪辑规划，见[更新记录](CHANGELOG.md)。

## 帮助与贡献

- [安装与运行排查](docs/TROUBLESHOOTING.md)
- [智能体工作流](docs/AGENT_WORKFLOW.md)
- [开发与测试](docs/DEVELOPMENT.md)
- [反馈问题](https://github.com/ceidei/cuthere/issues)

反馈时请附软件版本、复现步骤、预期与实际结果。分享日志前请移除个人路径、客户信息和密钥。

## 许可

[MIT](LICENSE)。Premiere、智能体产品及第三方依赖分别遵循各自条款。本项目为独立第三方扩展。详见[许可证与隐私说明](docs/LICENSING_AND_PRIVACY.md)和[第三方组件](THIRD_PARTY_NOTICES.md)。

## 剪辑整期播客

从[播客快速开始](docs/podcast/README.zh-CN.md)进入：配置素材与转写来源，分析、粗剪、审阅文字稿，再导入新的 Premiere 工作序列，录音提意见并生成修订版本。

用 **WorkBuddy** 操作请看[WorkBuddy 用户指南](docs/WORKBUDDY.md)：分清安装、初检/粗剪、双麦、文字稿审阅和 Premiere 交接。WorkBuddy 可使用 Cuthere 的文件与命令协议，但它的整期实机验收仍未完成，不等同于 Cuthere 自身的真实 Mac 证据。

目前支持 25 fps、一个逻辑机位（可分段）、一至两个麦克风，输出分轨为 48 kHz、24-bit PCM。旧版确定性意见执行器的 10 秒区间限制与播客流程分开。

不要求使用 Codex。WorkBuddy、Hermes 等能读写本地文件、运行命令的智能体可以使用同一接口，各产品的实测范围见[兼容说明](docs/AGENT_COMPATIBILITY.md)。全素材库视觉理解与检索属于另外的 2.0 工作。

转写在本地执行；交给智能体后，文字如何处理取决于它配置的服务。识别不确定的内容先回听、保存文字修订，再用于剪辑。升级时保留原有模型选择；Windows Premiere 2024 的安装参数为 `-CepVersion 11`。
