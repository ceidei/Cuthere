# 测试与兼容范围

当前候选：**1.1.0-alpha.9（实验性）**。稳定版：**1.0.1（Windows）**。记录核对日期：**2026-11-05**。

## 当前证据（alpha.9）

| 项目 | 已核实范围 | 尚待核实 |
|---|---|---|
| Windows / WorkBuddy 样本 | Windows 11、Premiere Pro 25.6.4、Python 3.11、WorkBuddy 5.9.3 / GLM-5.3-Flash；180 秒、25 fps、一个逻辑机位、独立 A/B 麦；新隔离 Python 3.11 环境安装 27 项锁定依赖；自动对齐、粗剪、本地 ASR、三块文字稿审阅；F8 实测 5–6 秒音画区间删除；最终 child 4199 帧（父 4224 帧）、1V2A/24 clips；191 条记录、18 个 findings（14 模型 + 4 技术），`accepted:false` | 主观听感/内容取舍待用户判断 |
| Windows Premiere | 实际导入读回逐帧、两路实际 24-bit PCM 与既有父序列保存核验；实际 checkpoint 回退为 `ROLLED_BACK_VERIFIED`；技术门禁在审阅导入后仍保留 | 当前公开面板的全新安装、清洁安装后的完整 GUI 流程、ASR 准确率均未验收 |
| 已有面板 | 使用已有面板安装验证实体按键、录音、自动保存、定位和意见交接 | 公开面板全新安装的独立验收 |
| 清洁隔离安装 | 命令行依赖安装在新的隔离 Python 3.11 环境完成；27 项锁定依赖解析通过 | 不等同于面板/CEP/录音设备/权限的全新安装验收 |
| 本地自动化 | 发布前全量回归：459 项 Python、67 项子测试、31 项 Node 与桥接契约通过；源码清单校验和 Windows 实际 pip 入口检查通过 | 源码回归与安装入口，不替代设备或宿主验收 |
| Intel Mac | 仅有 **alpha.8 历史记录**：macOS 13.7.8、Premiere Pro 2024 24.3；实体按键、有效麦克风录音、自动面板修订保存、一秒删改、读回与回退 | alpha.9 未做 Intel Mac 实体复测；历史记录不代表所有 Mac |
| Apple silicon | 自动 CI 结果见 [GitHub Actions](https://github.com/ceidei/cuthere/actions) 及各发布记录；alpha.9 无新增实体测试 | 实体录音/按键/Premiere 验收尚未执行 |

录音保存、转写准确、结构读回和最终听感是不同结果。该样本不是整期播客，也未覆盖所有硬件或 Mac；alpha.9 没有新增实体 Mac 测试，下方的 Mac 记录是 alpha.8 历史证据。样本的 ASR 存在同音错词，原话保留，未声称准确转写或用户手动修订；5–6 秒切点是机制测试，不是节目编辑建议。

各发布提交的自动化结果见 [GitHub Actions](https://github.com/ceidei/cuthere/actions)。表格及结构化记录说明测试实际覆盖的范围；自动面板操作不代表用户手动点击，也不证明转写准确。记录见 [VALIDATION.json](../VALIDATION.json)。

## 兼容范围

- 播客流程：25 fps、一个逻辑机位（可分段）、一至两个麦克风。
- macOS：Apple silicon / macOS 14 及以上；Intel / macOS 13 及以上为条件兼容配置。一台 Intel 实测不代表所有硬件。alpha.9 没有新的 Mac 实体测试。
- Mac 按键监听不拦截其他程序；Fn/Globe、Escape 不支持绑定。Windows 另有按键限制。
- 其他帧率、多机位、嵌套、变速和复杂效果需要单独核验。
- WorkBuddy 的 alpha.9 记录见上表；完整范围与历史记录见本页及 [GitHub Actions](https://github.com/ceidei/cuthere/actions)。
- 接口可供 WorkBuddy、Hermes 等本地智能体使用；具体产品的实测范围以各自记录为准。

见 [Mac 说明](MACOS.md)、[播客限制](podcast/LIMITS.md)和[开发测试](DEVELOPMENT.md)。

## Windows 历史验收

1.0.0 的完整测试在 Windows 使用实体 F8 意见和 25 fps 测试序列。删除第 5–6 秒后，12 秒/300 帧变为 11 秒/275 帧；新工程导入读回、画面和声音导出核对、检查点恢复通过。1.0.1 验证界面、安装和连接，没有重做整个录音剪辑测试。

## alpha.8 历史证据

alpha.8 的记录保留为历史，不代表 alpha.9 的新 Mac 或整期验收：

- Intel Mac：macOS 13.7.8、Premiere Pro 2024 24.3；实体按键、麦克风录音、保存与定位；用录音副本完成真实面板的自动修订保存、目标绑定、一秒删改、读回与回退。
- Windows Premiere：Premiere Pro 25.6.4；新工作序列导入读回、合成意见的明确区间修改、48 kHz/24-bit 媒体与实际尾段导出检查。
- 本地自动化：当时记录 430 项 Python、56 项子测试、31 项 Node 与桥接契约；Windows 隔离安装/恢复事务。
- Apple silicon：早期 arm64 CI；没有实体录音/按键/Premiere 验收。

## alpha.6 历史 CI

提交 [03dd0ded](https://github.com/ceidei/cuthere/commit/03dd0dedb8e4b6acb26f406063efb84b3e2adf4c) 的 [Windows](https://github.com/ceidei/cuthere/actions/runs/39560295016) 与 [macOS arm64](https://github.com/ceidei/cuthere/actions/runs/39560295086) CI 包含 299 项 Python、54 项子测试和 25 项 Node；Mac 还检查了原生依赖和 48 项隔离安装事务。这些是旧版本结果，不是当前候选的 CI，也不是 Mac 实体硬件验收。
