# 测试与兼容范围

当前候选：**1.1.0-alpha.7（实验性）**。稳定版：**1.0.1（Windows）**。记录核对日期：**2026-11-04**。

## 当前证据

| 项目 | 已核实范围 | 尚待核实 |
|---|---|---|
| Intel Mac | macOS 13.7.8、Premiere Pro 2024 24.3；实体按键、有效麦克风录音、自动保存及位置；用录音副本完成真实面板的自动修订保存、目标绑定、一秒删改、读回与回退 | 实体录音与自动面板操作分开记录；不宣称自动转写准确或所有 Mac 均适用 |
| Windows Premiere | Premiere Pro 25.6.4；新工作序列导入读回、合成意见的明确区间修改、48 kHz/24-bit 媒体与实际尾段导出检查 | 不宣称当前候选每次改动都重做了实体录音 |
| 本地自动化 | 已记录 426 项 Python、54 项子测试、31 项 Node 与桥接契约；Windows 隔离安装和恢复事务 | 两个平台源码包均以文件清单和 SHA-256 标识；隔离安装检查不等同于每台机器的录音实测 |
| Apple silicon | 早期版本的 arm64 CI | 实体录音/按键/Premiere 验收尚未执行；自动化结果见发布提交的 CI |

录音保存、转写准确、结构读回和最终听感是不同结果。真实 Mac 录音包含转写错误，不能据此声称识别准确；不确定的草稿需回听、修订。

各发布提交的自动化结果见 [GitHub Actions](https://github.com/ceidei/cuthere/actions)。表格及结构化记录说明测试实际覆盖的范围；自动面板操作不代表用户手动点击，也不证明转写准确。记录见 [VALIDATION.json](../VALIDATION.json)。

## 兼容范围

- 播客流程：25 fps、一个逻辑机位（可分段）、一至两个麦克风。
- macOS：Apple silicon / macOS 14 及以上；Intel / macOS 13 及以上为条件兼容配置。一台 Intel 实测不代表所有硬件。
- Mac 按键监听不拦截其他程序；Fn/Globe、Escape 不支持绑定。Windows 另有按键限制。
- 其他帧率、多机位、嵌套、变速和复杂效果需要单独核验。
- 接口可供 WorkBuddy、Hermes 等本地智能体使用，不宣称每种产品都完成完整实测。

见 [Mac 说明](MACOS.md)、[播客限制](podcast/LIMITS.md)和[开发测试](DEVELOPMENT.md)。

## Windows 历史验收

1.0.0 的完整测试在 Windows 使用实体 F8 意见和 25 fps 测试序列。删除第 5–6 秒后，12 秒/300 帧变为 11 秒/275 帧；新工程导入读回、画面和声音导出核对、检查点恢复通过。1.0.1 验证界面、安装和连接，没有重做整个录音剪辑测试。

## alpha.6 历史 CI

提交 [03dd0ded](https://github.com/ceidei/cuthere/commit/03dd0dedb8e4b6acb26f406063efb84b3e2adf4c) 的 [Windows](https://github.com/ceidei/cuthere/actions/runs/39560295016) 与 [macOS arm64](https://github.com/ceidei/cuthere/actions/runs/39560295086) CI 包含 299 项 Python、54 项子测试和 25 项 Node；Mac 还检查了原生依赖和 48 项隔离安装事务。这些是旧版本结果，不是当前候选的 CI，也不是 Mac 实体硬件验收。
