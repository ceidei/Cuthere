# 代理兼容

Cuthere 的播客素材、时间码和文件/CLI 协议不依赖某个特定模型。助手需要在运行 Premiere 的同一台电脑上读取文件并执行本地命令；云端沙箱不能直接完成宿主读回。

| 入口 | 简明指南 | 当前范围 |
|---|---|---|
| WorkBuddy | [docs/WORKBUDDY.md](WORKBUDDY.md) | 有 alpha.9 Windows 真实素材 180 秒样本记录；整期实机验收仍未完成，完整范围见[测试与兼容范围](RELEASE_STATUS.md) |
| Hermes | [docs/HERMES.md](HERMES.md) | 可按本机文件/命令契约使用；技能安装后才有对应斜杠命令，未安装时可直接读取仓库技能文件 |
| Codex | [docs/CODEX.md](CODEX.md) | 仓库内 `.agents/skills/cuthere-podcast/` 可由 Codex 自动发现；有本地文件和宿主读回记录 |
| 其他本地代理 | 同一套 CLI/文件契约 | 逐个产品验收，不共享未验证的结论 |
| 仅云端沙箱 | — | 不能直接读本地 CEP 文件桥；本版不提供远程执行器 |

Mac 历史证据与最新未测范围：一台 Intel Mac（macOS 13.7.8、Premiere Pro 2024 24.3）的实体按键、麦克风、自动面板修订保存、目标绑定、一秒删改、读回和回退属于 alpha.8 历史记录；alpha.9 没有新增实体 Mac 测试，不能把历史记录说成本版复测。Apple silicon 的自动 CI 结果可从 [GitHub Actions](https://github.com/ceidei/cuthere/actions) 及各发布记录查看，仍不等于实体录音/按键/Premiere 验收。

## 技能怎么读

- 完整播客流程技能：[`.agents/skills/cuthere-podcast/SKILL.md`](../.agents/skills/cuthere-podcast/SKILL.md)。它只包含操作指令，复用 Cuthere 的实际工具，不打包 Premiere、运行时或模型。
- 已有的 [`.agents/skills/cuthere/`](../.agents/skills/cuthere/SKILL.md) 只处理已经录好的意见批次，不覆盖整期配置、初始检查、粗剪、A/B 分轨和文字稿审阅；两者不要混称。
- **Codex** 会扫描仓库根目录的 `.agents/skills`，可用 `/skills` 查看或 `$cuthere-podcast` 显式指定；**Hermes** 需要按官方技能安装方式实际安装后斜杠命令才存在；**WorkBuddy** 可直接读取文件，上传只使用真实 skill 包，不要把整个源码 ZIP 当技能包。本版不承诺任何第三方市场上架。

## 不自动做的事

“发送本批意见”只写本地文件包，`handoff` 只生成接手提示，两者都不会自动启动助手、建聊天或发消息。录好的意见批次、对话文字稿、整期播客素材是不同输入；不能因为页面能打开或命令成功就宣称宿主验收、转写准确或内容已通过。公开官方依据与各平台差异以简明指南中的链接为准。
