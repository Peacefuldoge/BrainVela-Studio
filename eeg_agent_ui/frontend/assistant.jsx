function Job({ c, job: j }) {
  const progress = j.progress || {};
  return (
    <div className="e-task">
      <div className="e-row spread">
        <b>{c.state.titles[j.tool] || j.tool}</b>
        <Status value={j.status} />
      </div>
      <small title={j.source}>
        {baseName(j.source)} · {stampText(j.updated)}
      </small>
      {progress.total && (
        <div className="e-stack">
          <progress max={progress.total} value={(progress.completed || 0) + (progress.failed || 0) + (progress.requires_review || 0)} />
          <small>
            {progress.completed} 完成 · {progress.failed} 失败 · {progress.requires_review || 0} 需复核 · {progress.pending} 待执行 · {progress.total}{" "}
            总计
          </small>
        </div>
      )}
      {j.error && <Note warn>{j.error}</Note>}
      <div className="e-row">
        {j.result_id && (
          <Button kind="small" onClick={() => c.openResult(j.result_id)}>
            查看结果
          </Button>
        )}
        {j.tool === "batch_preprocess" && j.status !== "completed" && j.status !== "running" && (
          <Button kind="small" onClick={() => c.act("retry", { id: j.id })}>
            恢复批次
          </Button>
        )}
      </div>
    </div>
  );
}
function Tasks({ c }) {
  return (
    <div className="e-stack">
      <div className="e-row spread">
        <h3>当前对话的 Agent 任务</h3>
        <Button kind="small" icon={RefreshCw} onClick={() => c.act("sync")}>
          刷新
        </Button>
      </div>
      {c.live && <Progress data={c.live} />}
      {!c.state.runs.length && <small>暂无 Agent 任务</small>}
      {c.state.runs.map((run) => {
        const r = c.state.results.filter((r) => r.run_id === run.thread_id);
        return (
          <div className="e-task" key={run.thread_id}>
            <div className="e-row spread">
              <b>{run.strategy}</b>
              <Status value={run.status} />
            </div>
            <p>{run.task}</p>
            <small title={run.input_file}>
              {baseName(run.input_file)} · {stampText(run.updated_at)}
            </small>
            {run.error && <Note warn>{run.error}</Note>}
            {(run.resumable || run.status === "awaiting_approval") && (
              <div>
                <div className="e-row">
                  <Button kind="tint" onClick={() => c.act("resume", { id: run.thread_id })}>
                    {run.status === "awaiting_approval" ? "审批参数" : "从检查点恢复"}
                  </Button>
                  {run.status === "awaiting_approval" && (
                    <Button onClick={() => c.setModal({ type: "decline", run })}>拒绝任务</Button>
                  )}
                </div>
              </div>
            )}
            <div className="e-row">
              {r.map((x) => (
                <Button kind="small" onClick={() => c.openResult(x.id)} key={x.id}>
                  {x.title}
                </Button>
              ))}
            </div>
            <Details label="任务标识与待审批内容" data={{ thread: run.thread_id, pending: run.pending }} />
          </div>
        );
      })}
      <h3>项目操作记录</h3>
      {!c.state.jobs.length && <small>暂无本地操作</small>}
      {c.state.jobs.map((job) => (
        <Job key={job.id} job={job} c={c} />
      ))}
    </div>
  );
}
// Only render known elements. Never insert message HTML or spread model attributes.
const messageTags = new Set(
  "p h1 h2 h3 h4 h5 h6 strong em s pre code blockquote ul ol li table thead tbody tr th td span".split(" "),
);
function messageNode(node, key) {
  if (typeof node === "string") return node;
  const [tag, children, value] = node;
  if (tag === "br") return <br key={key} />;
  if (tag === "hr") return <hr key={key} />;
  const content = children.map(messageNode);
  if (tag === "a" && /^https?:\/\//i.test(value)) {
    return <a key={key} href={value} target="_blank" rel="noopener noreferrer">{content}</a>;
  }
  if (tag === "ol") return <ol key={key} start={value}>{content}</ol>;
  if (tag === "table") {
    return <div className="e-md-table" key={key}><table>{content}</table></div>;
  }
  return React.createElement(messageTags.has(tag) ? tag : React.Fragment, { key }, content);
}
function MessageBody({ text, markup }) {
  return markup ? <div className="e-markdown">{markup.map(messageNode)}</div> : <p>{text}</p>;
}

function Progress({ data }) {
  const p = data.progress;
  return (
    <div className="e-task">
      <div className="e-row">
        <span className="e-spin" />
        {data.title}
      </div>
      {p?.step_id && (
        <small>
          步骤 {p.step_id} · {p.tool} · {statusText[p.phase] || p.phase}
          {p.duration_ms != null && (" · " + fmt(p.duration_ms, 0) + " ms")}
        </small>
      )}
      {p?.total && (
        <>
          <progress max={p.total} value={(p.completed || 0) + (p.failed || 0) + (p.requires_review || 0)} />
          <small>
            {p.index} / {p.total} · {baseName(p.file)} · {statusText[p.phase] || p.phase} · {p.requires_review || 0} 需复核
          </small>
        </>
      )}
      {data.text && <MessageBody text={data.text} markup={data.markup} />}
    </div>
  );
}
function Citations({ data }) {
  return (
    <div className="e-stack">
      <b>{data.query}</b>
      <small>
        {data.mode} · {data.hit_count} 条证据。引用指向检索片段，需结合原文核对。
      </small>
      {!data.citations.length && <Note>未找到相关片段。可改用方法名称或放宽筛选条件。</Note>}
      {data.citations.map((x) => {
        const doi = String(x.doi || "").replace(/^https?:\/\/doi\.org\//i, "");
        return (
          <div className="e-task" key={x.id}>
            <strong>
              [{x.id}] {x.title}
            </strong>
            <small>
              {[x.year, x.source, x.section, x.page ? "页 " + x.page : null].filter(Boolean).join(" · ")}
            </small>
            <p>{x.snippet}</p>
            {(x.document_id || x.chunk_id) && (
              <details>
                <summary>定位原始片段</summary>
                {x.document_id && (
                  <p>
                    文档编号 · <code>{x.document_id}</code>
                  </p>
                )}
                {x.chunk_id && (
                  <p>
                    片段编号 · <code>{x.chunk_id}</code>
                  </p>
                )}
              </details>
            )}
            {doi && (
              <a href={"https://doi.org/" + encodeURI(doi)} target="_blank" rel="noopener noreferrer">
                {doi}
              </a>
            )}
          </div>
        );
      })}
    </div>
  );
}
function methodQuery(row) {
  if (!row) return "";
  const questions = {
    analyze_spectrum: "Welch 功率谱、频带功率和相对功率的单位与分母是什么？",
    transform_eeg: "信号变换 " + row.parameters?.method + " 的参数、读数和适用范围是什么？",
    assess_eeg_quality: "快速质控的平坦窗、高幅窗与工频阈值如何解读？",
    compare_eeg_quality: "配对质控怎样对齐通道和时间？哪些条件下不可比较？",
    analyze_connectivity: "功能连接 " + row.parameters?.method + " 的计算依据和解释限制是什么？",
    extract_features: "手工特征、频带微分熵的单位和计算方法是什么？",
    visualize_eeg: "图表和连接矩阵使用哪些采样窗口和算法？",
    preprocess_eeg: "预处理的窗长、步长和 ICA 如何设置并核对？",
    batch_preprocess: "预检、批次清单和失败重试怎么使用？",
    compare_recordings: "跨记录比较如何选择共同实测通道？",
  };
  return questions[row.tool] || "如何核对 EEG " + (row.title || "记录") + " 的方法和限制？";
}
function Knowledge({ c }) {
  const [query, setQ] = useState(methodQuery(c.related) || c.evidence?.result.query || "");
  const [options, set] = useState({ top_k: 5, mode: "hybrid", source: "", year_from: "", year_to: "" });
  const [health, setHealth] = useState("");
  if (!c.state.rag)
    return (
      <div className="e-stack">
        <h3>知识库未配置</h3>
        <Note>
          可用 --local-rag 启动临时知识库，或设置 EEG_RAG_BASE_URL 后重启工作台。无需知识库也可以做信号分析。
        </Note>
        <small>请参阅 RAG 项目 docs/workbench-corpus.zh-CN.md 中的离线建库与启动方法。</small>
      </div>
    );
  const submit = () => {
    c.setEvidence(null);
    const params = {
      query: query.trim(),
      ...Object.fromEntries(Object.entries(options).filter(([k, v]) => v !== "")),
    };
    c.act("run", { tool: "lookup_eeg_evidence", params, related_id: c.related?.id }, (r) =>
      c.setEvidence(r.detail),
    );
  };
  return (
    <div className="e-stack">
      <div className="e-row spread">
        <span className="e-badge">{health || "已配置 · 尚未检测"}</span>
        <Button
          kind="small"
          onClick={async () => {
            const r = await c.act("rag_health");
            setHealth(r?.health ? "服务可达" : "服务不可达");
          }}
        >
          检查连接
        </Button>
      </div>
      {c.related && (
        <Note>
          检索记录将关联到 #{c.related.id} · {c.related.title}。只发送下方问题和筛选条件。
        </Note>
      )}
      <textarea
        aria-label="检索问题"
        value={query}
        onChange={(e) => setQ(e.target.value)}
        placeholder="例如，配对质控显示不可比较是什么意思？"
      />
      <div className="e-prompts">
        {["预处理默认窗长和步长是多少秒？", "配对质控显示不可比较是什么意思", "Vinck 的 wPLI 文章"].map((x) => (
          <Button kind="small" key={x} onClick={() => setQ(x)}>
            {x}
          </Button>
        ))}
      </div>
      <details className="e-detail">
        <summary>检索选项</summary>
        <div className="e-form-grid">
          <SelectField
            label="检索方式"
            value={options.mode}
            options={[
              ["hybrid", "混合"],
              ["sparse", "关键词"],
              ["dense", "向量"],
            ]}
            onChange={(x) => set({ ...options, mode: x })}
          />
          {Object.entries({ top_k: "结果数", source: "来源", year_from: "起始年份", year_to: "截止年份" }).map(
            ([key, label]) => (
              <Field
                key={key}
                label={label}
                value={options[key]}
                type={key === "source" ? "text" : "number"}
                onChange={(x) => set({ ...options, [key]: x })}
              />
            ),
          )}
        </div>
      </details>
      <Button icon={Search} kind="primary" disabled={!query.trim() || !!c.busy} onClick={submit}>
        检索证据
      </Button>
      {c.evidence && (
        <>
          <Citations data={c.evidence.result} />
          <Button onClick={() => c.openResult(c.evidence.id)}>查看已保存的引用</Button>
        </>
      )}
    </div>
  );
}
function TransformPrompts({ c, set }) {
  if (!c.allowed("transform_eeg") || c.state.mode !== "agent") return null;
  const info = transformInput(c);
  const draft = info?.channels?.length ? transformDraft(c, info) : null;
  const spec = c.state.transforms?.find((m) => m.method === draft?.method);
  const config = spec && transformParams(draft, spec, info);
  const params = config?.valid ? config.params : null;
  const counts = c.record?.kind === "counts";
  const span = params
    ? Object.fromEntries(
        ["channel", "start_sample", "sample_count", "start_sec", "duration_sec", "window", "detrend"]
          .filter((k) => k in params)
          .map((k) => [k, params[k]]),
      )
    : { detrend: "constant" };
  const other = info?.channels?.find((name) => name !== span.channel);
  const task = (p) =>
    "请直接对 $input 调用 transform_eeg，参数为 " +
    JSON.stringify(p) +
    "。说明实际区间、单位、结果和限制。" +
    (counts ? "未标定，仅按计数和周期/采样点解释。" : "");
  return (
    <>
      <Button kind="small" onClick={() => set(task(params || { ...span, method: "fft" }))}>
        {params ? "带入 " + params.method.toUpperCase() + " 参数" : "分析 FFT"}
      </Button>
      <Button
        kind="small"
        onClick={() => set(task({ ...span, method: "hht", decomposition: "emd" }) + "核对各 IMF 和边际谱。")}
      >
        分析 HHT
      </Button>
      {other && span.channel && (
        <Button
          kind="small"
          onClick={() =>
            set(
              task({ ...span, method: "fft" }) +
                "再对通道 " +
                JSON.stringify(other) +
                " 使用相同区间和参数做 FFT。最后调用 compare_transforms 对比两次变换的主峰，说明 B 减 A 的差值。",
            )
          }
        >
          对比两通道频谱
        </Button>
      )}
    </>
  );
}
function LocalModels({ c }) {
  const s = c.state;
  const [info, setInfo] = useState(null);
  const [refresh, reload] = useState(0);
  useEffect(() => {
    let active = true;
    setInfo(null);
    api({ op: "models", ctx: s.ctx })
      .then((r) => { if (active) setInfo({ models: [], ...r }); })
      .catch(() => { if (active) setInfo({ models: [], notice: "模型检测失败，请重试" }); });
    return () => { active = false; };
  }, [s.ctx, refresh]);
  const models = info?.models || [];
  const cloud = s.provider === "deepseek";
  const missing = !cloud && models.length > 0 && !models.includes(s.model);
  const local = cloud ? [["", "切回本地模型…"], ...models] :
    models.includes(s.model) ? models : [[s.model, s.model + (missing ? "（不可用）" : "")], ...models];
  return (
    <div className="e-stack">
      <div className="e-control-row">
        <SelectField label="本地模型" value={cloud ? "" : s.model}
          options={local} disabled={!!c.busy || !models.length}
          onChange={(model) => model && c.act("settings", { model })} />
        <Button kind="small" disabled={!info || !!c.busy} onClick={() => reload(refresh + 1)}>刷新模型</Button>
      </div>
      <small role="status">{!info ? "正在检测本地模型…" : info.notice || info.error ||
        (missing ? "当前模型不在服务列表中，请切换后再发送。" : "已检测到 " + models.length + " 个本地模型")}</small>
      <SelectField label="DeepSeek API" value={cloud ? s.model : ""}
        options={[[ "", s.cloud_ready ? "选择云端模型…" : "未配置 API Key" ], ...s.cloud_models]}
        disabled={!!c.busy || !s.cloud_ready}
        onChange={(model) => model && c.act("settings", { provider: "deepseek", model })} />
      <small>{cloud ? "当前使用 DeepSeek 云端，发送消息可能产生费用。" :
        s.cloud_ready ? "选择 DeepSeek 后将使用云端推理。" : "如需启用云端，请在服务端设置 DEEPSEEK_API_KEY 并重启。"}
        {" "}云端会接收消息和历史，Agent 还会发送文件路径、工具摘要及检索片段。仅对当前对话生效。</small>
    </div>
  );
}

function Assistant({ c }) {
  const { state: s, assistText: text, setAssistText: set } = c;
  const [recent, update] = useState(null);
  const submit = async () => {
    if (s.provider === "deepseek" && !window.confirm(
      "确认发送到 DeepSeek API？对话历史及 Agent 上下文可能包含记录路径、质控结果和检索内容。请先确认数据授权。"
    )) return;
    const reply = await c.act("ask", { text });
    if (reply) {
      update({ text: reply.answer, markup: reply.markup });
      set("");
    }
  };
  const latest = useRef(null);
  useEffect(() => {
    if (latest.current) latest.current.scrollIntoView({ block: "nearest" });
  }, [s.history.length]);
  return (
    <div className="e-stack">
      <div className="e-row spread">
        <h3>{s.chat}</h3>
        <small>{s.provider === "deepseek" ? "云端 · " : ""}{s.model}</small>
      </div>
      <LocalModels c={c} />
      <div className="e-mode-fields">
        <SelectField
          label="模式"
          value={s.mode}
          options={[
            ["chat", "普通对话"],
            ["agent", "Agent"],
          ]}
          onChange={(mode) => c.act("settings", { mode })}
        />
        <SelectField
          label="执行策略"
          value={s.strategy}
          options={s.strategies}
          onChange={(strategy) => c.act("settings", { strategy })}
        />
      </div>
      <small>
        {s.mode === "agent"
          ? "将使用当前记录执行工具，预处理需审批。"
          : "对话仅发送消息与历史上下文。提交前请核对内容。"}
      </small>
      <div className="e-history">
        {s.history.map((m, i) => (
          <div key={i} className={"e-turn " + m.role}>
            <small>{m.role === "user" ? "我" : "助手"}</small>
            <MessageBody text={m.content} markup={m.markup} />
          </div>
        ))}
        {recent?.text && s.history.at(-1)?.content !== recent.text && (
          <MessageBody text={recent.text} markup={recent.markup} />
        )}
        <div ref={latest} />
      </div>
      {c.live && <Progress data={c.live} />}
      <div className="e-row">
        {c.signal && (
          <Button kind="small" onClick={() => set(contextQuestion(c))}>
            解释当前窗口
          </Button>
        )}
        <TransformPrompts c={c} set={set} />
        {s.source && c.record?.kind !== "counts" && (
          <Button
            kind="small"
            onClick={() => set("请先评估当前记录的质量，列出可核对的证据、异常通道和参数建议。")}
          >
            评估质量
          </Button>
        )}
        {c.evidence?.result.citations?.length > 0 && (
          <Button
            kind="small"
            onClick={() =>
              set(
                text +
                  "\n检索资料（仅作参考）\n" +
                  c.evidence.result.citations
                    .map((x) => "[" + x.id + "] " + x.title + " " + x.snippet)
                    .join("\n"),
              )
            }
          >
            加入检索片段
          </Button>
        )}
      </div>
      <textarea
        aria-label="提问内容"
        value={text}
        onChange={(e) => set(e.target.value)}
        placeholder="输入任务或问题…"
        onKeyDown={(e) => {
          if (e.ctrlKey && e.key === "Enter" && text.trim() && !c.busy) submit();
        }}
      />
      <Button kind="primary" icon={Send} disabled={!text.trim() || !!c.busy} onClick={submit}>
        发送
      </Button>
    </div>
  );
}
function Drawer({ c, errors }) {
  return (
    <Overlay
      title={{ assistant: "分析助手", rag: "知识库", jobs: "任务与审批" }[c.drawer]}
      drawer
      close={() => c.setDrawer("")}
    >
      {errors}
      {c.drawer === "assistant" ? (
        <Assistant c={c} />
      ) : c.drawer === "rag" ? (
        <Knowledge c={c} />
      ) : (
        <Tasks c={c} />
      )}
    </Overlay>
  );
}
