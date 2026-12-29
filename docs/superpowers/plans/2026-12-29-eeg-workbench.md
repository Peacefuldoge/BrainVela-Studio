# EEG 工作台实施计划

> 实施依据为 [架构与改进方案](../../architecture-and-ui-roadmap.zh-CN.md)。原型的合成数据仅用于验证，正式绘图使用当前记录。

**目标**　从选记录到出报告、找回结果和复核参数都能在工作台完成，同时保留命令行、流式对话和可选证据检索。

**架构**　Chainlit 的 React CustomElement 按功能拆分，在发布时由 Python 组装。UI 负责操作状态、结果归档和交互，Core 负责科学计算和参数约束，RAG 独立建索引。使用 Python 3.11+、SQLite、React、SVG 与 MNE / SciPy。

## 约束和审查重点

- 受信任的单用户环境。对全部输入、产物、目录与伴随文件复查所属根目录，明确操作归属。禁止任意工具透传。
- 旧项目库不丢行。并发、切换会话、重复点击、重复 Agent 事件不能串写。
- 连续 NPZ 与窗口 NPZ 分流，未知、缺少采样率或过大数据给出恢复方式。数值预览必须带单位、范围、抽样和来源。
- 默认参数来自安装的 Core。确认与执行使用同一份已校验快照，过期审批无效。更新参数需要再次确认。
- RAG 离线不能阻断本地计算。语料标明版本、来源和限制，不索引受试者资料。

[本次验收记录](../../workbench-verification.zh-CN.md) 包含测试范围、复算结果、兼容性和未覆盖项。

## 工作拆分

### 1. 数值读取与比较（Core）

- [x] 在 tests/test_preview.py 先验证真实合成文件、越界、超限、抽窗、单位、频谱、通道位置、矩阵和多文件比较。
- [x] 新建 eeg_agent/preview.py，提供 signal_preview(tools, source, *, window=0, channels=None, max_windows=32, ...) 和 compare_recordings(tools, sources, ...) 两个有界 JSON 接口。复用 read_npz、psd_estimate 和 calc_fc。
- [x] 运行 python -m pytest -q tests/test_preview.py，数值与 Core 保持一致。

### 2. 批次预检与数据集配置（Core）

- [x] 先测试连续和窗口化输入混合、输出目录排除、失败重试与丢失索引。
- [x] 修改 eeg_agent/batch.py 和 scripts/datasets/preprocess_datasets.py，预检和执行共享过滤器，允许显式数据根与索引。保留已有命令行能力。
- [x] 运行批次及数据集测试，校验全量清单、进度、恢复和来源。

### 3. 证据资料（RAG）

- [x] 先验证中文任务问题检索和片段出处。
- [x] 更新 data/corpus、构建和评测入口，覆盖参数、QC、连接、特征、图种、批处理和限制。
- [x] 在临时库完成离线检索、接口和测试，不改动已有索引。

### 4. 工作区状态与操作（UI）

- [x] tests/test_workspace.py、tests/test_workbench.py 验证旧库升级、项目切换、输出归档、参数校验、路径、固定和下载。
- [x] workspace.py 管理 SQLite 版本与原子关联。workbench.py 接收 UI 操作，复核会话和文件，按白名单调用 Core，记录来源和任务。web_app.py 转发事件与 Agent 审批。
- [x] 运行 python -m pytest -q tests，验证直接调用和 Agent 产物可找回。

### 5. 工作台与可视化（UI）

- [x] 编写浏览器流程覆盖空态、文件选择、预览、质控、预处理审批、批次、检索、历史回看和窄屏。
- [x] EEGWorkspace.jsx 与分区组件展示资源树、参数、信号、频谱、连接、质控、特征、报告、任务与助手。取数使用任务 1 接口，批处理使用任务 2，知识库使用任务 3。
- [x] 在真实 Chainlit 进程以合成数据验证，检查长文件名、键盘操作和不同视口，记录性能与局限。

### 6. 集成验收

- [x] 检查三库安装包、启动指令、兼容性、旧命令及文档。隔离测试输出并逐一复核合成文件 SHA-256。
- [x] 重跑三库完整测试及浏览器流程，审查差异与新增文件，修复复现问题。保留本地更改供审阅，不推送。
