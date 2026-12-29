# EEG-Agent 工作台

**信号变换** 可直接分析连续记录或单个窗口。选择通道、片段和方法后点击 **运行变换**。支持 FFT、STFT、CWT、Morlet、DWT、WPD、EMD、EEMD、CEEMDAN、Hilbert 与 HHT。参阅[变换、对照和导出指南](docs/transforms.zh-CN.md)。

在本地选择一条 EEG 记录即可查看波形、做质控、配置预处理、分析特征与连接，并从项目结果区找回图表和报告。界面通过 Python 调用配套的 EEG-Agent-Core。直接分析、导出和批处理可独立于模型运行。适用于受信任的单用户科研环境。

[操作与架构手册](docs/workbench.zh-CN.md) · [原始评审及 P0–P3 路线图](docs/architecture-and-ui-roadmap.zh-CN.md) · [实施与验收清单](docs/superpowers/plans/2026-12-29-eeg-workbench.md)

## 本机启动

如果已在同一个环境安装依赖，并且 `EEG-Agent-UI`、`EEG-Agent-Core`、`EEG-Agent-RAG` 三个源码目录并列，在 UI 仓库运行以下命令。

```powershell
conda activate eeg_agent
python .\start_workbench.py --local-rag
```

浏览器访问 [本机工作台](http://127.0.0.1:8002)。脚本也可从任意目录通过绝对路径调用，会把当前进程的工作目录切换到 UI 仓库，并优先载入相邻源码。Linux / WSL 可运行 `bash scripts/start_web.sh --local-rag`。端口被占用时加 `--port 8012`，不需要自动打开浏览器时加 `--headless`。在启动终端按 Ctrl+C 结束服务。

1. 点左侧 **TDBRAIN** 看合成波形，切换 **功率谱** 或 **连接矩阵**。点击 **固定视图**，在 **结果** 勾选两项可并排核对。
2. 点 **连续信号**，在 **预处理** 里核对窗长、滤波和 ICA，点 **预览参数** 后再确认。处理成功会打开分窗结果，点击 **处理前后质控** 查看配对指标。
3. 在 **特征** 里计算连接或提取特征，在 **图表报告** 里多选图种。可单独下载 CSV、NPZ 等产物，也可在 **结果** 里导出 ZIP 并离线打开 `index.html`。
4. 在 **知识库** 先检查连接，再搜索“预处理默认窗长和步长是多少秒？”。分析结果页的 **查方法依据** 可以把检索片段关联到该项结果。

## 初次安装

推荐在同一 Python 3.11–3.13 环境、UI 仓库根目录安装配套工作树。安装步骤需要软件包来源。以下命令包含终端、Web、MNE 连接后端和本地知识库。

```powershell
python -m pip install -e "../EEG-Agent-Core[agent,connectivity]" -e ".[all]" -e "../EEG-Agent-RAG"
```

- 仅使用本地分析可省略 RAG 安装项，启动时省略 `--local-rag`。已安装的命令行入口为 `eeg-agent-web`，也可运行 `python -m eeg_agent_ui.web_launcher`。两者使用当前环境中安装的 Core。
- UI v0.4.4 配套 Core v0.4.3 和 RAG v0.4.2。分析助手支持在流式回复与历史消息中显示 Markdown 标题、列表、表格和代码块。Web 启动时检测信号变换、数值预览、批次、审批和报告校验接口。已有环境需同步更新两个包和科学依赖，重启服务后刷新页面。
- 依赖与脚本由 [pyproject.toml](pyproject.toml) 管理。无需额外启动前端构建服务。Chainlit 启动时会把组件和样式组装到当前应用根目录的 `public/elements/EEGWorkspace.jsx`，请编辑 [组件源码](eeg_agent_ui/frontend/)。

## 数据和服务配置

在启动前设置环境变量，可参考 [.env.example](.env.example)。建议数据与输出各用一个独立目录，给输出目录写权限。切换输出目录相当于切换整套本地历史。

| 变量 | 默认值和作用 |
| --- | --- |
| `EEG_DATA_ROOT` | 当前目录下的 `examples/demo_npz`，不存在时使用包内合成样例。浏览目录和通用批次限于此根目录 |
| `EEG_OUTPUT_ROOT` | `./agent_runs`，存放上传副本、工作区、会话、分析产物和报告 |
| `EEG_LLM_BASE_URL`、`EEG_LLM_MODEL` | OpenAI 兼容端点默认 `http://127.0.0.1:8000/v1`，模型默认 `qwen3-8b`。仅在使用对话或 Agent 时需要 |
| `EEG_LLM_API_KEY` | 由模型服务决定是否需要。不要把密钥写入版本库 |
| `EEG_RAG_BASE_URL`、`EEG_RAG_API_KEY` | 连接已有检索服务。使用此配置时省略 `--local-rag`。也兼容旧的 `RAG_BASE_URL`、`RAG_API_KEY` |

`--local-rag` 会在回环地址启动临时检索服务，使用 SQLite 和本地 hashing 检索 5 份方法指南与 4 份论文摘要。不会自动索引项目中的 EEG。正常退出时删除临时索引，已归档的分析和引用仍在输出目录。使用外部模型或检索服务前，请核对发送内容、服务地址与数据授权。导出的报告可能包含路径、标识符和分析结果，分享前需要审阅。

## 终端与验证

```powershell
eeg-agent-chat --data-root ./examples/demo_npz --output-root ./agent_runs
eeg-agent-run --help
python -m pip install -e ".[browser]"
python -m pytest -q tests
```

终端支持 `/file`、`/chat`、`/agent`、`/strategy react|plan-execute|rewoo`、`/status`、`/runs`、`/resume` 等命令。Web 右上角也可切换到原生聊天。浏览器用例需要显式启用，详见[浏览器验证](docs/workbench.zh-CN.md#浏览器验证)。[早期版本记录](README_V040.md) 与[流式接口说明](README_STREAMING.md) 保留供旧项目查询。
