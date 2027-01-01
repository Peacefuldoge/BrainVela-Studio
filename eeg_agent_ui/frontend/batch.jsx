const batchIssues = {
  flat_or_low_variance: "平直或低方差信号",
  high_amplitude: "振幅过高",
  line_noise: "工频干扰",
  non_finite: "包含非有限值",
};
const batchStates = ["completed", "failed", "requires_review", "pending", "skipped"];

function batchSummary({ counts, review_issues, elapsed_ms, retained }) {
  const totals = batchStates.map((key) => statusText[key] + " " + counts[key]).join(" · ");
  const metrics = [];
  if (elapsed_ms != null) metrics.push("执行耗时 " + (elapsed_ms / 1000).toFixed(2) + " 秒");
  if (retained != null) metrics.push("沿用已完成结果 " + retained + " 条");
  const flags = Object.keys(batchIssues)
    .filter((key) => review_issues[key])
    .map((key) => batchIssues[key] + " " + review_issues[key] + " 条");
  const next = [];
  if (counts.requires_review) next.push("逐条检查需复核的信号，重试仍会执行质控。");
  if (counts.failed || counts.pending) next.push("核对未完成项和参数，再确认重试。");
  if (counts.skipped) next.push("核对跳过原因，必要时调整输入并重新预检。");
  return {
    totals,
    metrics: metrics.join(" · "),
    flags: flags.length ? "复核原因（可重叠） · " + flags.join("、") : "",
    next: next.join(""),
  };
}

function BatchSummary({ outcome }) {
  const [copy, setCopy] = useState("idle");
  const { totals, metrics, flags, next } = batchSummary(outcome);
  const text = ["BrainVela · 批次交接摘要", totals, metrics, flags, next].filter(Boolean).join("\n");
  async function copySummary() {
    try {
      await navigator.clipboard.writeText(text);
      setCopy("done");
    } catch {
      setCopy("manual");
    }
  }
  return (
    <section className="e-batch-summary" aria-label="批次概览">
      <div className="e-row spread">
        <b>{batchStates.map((key, index) => (
          <React.Fragment key={key}>
            {index > 0 && " · "}<span>{statusText[key]} {outcome.counts[key]}</span>
          </React.Fragment>
        ))}</b>
        <Button kind="small" icon={ClipboardCheck} onClick={copySummary}>复制交接摘要</Button>
      </div>
      {metrics && <small>{metrics}</small>}
      {flags && <div>{flags}</div>}
      {next && <div>{next}</div>}
      <small role="status">
        {copy === "manual" ? "请手动复制下方摘要" : copy === "done" ? "已复制全批次摘要" :
          "摘要仅含全批统计与建议，不含路径、文件名或报错原文。"}
      </small>
      {copy === "manual" && (
        <textarea readOnly aria-label="交接摘要" rows={5} value={text} onFocus={(e) => e.target.select()} />
      )}
    </section>
  );
}

function batchReason(x) {
  if (x.status === "skipped") return x.reason;
  if (x.status === "pending") return "尚未执行";
  if (x.status !== "requires_review") return x.error;
  const channels = x.qc?.flagged_channels || [];
  const issues = (x.qc?.issues || []).map((issue) => batchIssues[issue] || issue);
  return [
    channels.length ? "标记通道 " + channels.join("、") : "",
    issues.join("、") || x.qc?.error || x.error,
    "请单独检查该记录，批量审批不会跳过质控。",
  ].filter(Boolean).join(" · ");
}

function BatchData({ c, row }) {
  const { files, skipped, outcome } = row.batch;
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const entries = useMemo(() => [
    ...files,
    ...skipped.map((x) => ({ ...x, status: "skipped" })),
  ].map((x) => ({ ...x, reason: batchReason(x) })), [files, skipped]);
  const root = (row.result.dataset_root || "").replace(/[\\/]+$/, "");
  function inputLabel(source) {
    return root && (source.startsWith(root + "/") || source.startsWith(root + "\\"))
      ? source.slice(root.length + 1) : source;
  }
  const needle = query.trim().toLowerCase();
  const matches = entries.filter((x) =>
    (filter === "all" || x.status === filter) &&
    (!needle || [x.source, x.reason].some((v) => v?.toLowerCase().includes(needle))),
  );
  const limit = 25;
  const start = page * limit;
  const visible = matches.slice(start, start + limit);
  return (
    <div className="e-stack e-batch-results">
      <BatchSummary outcome={outcome} />
      <div className="e-row" role="group" aria-label="按处理状态筛选">
        {["all", ...batchStates].map((key) => (
          <Button key={key} kind="pill" aria-pressed={filter === key}
            onClick={() => { setFilter(key); setPage(0); }}>
            {key === "all" ? "全部 " + entries.length : statusText[key] + " " + outcome.counts[key]}
          </Button>
        ))}
      </div>
      <div className="e-row spread e-batch-search">
        <Field label="搜索输入或原因" placeholder="路径、通道或问题"
          value={query} onChange={(q) => { setQuery(q); setPage(0); }} />
        <div className="e-row">
          <small aria-live="polite">
            {matches.length ? (start + 1) + "–" + (start + visible.length) + " / " + matches.length + " 条" : "没有匹配的记录"}
          </small>
          {matches.length > limit && (
            <>
              <Button kind="small" disabled={!page} onClick={() => setPage(page - 1)}>上一页</Button>
              <Button kind="small" disabled={start + limit >= matches.length} onClick={() => setPage(page + 1)}>下一页</Button>
            </>
          )}
        </div>
      </div>
      {visible.length > 0 && (
        <Table key={page + filter + query} id="batch-records"
          head={["输入", "状态", "产物或原因"]}
          rows={visible.map((x) => [
            <span title={x.source}>{inputLabel(x.source)}</span>,
            <Status value={x.status} />,
            x.status === "completed" && x.output_npz ? (
              <Button kind="small" onClick={() => c.choose("file", { path: x.output_npz })}>
                打开输出
              </Button>
            ) : x.reason,
          ])}
        />
      )}
      {row.status === "partial_failure" && row.origin !== "agent" && (
        <div className="e-row">
          <Button icon={RotateCcw} onClick={() => c.act("retry", { id: row.run_id })}>
            复核并重试未完成项
          </Button>
          <small>重试范围为整个批次的未完成项，不受筛选影响。</small>
        </div>
      )}
    </div>
  );
}
