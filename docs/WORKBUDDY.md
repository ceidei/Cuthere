# 用 WorkBuddy 剪播客

**用文字改粗剪，用语音改时间线。**

把独立麦克风录音和本期视频交给 WorkBuddy。它先帮你把环境准备好、做出粗剪和带时间码的文字稿，并先审一遍稿；你标删除/保留/恢复或改错字，再去 Premiere 边看边录音，WorkBuddy 生成新的工作版本。

> 当前版本 **1.1.0-alpha.9（实验性）**；本机范围见本页末尾。详细命令在 [WorkBuddy 参考手册](WORKBUDDY_REFERENCE.md)。

## 1. 让 WorkBuddy 直接开始

WorkBuddy 必须是能读取本机文件、运行本机命令的本地任务，并与 Premiere 在同一台电脑上。

把下面这段发给它；第一次使用也不用先准备源码目录：

```text
请从 https://github.com/ceidei/Cuthere 获取当前 main 源码，读取 README.md 和 docs/WORKBUDDY.md。
本机已有可用安装就复用；按安装说明补齐缺失的依赖和 Cuthere 面板，Python 依赖使用独立环境。
沿用我的麦克风、录音快捷键和模型设置，先备份已有安装，保留原素材和原工程。
安装完成后，用下面的素材生成第一版粗剪和文字稿；缺少素材路径或需要本机授权时告诉我。

视频路径：
A 麦路径：
B 麦路径：
C 麦路径（有三路录音时）：
剪辑要求：
输出目录（可留空，由你选新的工作目录）：
```

如果本机已经有装好的 Cuthere，直接告诉它“复用现有安装”，不要重复搬一套。

## 2. 先拿到粗剪、文字稿和待确认段落

WorkBuddy 会：

- 对齐各支麦、保留分轨，做保守删留；
- 生成带时间码的文字稿；
- **先自动审一遍**问答衔接、重复、笑声和交叠说话、转写错误和上下文缺口；
- 把粗剪、文字稿和需要你确认的段落一起给你。

审阅结果要真正写回当前流程，不能只是口头说“看过”；完成后再把粗剪、文字稿和待确认项交给你。

你可以这样要求：

```text
请先按完整流程审一遍文字稿，再给我第一版粗剪、文字稿和待确认段落。
没有把握的删留请标出来，不要自己当成已确认。
```

## 3. 用文字改粗剪

在文字稿里，**不要删除段落编号和时间码**。在段落旁标“删除/保留/恢复”，或直接改正转写错字；不要写新的台词。

```text
这是我在文字稿上的标注：<路径/粘贴>
请保留原段落编号和时间码，按“删除/保留/恢复”和转写修正重建粗剪。
不确定的删留保留并标出来，完成后给我新的粗剪、文字稿和检查结果。
```

WorkBuddy 应把标注变成实际保留/删除/恢复的段落，再重建粗剪；不是只改文字稿。

## 4. 在 Premiere 里用语音改时间线

1. 先让 WorkBuddy 把修改后的粗剪**实际导入 Premiere**，确认新工作序列能看、能听；不要只信候选文件。
2. 在 Premiere 里边看边听，按住录音键，对准确区间说意见；回听并校正转写。
3. 发送本批意见后，把项目路径告诉它即可：

```text
我已在 Premiere 发送本批意见，请读取并按意见改出新版本。
项目路径：<工程路径>
```

WorkBuddy 会找到当前批次、核对工程/序列，再生成新版本；原版本保留，完成后你可以在 Premiere 里检查实际结果，并保留可恢复的旧版本副本。

## 技能怎么用

WorkBuddy 本地任务可以直接读取 [`.agents/skills/cuthere-podcast/SKILL.md`](../.agents/skills/cuthere-podcast/SKILL.md)，不需要先安装。要上传到 WorkBuddy 技能入口时，只能上传真实的 skill 包。完整指南与技能随[当前源码](https://github.com/ceidei/Cuthere)提供。

## 本机要求

25 fps、一个逻辑机位、1–3 路独立麦，并需要本期视频；三麦请指定 A/B/C 文件，不是自动分离或认人。转写会出错，需要校正。更完整的限制和安装说明见[测试与兼容范围](RELEASE_STATUS.md)与[安装入口](podcast/INSTALL.md)。

官方依据：[WorkBuddy 技能市场/添加与上传技能](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)、[权限模式](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes)、[创建任务](https://www.codebuddy.cn/docs/workbuddy/Create-Task)。
