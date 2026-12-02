# 剪这儿播客版 · Cut Here

**用文字改粗剪，用语音改时间线。**

把独立麦克风录音和本期视频交给本地助手：它自动对齐、做保守粗剪、生成带时间码的文字稿，并先审一遍文字；你在稿里标删除/保留/恢复，再去 Premiere 边看边录音提意见，助手生成新的工作版本。

[English](README.en.md) · [GitHub 源码](https://github.com/ceidei/Cuthere) · [下载源码与安装器](https://github.com/ceidei/Cuthere/archive/refs/heads/main.zip) · [发布版本](https://github.com/ceidei/Cuthere/releases) · [测试与兼容范围](docs/RELEASE_STATUS.md)

当前版本 **1.1.0-alpha.9（实验性）**；Windows 稳定版 **1.0.1**。

## 四步完成一期播客

1. **给素材，开始做**：把视频、各支麦的录音和剪辑要求交给助手。助手从当前 main 取 Cuthere、复用已有安装，按需安装依赖和 Cuthere 面板，Python 依赖使用独立环境。
2. **得到第一版粗剪和文字稿**：助手对齐各支麦、保留分轨、做保守删留，先生成文字稿并自动审阅问答衔接、重复、笑声和交叠说话和转写错误，再给你粗剪、带时间码的文字稿与待确认段落。
3. **用文字改粗剪**：在文字稿旁标“删除/保留/恢复”，或直接改正转写错字；保留段落编号和时间码。助手把标注变成检查过的修改，重建粗剪。
4. **用语音改时间线**：先确认修改预览已在 Premiere 实际导入，再对准确区间录音提意见；助手读取本批意见，生成新版本并给你可恢复副本。

## 选你的助手

| 在使用 | 从这里开始 |
|---|---|
| WorkBuddy | [WorkBuddy 简明使用页](docs/WORKBUDDY.md) |
| Hermes | [Hermes 简明使用页](docs/HERMES.md) |
| Codex | [Codex 简明使用页](docs/CODEX.md) |

## 把这段发给助手

```text
请从 https://github.com/ceidei/Cuthere 获取当前 main 源码，读取 README.md 和你使用的助手指南
（docs/WORKBUDDY.md、docs/HERMES.md 或 docs/CODEX.md）。
本机已有可用安装就复用；按安装说明补齐缺失的依赖和 Cuthere 面板，Python 依赖使用独立环境。
沿用我的麦克风、快捷键和模型设置，先备份已有安装，保留原素材和原工程。
安装完成后，用下面的素材生成第一版粗剪和文字稿；缺少素材路径或需要本机授权时告诉我。

视频路径：
A 麦路径：
B 麦路径：
C 麦路径（有三路录音时）：
剪辑要求：
输出目录（可留空，由你选新的工作目录）：
```

从上方 [GitHub 源码](https://github.com/ceidei/Cuthere)入口获取完整指南和播客 Skill。

## 你会得到

- 一个**新版本**的工作工程/序列，原素材和原工程不动；
- 一份带时间码、保留段落编号的文字稿，以及助手先审出的待确认段落；
- 修改后的粗剪和检查过的修改记录；
- 在 Premiere 里可直接看的修改预览，以及可恢复的旧版本副本。

## 安装与范围

Windows 源码包解压后运行 `.\install.ps1`；macOS 运行 `./install.sh`；用 `unzip` 解压后的目录可直接交给助手。已有安装优先复用，安装和面板选项见[播客安装入口](docs/podcast/INSTALL.md)，Mac 细节见 [Mac 说明](docs/MACOS.md)。

**本机要求**：25 fps、一个逻辑机位、1–3 路独立麦，且需要本期视频；三麦请指定 A/B/C 文件，不是自动分离或认人。转写会出错，需要校正。录音工作流已在真实 Mac 硬件上验证（alpha.8 历史记录），alpha.9 没做新的 Mac 实体测试；Apple silicon / macOS 14 的自动 CI 结果见 [Actions](https://github.com/ceidei/Cuthere/actions)，不等于实体验收。完整范围见[测试与兼容范围](docs/RELEASE_STATUS.md)。

## 更多

- [播客快速开始](docs/podcast/QUICKSTART.md) · [配置](docs/podcast/CONFIG.md) · [限制](docs/podcast/LIMITS.md)
- [WorkBuddy 参考手册](docs/WORKBUDDY_REFERENCE.md)：命令、参数、产物和故障处理
- [开发与测试](docs/DEVELOPMENT.md) · [安装排查](docs/TROUBLESHOOTING.md)
- [更新记录与后续计划](CHANGELOG.md)
- 完整播客技能：[`.agents/skills/cuthere-podcast/SKILL.md`](.agents/skills/cuthere-podcast/SKILL.md)。Codex 自动发现；Hermes 安装后调用；WorkBuddy 可直接读取，上传使用真实 skill 包。

## 许可证

[MIT](LICENSE)。
