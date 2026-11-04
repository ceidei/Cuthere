# 代理兼容

F8 采音与意见文件本身不依赖特定模型。代理需要访问同一台运行 Premiere 的电脑上的工程和工具目录，并能执行本地 Python/命令行（Windows 也可用 PowerShell）；视觉判断还取决于该代理所用模型与可用媒体工具。CLI 与文件契约在 macOS 上相同，只是路径不同（`~/Library/Application Support/Cuthere/`）。

| 入口 | 当前状态 |
|---|---|
| Codex 本地应用/CLI | 基础工作流已有中文播客实用记录；1.0 在 Windows 本地 Codex 桌面环境完成真实 F8 录音到按意见剪辑及宿主读回，详见[测试与兼容范围](RELEASE_STATUS.md) |
| 真实 Mac 上的 Cuthere/宿主 | 已在一台 Intel Mac（macOS 13.7.8、Premiere Pro 2024 24.3）完成实体按键、有效麦克风录音、自动保存和真实面板的自动修订保存（自动操作，不代表用户手动点击），以及目标绑定、一秒删改、读回与回退；这是一台机器的范围，不代表所有 Mac。Apple silicon 仍只有历史自动化 CI，没有实体硬件验收 |
| WorkBuddy 本地 | WorkBuddy 官方支持本地脚本与技能导入；Cuthere 的源码、CLI 与文件协议可供其使用。alpha.9 记录了一条真实 Windows 180 秒、25 fps、独立 A/B 麦样本的安装检查、分析、本地 ASR、三块文字稿审阅、5–6 秒音画区间删除、Premiere 读回与 checkpoint 回退；技术流程通过、`accepted:false`，不是整期播客、所有硬件或 Mac 验收。内置 `.agents/skills/cuthere/` 只覆盖已有意见批次的处理，不覆盖整期配置、初检、粗剪、A/B 分轨和文字稿审阅。完整操作见[WorkBuddy 用户指南](WORKBUDDY.md) |
| 其他本地代理 | 可按相同 CLI 与文件契约接手，逐个验收 |
| 仅云端沙箱 | 无法直接读取本地 CEP 文件桥，需另行建立本地执行器；本版本不提供远程传输 |

真实 Mac 的证据范围见[测试与兼容范围](RELEASE_STATUS.md)：录音保存、自动面板操作、转写准确、结构读回和最终听感是不同结果；自动面板测试不代表用户手动点击，也不证明所有 Mac 硬件或所有代理都适用。早期 Apple silicon CI 仍可作为历史自动化记录，但不能替代实体录音/按键/Premiere 验收。

WorkBuddy 可按其官方说明导入 `.agents/skills/cuthere/` 技能目录；如果技能被复制到独立目录，先向代理提供本工具源码/安装位置及工程目录。整个平台源码 ZIP 是安装包，不是 WorkBuddy 可上传的技能包；两者不要混称。整期播客需要把[WorkBuddy 用户指南](WORKBUDDY.md)和 Cuthere 工具目录一起交给代理，而不能声称现有 skill 已覆盖全部播客任务。

“发送本批意见”只生成文件包；`handoff` 只生成接手提示。两者都不会自动启动代理、创建聊天或发送消息。WorkBuddy 本地技能试用与连接器市场上架是不同交付，本版本不声称已经符合市场上架条件。

WorkBuddy 验收程序：在隔离的 25 fps 测试工程中，准备素材和转录 → 初检/粗剪 → 读取文字审阅请求并写逐块回应 → 明确短删除 dry-run → 新 candidate → 桥发布 → 读回 → 回退，再验证一条复杂中文意见，记录软件/模型版本与证据。通过后才能把该产品状态改为已验证。

官方依据（WorkBuddy 页面 2026-11-04 核对）：

- [Codex AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- [WorkBuddy 技能/添加与上传技能](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)
- [WorkBuddy 权限模式](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes)
- [WorkBuddy 创建任务](https://www.codebuddy.cn/docs/workbuddy/Create-Task)
