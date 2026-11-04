# 用 WorkBuddy 剪播客：Cuthere 用户指南

你可以把一期播客交给 WorkBuddy：让它调用 Cuthere 检查素材、对齐 A/B 麦克风、生成粗剪和文字审阅稿；你审稿后导入 Premiere 精剪、试看并录意见；WorkBuddy 再读取本批意见、生成修订版并读回。Cuthere 由已安装的 Premiere 面板、本地工具/命令行和源码包组成；`.agents/skills/cuthere/` 是可选的意见处理技能，不是 WorkBuddy 商店插件，也不负责整期流程。

> 当前版本：**1.1.0-alpha.9（实验性）**。本版已在 Windows 的真实素材 180 秒、25 fps、单机位、独立 A/B 麦样本上走通对齐、粗剪、文字稿审阅、区间删除、Premiere 读回和 checkpoint 回退；使用已有安装面板，清洁命令行安装另有记录。完整测试范围见[测试与兼容范围](RELEASE_STATUS.md)。**WorkBuddy 的整期实机验收仍未完成。**

## 1. 先理解三个角色

| 角色 | 负责什么 |
|---|---|
| 你 | 准备素材和原稿、决定取舍、听回原声、在 Premiere 提意见、确认最终版本 |
| WorkBuddy | 在授权范围读取工程文件、运行本机命令、写审阅回复、整理修改计划、报告证据 |
| Cuthere | 媒体哈希与探测、波形对齐、A/B 分轨、粗剪 EDL、文件审阅协议、Premiere 面板、导入读回与回退 |

WorkBuddy 需要在**运行 Premiere 的同一台电脑**上有文件和命令权限；只有云端沙箱、不能执行本机命令的 WorkBuddy 任务不能直接访问 CEP 文件桥，也不能直接完成 Premiere 导入。

### 1.1 本版测试范围

alpha.9 的 WorkBuddy 路径是 Windows 真实素材的 180 秒、25 fps、单机位、独立 A/B 麦样本，使用已有安装面板；清洁命令行安装和未覆盖项见[测试与兼容范围](RELEASE_STATUS.md)。下面的六步流程仍按完整播客准备。

### 1.2 它是不是 skill 插件？

- **整个 Cuthere 不是 WorkBuddy 插件，也没有上架 WorkBuddy 技能市场。** 平台源码 ZIP 是安装包，不能当成可上传的技能包。
- Cuthere 仓库有一个 `.agents/skills/cuthere/` 技能，但它只覆盖“已有意见批次的理解与执行”，**不覆盖**整期播客的素材配置、初检、粗剪、文字稿审阅和 A/B 分轨。
- WorkBuddy 官方支持本地技能导入和本地脚本执行。你可以把 `.agents/skills/cuthere/` 按 WorkBuddy 技能页接受的方式准备并上传，用于已有意见；整期播客则把本指南和 Cuthere 源码目录交给 WorkBuddy，让它按附录命令工作。

WorkBuddy 官方说明：

- [技能市场/添加技能与上传技能](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)
- [权限模式：本地文件、脚本与外部程序](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes)
- [创建任务](https://www.codebuddy.cn/docs/workbuddy/Create-Task)

## 2. 全流程一览

| 阶段 | 你做什么 | WorkBuddy 做什么 | 产物/检查点 |
|---|---|---|---|
| 1. 安装 | 在 Premiere 电脑安装 Cuthere；安装/登录 WorkBuddy | 读取安装记录、只读盘点路径、解释器和模型 | 面板能打开、CLI 能 `--help`、无系统 Python 污染 |
| 2. 素材初检 | 确认素材、原稿、角色、机位和麦克风 | 检查文件存在与哈希、媒体元数据、同步质量和缺口 | `inventory.json`、`sync.json`、`transcript.json` |
| 3. 粗剪 | 决定哪些是候选删除，不能只听程序 | 运行粗剪、解释候选删除的理由和风险 | `edl.json`、`roughcut.xml`、`run.json` |
| 4. 文字稿审阅 | 提供原始脚本（如有）、确认取舍标准 | `review prepare`，逐块写回应，`review import` | 请求文件、`response-*.json`、`review.md`、`review.json` |
| 5. 决定与重建 | 批准或修改决定 | 用当前 decisions 模板 `review apply`，重建并复核 | 新 EDL、新 review、新 XML |
| 6. Premiere 预览 | 在 Premiere 打开新工作工程，确认序列 | 用受保护的预览/导入流程生成新工作序列并读回 | 新 `.prproj`、序列 ID、读回收据 |
| 7. 提意见 | 在面板录音、回听、修订文字、发送本批意见 | 读取批次，生成 target、dry-run、child，再发布/读回 | `CURRENT_REVIEW_BATCH.json`、target、child、宿主收据 |
| 8. 精剪/验收 | 看片、听声、决定是否保留 | 报告每条意见已做/待审/未做/失败，给证据路径 | 最终工作序列、读回结果、回退点 |

## 3. 安装

### 3.1 先装好三样东西

1. **Premiere Pro**：Windows 10/11 或 macOS；本版本使用支持 CEP 的面板。Windows 已实测 Premiere 25.6.4；Mac 实测 Premiere 2024 24.3。
2. **Python 3.11 和 FFmpeg/ffprobe**：Cuthere 安装器会建立隔离的 Python 运行时，不需要把依赖装进系统 Python；媒体初检需要 FFmpeg 和 ffprobe 在 `PATH` 上。
3. **WorkBuddy**：从 WorkBuddy 官方安装，登录后创建一个能访问本机文件和运行命令的任务。它必须和 Premiere 在同一台机器；给任务授权 Cuthere 目录、工程目录和实际使用的 Python/命令行即可，不需要打开“完全访问所有文件”。

### 3.2 安装 Cuthere

从 [1.1.0-alpha.9 播客预览](https://github.com/ceidei/cuthere/releases/tag/v1.1.0-alpha.9)下载对应平台的**源码 ZIP**，解压。

Windows 安装器的实际默认是 **模型 `medium`、CEP 版本 `12`**（选项只有 `tiny`/`base`/`small`/`medium`，没有 `large`）。先看计划，再决定是否应用：

```powershell
.\install.ps1
.\install.ps1 -Apply -DownloadModel -Model medium -CepVersion 12
```

- **Premiere 2024** 用 `-CepVersion 11`；**Premiere 2025** 用 `12`。不要照抄默认值覆盖实际版本。
- 已有安装想保留模型时，先从安装记录/面板运行时读取 `model`/`transcription_model` 的实际值，再显式传 `-Model <该值>`；安装器不会因为“你以前选过”就自动替你保留 Windows 的模型参数。已有缓存可去掉 `-DownloadModel`。
- 首次安装没有缓存时才选一个模型并下载；下载选项不会自动改变整期对白模型的配置。

macOS：

```bash
./install.sh --check-only   # 检查 Python 3.11、FFmpeg、CEP、磁盘和主机范围
./install.sh                # 默认：只打印计划（默认模型 medium）
./install.sh --apply --model medium
./install.sh --apply --download-model --model medium   # 仅在没有缓存/首次下载时
```

macOS 的 CEP 默认覆盖 11/12；模型选项同样是 `tiny`/`base`/`small`/`medium`，默认 `medium`。已有安装也要从 `current_install.json`/运行时读取已有 `model` 后显式传 `--model`，不要默认按 `small` 覆盖。安装前先确认当前录音助手空闲；不要为了安装改掉你已经在用的麦克风、录音快捷键或整期转写模型。

安装完成后完全退出并重启 Premiere，打开 **窗口 → 扩展 → Cuthere · 剪这儿**，等“录音助手”和“剪辑连接”都就绪。

首次安装可能需要联网下载依赖；转写模型是单独的选项，已有缓存可复用。**录音意见的转写模型**和**整期对白的转写模型**是两套设置，不要以为装面板时选了 small 就自动决定整期模型。整期可以用本地 faster-whisper，也可以直接用已算好的 precomputed 转录文件。

### 3.3 让 WorkBuddy 安装/检查（可复制）

把下面这段发给 WorkBuddy，替换尖括号内容：

```text
工具目录：<解压后的 Cuthere 目录>
Premiere 工程目录：<包含 .prproj 的目录>
请先只读检查：Cuthere 是否安装、实际 Python 解释器和 podcast_pipeline.py 路径、
FFmpeg/ffprobe 是否存在、当前系统/CPU、面板安装记录和已有模型缓存。
先给我安装/修复计划，不要先改文件、不要改系统 Python、不要下载或切换模型。
确认后再安装，并保留原工程和已有扩展的备份。
```

Windows 的已安装解释器和入口可以从 `%LOCALAPPDATA%\AutoVideoEdit\PremiereReview\current_install.json` 读取；macOS 从 `~/Library/Application Support/Cuthere/current_install.json` 读取。具体命令见[播客安装与命令入口](podcast/INSTALL.md)。

## 4. 素材初检与粗剪

### 4.1 最省事：让 WorkBuddy 先起草

第一次做一期节目，不必先手写几十行 JSON。把真实信息发给 WorkBuddy，让它先只读盘点、再起草配置：

```text
我想剪一期播客，请先只读检查再起草配置，暂时不要剪、不要改原文件。
素材目录：<所有视频/录音所在目录>
原稿（如果有）：<原稿文件；没有就写“没有”>
机位文件：<一个机位，或分段文件列表>
麦克风文件：<mic-a 文件；mic-b 文件>
人物：<mic-a 是谁，mic-b 是谁；如果只有一个麦克风就写“一个人/混合”>
成片目标：<保留问答/删口头语/控制时长等>
输出目录：<新目录，不能指向原素材>
请用 Cuthere 的 init 生成配置草案，逐项说明你填了什么、哪些不确定，
并先给我“素材清单 + 同步策略 + 转录方式”的计划，等我确认后再 run。
```

确认草案后，再让 WorkBuddy 运行下面 4.2 的命令。你仍然要核对：机位是否只有一个、麦克风是否真的是两个独立文件、A/B 对应的人是否写对、原稿是否只是参考。详细的 JSON 字段放在附录和[工程配置](podcast/CONFIG.md)，不必在主流程里背诵。

### 4.2 配置工程（核对用）

```text
python scripts/podcast_pipeline.py init ./podcast/project.json
```

WorkBuddy 生成或你打开生成的 JSON 时，核对：

- 一个 `cameras[]`：一个逻辑机位；分段录制用 `parts[]`，不要塞成多个机位。
- 一至两个 `mics[]`：`role` 写 `A`、`B` 或 `mixed`，最好写清 `speaker`（例如“主持人”“嘉宾”）。
- `sync`：默认最多寻找 ±180 秒偏移，60 秒窗口看漂移，置信度阈值 0.35；有明确手动锚点时直接写 `master_start_seconds`/`master_anchor_seconds`。
- `transcript`：本地模型目录，或 precomputed 转录 JSON 的 `sources[]`。
- `review.agent`：先用 `{"kind":"none"}`，让 WorkBuddy 通过文件协议写回应；只有你已有明确、可执行的命令包装器时才改成 `command`。
- `output.dir`：分析、EDL、分轨和 XML 的输出目录。

更完整的字段见[工程配置](podcast/CONFIG.md)和[示例](../examples/podcast/project.example.json)。

### 4.3 初检到底是什么

```text
python scripts/podcast_pipeline.py validate --config ./podcast/project.json
python scripts/podcast_pipeline.py run --config ./podcast/project.json
python scripts/podcast_pipeline.py verify --config ./podcast/project.json
```

`run` 会依次做素材清单、同步、对白、粗剪 EDL、A/B 分轨、技术/文字审阅和 XML。它成功退出**只说明这些阶段跑了**，不代表内容、听感或语义已经通过。

逐项看：

- `inventory.json`：每个物理文件存在、路径、大小、SHA-256、时长、视频/音频元数据、是否分段。
- `sync.json`：每个物理文件的 `offset_seconds`、`confidence`、`ambiguous`、`drift_ppm`、`windows` 和 `warnings`。低置信或 `unknown_alignment` 不能继续硬剪，要么补手动锚点，要么标为需人工处理。
- `transcript.json`：段落文本、说话人/麦克风来源、`low_confidence` 标记、识别警告；不要只看文本是否通顺。
- `edl.json`：每个段落的保留/候选删除、理由、风险、帧范围、时间线区间和覆盖缺口；它是粗剪的核心证据。
- `review.json` / `review.md`：技术检查与文字审阅的发现；`accepted` 不是“全部完成”的证明。
- `roughcut.xml`：候选时间线，不是 Premiere 已导入的版本；导入和读回要另做。

`verify` 检查规范 EDL 覆盖计划与 XML：每个必要音/视频轨的片段、精确帧/源映射、源文件和派生 stem 哈希、真实媒体边界与声道元数据、显式缺口、同步映射，以及“非零保留源变成静音 stem”的证据；它仍明确注明“只做本地深度 XML 核验，不暗示 Premiere 已导入/读回”，也不证明语义或听感。

### 4.4 粗剪自动做了什么

粗剪会做保守的初始选择：检测到的问句段和重叠发言段会被保留，候选删除主要来自口头语、纯停顿和相邻完全重复；默认删除比例还有安全阈值（模板里是 35%），超过会回退为保留并标风险。它是基于文本/时间规则的初稿，不做完整的问答语义判断；相邻回答和上下文是否完整，由后面的 WorkBuddy 审阅检查，再由你听回确认。

### 4.5 原稿（`script_path`）不要误解

模板/示例里有 `project.script_path` 字段，但当前 `config.py` 不校验、`review` 的请求也不读取它。**填了原稿路径，不会自动把原稿和转录做逐句比对，也不会自动成为审阅证据。**

如果这次需要按原稿审，WorkBuddy 必须把它当作第二份材料明确读取，并在报告里写清：哪一条是流水线提供的 transcript/EDL 证据，哪一条是“对照原稿”的人工/代理判断。不要把“填写了 script_path”说成“完成原稿比对”。

## 5. 文字剪辑稿怎么审

### 5.1 生成审阅请求

```text
python scripts/podcast_pipeline.py review prepare --config ./podcast/project.json
```

产物在输出目录：

- `review-draft.md`：按时间线列出原文与候选、保留/删除、编辑后时间、理由和稳定段落 ID，适合人先看。
- `review-plan.json`：chunk 数量、每块主审段和上下文的 ID、当前绑定哈希。
- `review-requests/request-*.json`：每块一个请求，包含带时间的对白、候选删除、风险、低置信、覆盖缺口。

块数可能不止一个；**每个请求都要有回应，缺一块会被拒绝**。回复只针对请求中主审段落做决定，上下文段可以引用但不能越权改。

### 5.2 让 WorkBuddy 审什么

先让 WorkBuddy 读[审阅接口说明](podcast/AGENT_CONFIG.md)。回应必须是 `podcast-review-response/2.0`，带每个当前请求自己的 `review_id`、整数 `chunk_id`、`status` 和 findings/decisions；不要自创格式或猜 ID。

把 `review-plan.json`、`review-draft.md` 和所有 `review-requests/request-*.json` 路径交给 WorkBuddy，给它这段：

```text
先读 docs/podcast/AGENT_CONFIG.md，按 podcast-review-response/2.0 处理。
请按 review-plan.json 和 review-requests 审阅这份播客粗剪文字稿。
每块写一个 response-*.json，必须使用该请求自己的 review_id、整数 chunk_id 和稳定的 segment_id。
重点检查：
1. 删掉后是否破坏问答关系、上下文和关键理由；
2. 重复/口头语/停顿是否真的可删，是否承担强调或情绪；
3. 同时说话、反应、笑声是否被误删；
4. 人名、术语、专有名词、数字是否可能转写错；
5. 首段和尾段是否缺开场/收束；
6. 每个删除的代价和是否需要我判断。
不要发明没有音频证据的内容；不确定就标 needs_review。
```

WorkBuddy 应返回每块的 `response-*.json`，不要改原 EDL、不要覆盖请求文件。发现项和决定都要引用请求中的稳定 ID；不要只写“建议删除”而没有证据。

### 5.3 导入、决定、重建

```text
python scripts/podcast_pipeline.py review import --config ./podcast/project.json --responses ./responses
```

然后读 `review.md` 和 `review.json`。导入后的模型审阅仍然 `accepted: false`；它是待你确认的意见，不是自动通过。

如果要改粗剪，打开输出目录的 `review-decisions-template.json`，复制成单独文件，按 `segment_id` 填 `action`（`keep`/`remove`/`restore`）、理由和可选文本，再运行：

```text
python scripts/podcast_pipeline.py review apply --config ./podcast/project.json --decisions ./podcast/decisions.json
python scripts/podcast_pipeline.py run --config ./podcast/project.json
python scripts/podcast_pipeline.py verify --config ./podcast/project.json
```

重建后必须重新查看新 EDL/review，并对新候选重新执行 `review prepare` 和 `review import`；旧的 review bindings 不能继续套在新内容上。

### 5.4 审稿的四个不同结论

| 名称 | 说明 |
|---|---|
| 技术初检 | 文件、元数据、同步、覆盖、转写标记、XML/EDL 映射、源与 stem 哈希、静音证据；不等于内容对 |
| 粗剪候选 | 自动保留/删除的 EDL；主要删口头语/重复，问句和风险段受保护 |
| 语义审稿 | WorkBuddy 按块检查问答、理由、重复、重叠、转写错误和删除风险 |
| 成片核查 | 真实 Premiere 导入、读回、受影响媒体检查、试听和编辑判断 |

不要用“命令退出 0”替代后两项。

## 6. A/B 双麦、分轨和画面

### 6.1 能做什么

- 支持一个逻辑机位（可拆成多个物理文件）和一至两个麦克风。
- 每个麦克风是**独立录音源**，可以分别标角色 A/B、说话人；不是从混合录音里用 AI 分离人声。
- 用波形包络做同步：以机位音频为参考，测偏移和置信度；分段文件逐段对齐。
- 按转写段落/发言边界生成每个麦克风的编辑时间线分轨，输出独立的 48 kHz/24-bit mono WAV，再绑定到 XML。
- 同一时刻两个麦克风都有人声时，双方默认都保留可听；只有测到“同一物理信号 spill”等有证据的情况才降低 spill 麦的增益。
- 检测漂移（按窗口给出 `drift_ppm`），但**不会自动做重采样/变速修复**；`rate != 1` 会被拒绝。漂移严重时要重新分段/补锚点/人工处理。
- 有画面时，EDL 的保留区间同时驱动视频和音频；画面与声音沿同一条帧级时间线删改。它不是自动多机位选镜，也不做画面语义理解。

### 6.2 怎么检查对齐

看 `sync.json`：

- `method`：`configured_anchor`（你给的锚点）、`reference`（参考源）、`waveform_envelope_xcorr`（波形互相关）或 `unknown_alignment`。
- `confidence` 和 `ambiguous`：低于阈值或歧义会进 `warnings`；不要静默继续。
- `offset_seconds`：把该物理文件放到主时间线要减去的偏移；不要按文件名猜。
- `drift_ppm` / `windows`：整段偏移之外是否随时间漂移。漂移是证据，不是自动拉伸命令。
- 分段/多文件：每个 `part_id` 都要有明确 `master_start_seconds` 或 `master_anchor_seconds`；重叠部分只保留较早文件的帧，缺口会作为显式 gap 标出。

如果自动同步失败，优先补手动锚点，或在 WorkBuddy 的改动清单中标记“需重新同步”，不要直接拿未对齐的素材剪。

### 6.3 A/B 分轨的实际边界

- 分轨仍是按“哪个麦克风在说话”路由，不是“认人”。`role`/`speaker` 是你配置的标签，不是 AI 身份识别。
- 两个麦克风同时收到同一声音时，相关性高且电平接近会被当作 spill；若检测到残余的第二个声音，会保留可听并标为可能重叠，不会为了“干净”直接删掉。
- 没有自动降噪、去混响、音质修复或人声分离；音质问题需要外部处理或人工判断。
- 如果原始文件是**一个立体声文件里装两个说话人**：当前实现会按单声道求和（ffmpeg 提取 `-ac 1`，WAV 解码也取声道平均），**不能直接按 L/R 选择通道**。请先把它拆成两个单声道文件，分别配置成两路麦克风，再做同步。
- 单声道或正常双声道的一个麦克风文件，可以按一个逻辑麦克风使用；分轨结果仍是单声道 48k/24-bit。

### 6.4 有画面时

机位视频上的保留/删除和音频共用 EDL 的帧区间；导出 XML 里视频片段与音频分轨按同一编辑时间线排列。对画面做任何手动裁剪、变速、嵌套或效果，现有流程不会自动把这些改动反向写回 EDL，也不应该继续沿用旧的意见坐标。先重新导出/重建匹配基准，再让 WorkBuddy 改。

## 7. 到 Premiere 精剪、录意见、再交回 WorkBuddy

### 7.1 先做新工作序列

第一次使用、手里只有原始素材、还没有 `.prproj` 时，先在 Premiere **新建一个空工程并保存**（例如 `<工程目录>/podcast-preview.prproj`），打开 Cuthere 面板，确认它连接到的就是这份已保存工程；随后把它的实际路径传给 `--expected-project`。`preview live` 读取当前已保存的 Premiere 工程并另存新的工作副本，**不负责创建最初的工程**。

已有工程也可以直接作为源工程。先保存它（原工程只读保留），在 Cuthere 里用当前候选生成**新的工作副本/序列**：

```text
python scripts/podcast_pipeline.py preview live --config ./podcast/project.json --expected-project <已在 Premiere 保存的源工程.prproj> --working-project <新的工作工程.prproj> --job <未使用的工作目录>
```

工具会另存、建恢复点、导入候选序列、激活、保存，然后从 Premiere 读回。`preview mock` 只是测试路径，不能当真实导入。读回状态如果是 `PUBLISHED_PENDING_MEDIA_PROOF`，说明结构相似但时长/媒体证据还不足，必须先检查受影响媒体再继续。

**读回成功后**，再用实际新工程/序列登记下一批意见的 target；不要先录意见、后猜序列：

```text
python scripts/podcast_pipeline.py opinion target-from-receipt --config ./podcast/project.json --project <新工作工程.prproj> --sequence-id <实际序列ID> --target ./podcast/target.json
```

开始录音前再核对一次当前工程/序列和 target 的 identity；时间线变化后要重新登记。第一次用主候选配置；如果这次预览来自某个 child 修订，`--config`、target 和后续 dry-run 都要换成那个 child 的 `project.json`，不要混用父配置。

### 7.2 在面板里提意见

1. 在 Premiere 打开新的工作工程/序列，保持 Cuthere 面板打开；确认当前工程和序列就是刚读回、准备录意见的那一版。
2. **先选意见类型，再录**：
   - **当前位置**：把播放头停在要改的位置，不设置区间，然后录音。
   - **区间**：先标起点，把播放头移动到终点并确认终点，再录音。不要先录完再补范围，否则容易生成没有正确锚点的意见。
3. 按住录音键（Windows 默认 F8，Mac 默认右 Option，可用面板或 `cuthere shortcut` 改），说完松开。
4. 回听原声，检查转写。看到“识别不确定/音频太短”时，先按原意修订并保存；原 ASR、录音和修订历史会被保留，不要直接把不确定文本当删除指令。
5. 全部意见回听、修订完成后，按 **发送本批意见**。它只写本地文件包，不会自动打开 WorkBuddy、发消息或唤醒任务。当前位置和区间两类意见都必须绑定到已核验的当前序列。

### 7.3 交给 WorkBuddy 的话

发送后，把下面这段发给 WorkBuddy（路径由你替换）：

```text
Cuthere 意见批次已完成。请按本批意见修改当前工作工程。
工具目录：<Cuthere 源码/安装目录>
工程目录：<包含当前工作 .prproj 的目录>
批次入口：<工程目录>/work/premiere-review/CURRENT_REVIEW_BATCH.json
要求：
1. 先用 handoff 核验批次，读取每条意见的原话、修订、位置和完整性；
2. 核对当前 Premiere 工程/序列和录制时的基准，不要拿旧坐标直接下刀；
3. 用 podcast 的 target/opinion dry-run 在统一基准上合成；多条意见不能分别套旧时间码；
4. 先给我逐条计划和 dry-run，说明保留/删除/待人工判断；
5. 我确认后再生成 child、导入新的工作序列，并实际读回；不要覆盖原工程或源媒体；
6. 最后按每条意见报告：已执行/待我审/未处理/失败，附回执路径和未决项。
```

### 7.4 WorkBuddy 的实际执行路径

WorkBuddy 应先读取批次，再按当前播客候选做：

1. 用 `target-from-receipt` 绑定当前 Premiere 工程的实际 documentID 和 sequence ID；工程身份必须来自实际 bridge 回执。
2. 对每条已核验 note 做 `opinion ingest`、`opinion dry-run`；多条意见用 `opinion batch`/`batch-apply`，在同一父版本上合成。`dry-run`/`batch` 没有 `--output`，结果 JSON 打印到 stdout；先把它保存成实际文件，再传给 `apply`/`batch-apply`，不能传一个不存在的占位路径。
3. 生成 child 后，以 child 的 XML/工程走受保护的 preview/publish；读回序列、轨道、片段、入出点、时长和原序列不变。
4. 失败或 `PUBLISHED_PENDING_MEDIA_PROOF` 不能写成“完成”；需要媒体检查或回退。
5. 宿主回退用实际 checkpoint；`opinion rollback --child` 只返回保留的父版本引用，不是 Premiere 已恢复。

### 7.5 child 之后怎么走（不要继续用父配置）

先读 `opinion apply`/`batch-apply` 的真实结果：

- `status: applied`：child 目录里有新的 `project.json`、`edl.json`、`roughcut.xml`；之后对该 child 重新 prepare/import 审阅，再对 child 配置做预览。
- `status: no_op`/`changed: false`：只是保留型意见，没有新的可执行时间线；报告“无改动”，不要拿这个目录去导入。
- `status: already_applied`：已有回执，不要重复 apply。

changed child 的完整后续路径（所有命令各占一行，复制时替换尖括号）。注意 `review prepare` 只生成新请求，不能紧接着 import：**WorkBuddy 必须读取 `<child>/review-requests/request-*.json` 的每一块，按 `podcast-review-response/2.0` 写对应的 `<child>/responses/response-*.json`，缺一块都会被拒绝**。

```text
python scripts/podcast_pipeline.py review prepare --config <child>/project.json
# WorkBuddy：逐块读取 <child>/review-requests/request-*.json，写出 <child>/responses/response-*.json
python scripts/podcast_pipeline.py review import --config <child>/project.json --responses <child>/responses
python scripts/podcast_pipeline.py verify --config <child>/project.json
python scripts/podcast_pipeline.py preview live --config <child>/project.json --expected-project <当前工作工程.prproj> --working-project <下一工作工程.prproj> --job <新任务目录>
```

`child` 的 `output.dir` 已经指向 child 自己；不要再拿父 `./podcast/project.json` 去发布，否则可能把父版本重新导入。child apply 成功只说明新候选生成并通过本地 verify，**还没有**到达 Premiere；真正的到达以 child 的 preview/readback 收据为准。

### 7.6 如果你手工改了时间线

现有 pipeline 不会把任意手工改动自动反向解析成 EDL，也不能拿旧 target 继续套新时间线。正确做法是：保存当前工程/导出当前序列，重新建立匹配基准；必要时从当前版本重新生成候选。不要让 WorkBuddy 在没有新基准时沿用旧意见坐标。

## 8. 一页式操作顺序

1. 安装 Cuthere + WorkBuddy（同一台 Premiere 电脑）。
2. 配置素材、A/B 麦克风、25fps、本地模型或 precomputed 转录。
3. `validate` → `run` → 看 inventory/sync/transcript/EDL。
4. `review prepare` → WorkBuddy 逐块返回 response → `review import`。
5. 你审核 findings；必要时填 decisions → `review apply` → 重建 → 复查。
6. `preview live` 生成新工作工程/序列，Premiere 实际读回。
7. 在新序列提意见、回听、修订、发送本批意见。
8. 让 WorkBuddy 核验批次、target、dry-run、child、新序列和读回。
9. 看片/听声确认；需要时回退到实际 checkpoint。
10. 保留原始素材、原工程、意见录音和回执，作为这次版本的证据。

## 9. 常见问题

**WorkBuddy 说找不到 Cuthere 或工程文件。**  
它必须能访问本机同一路径；先让它在任务里列出 `pwd`、工具目录、工程目录、实际 Python 解释器，再继续。云端任务没有本地执行器时不要上传素材来绕。

**WorkBuddy 能运行命令，但面板没有打开/连接不上。**  
先确认 Premiere 和 Cuthere 面板打开，查看面板的“连接诊断”；安装/重启 CEP 后仍未连接时按[安装说明](podcast/INSTALL.md)和[排查](TROUBLESHOOTING.md)逐步检查。不要改系统安全设置来“强行连接”。

**两路麦克风对不齐。**  
看 `sync.json` 的 `confidence`、`ambiguous`、`offset_seconds`、`drift_ppm` 和 warnings；补手动锚点或重新分段。不要按文件名排序、不要用“看起来差不多”直接剪。

**一个立体声文件里有两个说话人。**  
当前没有按通道选择，会平均成单声道。先在外部拆成两个单声道文件，再配置成两路。

**自动粗剪删得太多/保留了废话。**  
在 `edl.json` 看 `candidate_remove`、`reason`、`risk`；用 review 决定或 decisions 明确保留/删除。删除比例超阈值时系统会回退为保留，这是保护，不是失败。

**我填了原稿路径，为什么没有自动比对？**  
`script_path` 当前只是模板字段，不进入 review 请求；请让 WorkBuddy 额外读取原稿并明确标注“人工对照”，不要把自动记录说成自动比对。

**面板说“识别不确定”。**  
先回听，再在草稿框按你的原意修改并保存；原 ASR 和修订历史保留。未确认的文本不能直接当删除/保留指令。

**可以用 24fps、多机位、嵌套或变速吗？**  
当前播客流程是 25fps、一个逻辑机位、一至两个麦克风；其他情况需要单独验证。不要用错误帧率换算绕过限制。

**WorkBuddy 说“完成”就够了么？**  
不够。要求它给实际读回收据、受影响媒体检查和逐条结果；候选 XML、mock 预览、命令退出 0 都不是宿主验收。

## 10. 给 WorkBuddy 的命令附录

以下命令中的 `python scripts/podcast_pipeline.py` 指**安装器记录的解释器和 podcast_pipeline.py**，不是系统 Python；具体路径见[安装与命令入口](podcast/INSTALL.md)。工程路径、输出目录和 note/child 名称按实际替换。

### 10.1 配置与初检

```text
python scripts/podcast_pipeline.py init ./podcast/project.json
python scripts/podcast_pipeline.py validate --config ./podcast/project.json
python scripts/podcast_pipeline.py run --config ./podcast/project.json
python scripts/podcast_pipeline.py status --config ./podcast/project.json
python scripts/podcast_pipeline.py verify --config ./podcast/project.json
```

### 10.2 文字稿审阅

```text
python scripts/podcast_pipeline.py review prepare --config ./podcast/project.json
python scripts/podcast_pipeline.py review import --config ./podcast/project.json --responses ./responses
python scripts/podcast_pipeline.py review apply --config ./podcast/project.json --decisions ./podcast/decisions.json
```

### 10.3 Premiere 预览/绑定

```text
python scripts/podcast_pipeline.py preview live --config ./podcast/project.json --expected-project <源工程.prproj> --working-project <新工作工程.prproj> --job <新任务目录>
python scripts/podcast_pipeline.py opinion target-from-receipt --config ./podcast/project.json --project <新工作工程.prproj> --sequence-id <实际序列ID> --target ./podcast/target.json
```

### 10.4 单条/多条意见

`opinion dry-run` 和 `opinion batch` 当前**没有 `--output` 参数**；它们把结果 JSON 打印到 stdout。先用 shell 把 stdout 保存成实际文件，再把该文件传给 `apply`/`batch-apply`。

单条意见，PowerShell：

```powershell
python scripts/podcast_pipeline.py opinion ingest --note <note.json> --project-id <实际documentID> --sequence-id <实际sequenceID> --fps 25
python scripts/podcast_pipeline.py opinion dry-run --config ./podcast/project.json --note <note.json> | Set-Content -Encoding utf8 <dry-run.json>
python scripts/podcast_pipeline.py opinion apply --config ./podcast/project.json --dry-run <dry-run.json> --child ./work/revision-01
```

单条意见，bash/zsh：

```bash
python scripts/podcast_pipeline.py opinion ingest --note <note.json> --project-id <实际documentID> --sequence-id <实际sequenceID> --fps 25
python scripts/podcast_pipeline.py opinion dry-run --config ./podcast/project.json --note <note.json> > <dry-run.json>
python scripts/podcast_pipeline.py opinion apply --config ./podcast/project.json --dry-run <dry-run.json> --child ./work/revision-01
```

多条意见的 `--notes` 是 JSON 路径列表，不是 glob；例如 `["./notes/a.json","./notes/b.json"]`。同样先保存 `batch` 的 stdout：

```powershell
python scripts/podcast_pipeline.py opinion batch --config ./podcast/project.json --notes ./notes.json | Set-Content -Encoding utf8 <batch.json>
python scripts/podcast_pipeline.py opinion batch-apply --config ./podcast/project.json --batch <batch.json> --child ./work/revision-batch-01
```

```bash
python scripts/podcast_pipeline.py opinion batch --config ./podcast/project.json --notes ./notes.json > <batch.json>
python scripts/podcast_pipeline.py opinion batch-apply --config ./podcast/project.json --batch <batch.json> --child ./work/revision-batch-01
```

### 10.5 宿主读回、回退

```text
python scripts/podcast_pipeline.py preview live --config <候选或child>/project.json --expected-project <当前工作工程.prproj> --working-project <下一工作工程.prproj> --job <新任务目录>
python scripts/premiere_roundtrip.py verify --job <任务目录>
python scripts/premiere_roundtrip.py rollback --job <任务目录>
```

这里的 `--config` 必须是**要发布的那一版**的 `project.json`：初次预览可用主候选配置；经过 `opinion apply`/`batch-apply` 的改动必须用 `<child>/project.json`，不要继续用父配置。`no_op`/`already_applied` 结果不要套用这条命令冒充新版本。本机已安装的 `cuthere`/`f8.ps1` 是意见与桥路由入口，不转发播客子命令；播客命令要用同一安装记录里的 Python 与 `podcast_pipeline.py`。

### 10.6 已有意见批次

```text
cuthere handoff --project-root "<工程目录>"
# Windows: .\f8.ps1 handoff --project-root "<工程目录>"
```

发送本批意见只写文件，不会自动启动 WorkBuddy。`handoff` 的 `PASS`/`NEEDS_REVIEW` 可能都退出 0；要看逐条意见、修订和位置证据，`FAIL` 不能开始改。

## 11. 证据与能力边界

- 支持：25fps、一个逻辑机位（可分段）、1–2 路独立麦克风、波形同步/置信度/漂移/缺口证据、48k/24-bit 分轨、文字稿审阅、保守粗剪、受保护的新 Premiere 序列、读回与 checkpoint 回退。
- 不支持/未验证：AI 人声分离、自动认人、自动降噪/音质修复、立体声按通道选择、自动多机位选镜、任意手工改动反向写回 EDL、24fps/变速/嵌套/复杂效果、全素材库视觉理解。
- 当前完整范围以[测试与兼容范围](RELEASE_STATUS.md)为准；代理兼容进度见[代理兼容说明](AGENT_COMPATIBILITY.md)。

WorkBuddy 官方文档（2026-11-04 核对）：

- [技能：添加/上传技能](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)
- [权限模式](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes)
- [创建任务](https://www.codebuddy.cn/docs/workbuddy/Create-Task)
