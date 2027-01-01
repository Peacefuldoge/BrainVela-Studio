<p align="center"><a href="https://github.com/Peacefuldoge/BrainVela-Core">Core</a> · <strong>Studio</strong> · <a href="https://github.com/Peacefuldoge/BrainVela-Knowledge">Knowledge</a></p>

<p align="center">
  <a href="docs/brand/banner.svg"><img src="docs/brand/banner.svg" width="100%" alt="BrainVela Studio · Read the signal. Trace the evidence."></a>
</p>
<p align="center">
  <a href="https://github.com/Peacefuldoge/BrainVela-Studio/releases/tag/v0.6.0"><img src="https://img.shields.io/badge/Studio-v0.6.0-126c74?style=flat-square" alt="Studio v0.6.0"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.11–3.13-35659a?style=flat-square" alt="Python 3.11–3.13"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MPL--2.0-516078?style=flat-square" alt="MPL 2.0"></a>
</p>

<h1 align="center">BrainVela Studio · 在浏览器里查看与分析脑电</h1>

从波形切换到功率谱或连接矩阵，固定感兴趣的窗口，再并排比较。Studio 在本机调用 Core 完成分析、批处理和报告导出。只有使用对话和 Agent 时才需要模型。

<p align="center">
  <a href="https://github.com/Peacefuldoge/BrainVela-Studio/releases/download/v0.6.0/brainvela_studio-0.6.0-py3-none-any.whl"><strong>下载 Python 安装包</strong></a> · <a href="https://github.com/Peacefuldoge/BrainVela-Studio/releases/tag/v0.6.0">版本说明</a> · <a href="#首次启动">首次启动</a> · <a href="#tour">示例操作</a> · <a href="#models">模型设置</a> · <a href="docs/workbench.zh-CN.md">工作台手册</a>
</p>

<p align="center">
  <a href="docs/signal.png"><img src="docs/signal.png" width="760" alt="六通道合成信号，每窗 2 秒。比较通道间振幅时，请先统一波形量程。"></a><br>
  <em>六通道合成信号，每窗 2 秒。比较通道间振幅时，请先统一波形量程。</em>
</p>

## 首次启动

从空目录克隆 [BrainVela Core](https://github.com/Peacefuldoge/BrainVela-Core) 的默认分支。启动器会自动获取 [Studio](https://github.com/Peacefuldoge/BrainVela-Studio) 与 [Knowledge](https://github.com/Peacefuldoge/BrainVela-Knowledge) 并安装依赖。需要 Python 3.11–3.13、Git 和网络访问。

```powershell
git clone https://github.com/Peacefuldoge/BrainVela-Core.git
cd BrainVela-Core
python -m brainvela
```

打开 [本机工作台](http://127.0.0.1:8002)。请在受信任的单用户环境中使用，分析结果仅供科研。

<a name="tour"></a>

## 从第一段波形到可分享的报告

1. 从左侧 **示例记录** 选择一条已分窗的合成信号，切换 **功率谱** 或 **连接矩阵**。点击 **固定视图**，在 **结果** 勾选两项可并排核对。
2. 点 **连续信号**，在 **预处理** 里核对窗长、滤波和 ICA，点 **预览参数** 后再确认。处理成功会打开分窗结果，点击 **处理前后质控** 查看配对指标。
3. 在 **特征** 里计算连接或提取特征，在 **图表报告** 里多选图种。可单独下载 CSV、NPZ 等产物，也可在 **结果** 里导出 ZIP 并离线打开 `index.html`。
4. 在 **知识库** 先检查连接，再搜索“预处理默认窗长和步长是多少秒？”。分析结果页的 **查方法依据** 可以把检索片段关联到该项结果。

**信号变换** 可直接分析连续记录或单个窗口。选择通道、片段和方法后点击 **运行变换**。支持 FFT、STFT、CWT、Morlet、DWT、WPD、EMD、EEMD、CEEMDAN、Hilbert 与 HHT。参阅[变换、对照和导出指南](docs/transforms.zh-CN.md)。

## v0.6.0 · 复核批次

在[批次结果](docs/workbench.zh-CN.md#复核与交接批次)中选择 **需复核**，再输入通道名或“低方差”。筛选只影响当前列表。**复制交接摘要** 会汇总整个批次，省略文件名、路径和报错原文。重试前仍需核对整批参数，重试后可查看沿用的结果数量。

## 从已有工作树启动

如果已在同一个环境安装依赖，并且 `BrainVela-Studio`、`BrainVela-Core`、`BrainVela-Knowledge` 三个源码目录并列，在 UI 仓库运行以下命令。

```powershell
python .\start_workbench.py --local-rag
```

浏览器访问 [本机工作台](http://127.0.0.1:8002)。脚本也可从任意目录通过绝对路径调用，会把当前进程的工作目录切换到 UI 仓库，并优先载入相邻源码。Linux / WSL 可运行 `bash scripts/start_web.sh --local-rag`。端口被占用时加 `--port 8012`，不需要自动打开浏览器时加 `--headless`。在启动终端按 Ctrl+C 结束服务。

## 手动安装

推荐在同一 Python 3.11–3.13 环境、UI 仓库根目录安装配套工作树。安装步骤需要软件包来源。以下命令包含终端、Web、MNE 连接后端和本地知识库。

```powershell
python -m pip install -e "../BrainVela-Core[agent,connectivity]" -e ".[all]" -e "../BrainVela-Knowledge"
```

- 仅使用本地分析可省略 RAG 安装项，启动时省略 `--local-rag`。已安装的命令行入口为 `brainvela-studio`，也可运行 `python -m brainvela_studio`。两者使用当前环境中安装的 Core。
- Studio、Core 和 Knowledge 均使用 v0.6.0。分析助手支持在流式回复与历史消息中显示 Markdown 标题、列表、表格和代码块。Web 启动时检测信号变换、数值预览、批次、审批和报告校验接口。已有环境需同步更新两个包和科学依赖，重启服务后刷新页面。
- 依赖与脚本由 [pyproject.toml](pyproject.toml) 管理。无需额外启动前端构建服务。Chainlit 启动时会把组件和样式组装到当前应用根目录的 `public/elements/EEGWorkspace.jsx`，请编辑 [组件源码](eeg_agent_ui/frontend/)。

## 从 EEG-Agent UI 迁移

| 用途 | BrainVela 入口 | 兼容入口 |
| --- | --- | --- |
| 安装包 | `brainvela-studio` | 原分发名为 `eeg-agent-ui`，升级时请改用新分发名 |
| Python 导入 | `brainvela_studio` | `eeg_agent_ui`，共用同一实现和工作区 |
| Web | `brainvela-studio`、`brainvela-web`、`python -m brainvela_studio` | `eeg-agent-web`、`python -m eeg_agent_ui.web_launcher` |
| 交互终端 | `brainvela-chat` | `eeg-agent-chat`、`python -m eeg_agent_ui` |
| 任务执行 | `brainvela-run` | `eeg-agent-run` |

建议为 v0.6.0 使用新虚拟环境，避免两个发行包写入同一组兼容模块。原有工作树可以保留旧目录名。启动脚本优先使用相邻的 `BrainVela-Core` 和 `BrainVela-Knowledge`，其次查找 `EEG-Agent-Core` 和 `EEG-Agent-RAG`。保留现有会话、审批记录和结果时，将数据和输出变量指向原来的绝对路径。启动器保留自定义 Chainlit 标题和站点图标。

<a name="models"></a>

## 本地模型与 DeepSeek API

打开 **助手**，工作台会从当前本机 OpenAI 兼容服务的 `/models` 接口读取已加载模型。默认地址为 `http://127.0.0.1:8000/v1`。启动模型后点 **刷新模型**。若旧对话标为不可用，请在 **本地模型** 中选择服务实际返回的名称。切换按对话保存，保留记录与历史，不会下载或启动模型。

要使用 [DeepSeek API](https://api-docs.deepseek.com/)，在启动服务的环境中设置 `BRAINVELA_DEEPSEEK_API_KEY` 或 `DEEPSEEK_API_KEY`，重启后从 **DeepSeek API** 选择 `deepseek-flash` 或 `deepseek-v4-pro`。对话和 Agent 均可使用。切回本地时选择本地模型即可。为兼容多轮工具调用，云端请求关闭思考模式。

云端调用可能计费，消息、历史、记录路径、工具结果及知识库摘录可能发送到 DeepSeek。请使用获授权的数据和独立对话，不要将密钥写入仓库。未配置专用密钥时仍可使用本地模型与信号分析。

## 数据和服务配置

下列设置优先使用 `BRAINVELA_*`，缺省时回退到原有 `EEG_*`，例如 `BRAINVELA_DATA_ROOT` 对应 `EEG_DATA_ROOT`。在启动前设置环境变量，可参考 [.env.example](.env.example)。建议数据与输出各用一个独立目录，给输出目录写权限。切换输出目录相当于切换整套本地历史。

| 变量 | 默认值和作用 |
| --- | --- |
| `BRAINVELA_DATA_ROOT` | 当前目录下的 `examples/demo_npz`，不存在时使用包内合成样例。浏览目录和通用批次限于此根目录 |
| `BRAINVELA_OUTPUT_ROOT` | `./agent_runs`，存放上传副本、工作区、会话、分析产物和报告 |
| `BRAINVELA_LLM_BASE_URL`、`BRAINVELA_LLM_MODEL` | OpenAI 兼容端点默认 `http://127.0.0.1:8000/v1`，模型默认 `qwen3-8b`。仅在使用对话或 Agent 时需要 |
| `BRAINVELA_LLM_API_KEY` | 由模型服务决定是否需要。不要把密钥写入版本库 |
| `BRAINVELA_RAG_BASE_URL`、`BRAINVELA_RAG_API_KEY` | 连接已有检索服务。使用此配置时省略 `--local-rag`。也兼容旧的 `RAG_BASE_URL`、`RAG_API_KEY` |

`--local-rag` 会在回环地址启动临时检索服务，使用 SQLite 和本地 hashing 检索 5 份方法指南与 4 份论文摘要。不会自动索引项目中的 EEG。正常退出时删除临时索引，已归档的分析和引用仍在输出目录。使用外部模型或检索服务前，请核对发送内容、服务地址与数据授权。导出的报告可能包含路径、标识符和分析结果，分享前需要审阅。

## 终端与验证

```powershell
brainvela-chat --data-root ./examples/demo_npz --output-root ./agent_runs
brainvela-run --help
python -m pip install -e ".[browser]"
python -m pytest -q tests
```

终端支持 `/file`、`/chat`、`/agent`、`/strategy react|plan-execute|rewoo`、`/status`、`/runs`、`/resume` 等命令。Web 右上角也可切换到原生聊天。浏览器用例需要显式启用，详见[浏览器验证](docs/workbench.zh-CN.md#浏览器验证)。[早期版本记录](README_V040.md) 与[流式接口说明](README_STREAMING.md) 保留供旧项目查询。

## 延伸阅读

[操作与架构手册](docs/workbench.zh-CN.md) · [原始评审及 P0–P3 路线图](docs/architecture-and-ui-roadmap.zh-CN.md) · [实施与验收清单](docs/superpowers/plans/2026-12-29-eeg-workbench.md)


## 许可与署名

项目代码采用 [MPL 2.0](LICENSE)。原 MIT 版权及许可声明见 [NOTICE](NOTICE)。[品牌资源与使用说明](https://github.com/Peacefuldoge/BrainVela-Core/blob/agent_dev/docs/brand/README.md)。
