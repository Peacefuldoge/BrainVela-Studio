const splitNames = (text) =>
  String(text)
    .trim()
    .split(/[,，;；\s]+/)
    .filter(Boolean);
const omitSource = (p) =>
  Object.fromEntries(Object.entries(p).filter(([k]) => k !== "source" && k !== "source_dir"));
const listText = (v) => (Array.isArray(v) ? v.join(", ") : (v ?? ""));
function cleanPre(draft) {
  const p = { ...draft };
  for (const key of ["target_count", "input_sfreq", "stride_seconds", "montage", "events_tsv"]) {
    if (p[key] === "") p[key] = null;
  }
  for (const key of ["input_channels", "target_channels", "online_reference", "eog_channels", "notch_freqs"]) {
    if (typeof p[key] === "string") {
      const tokens = splitNames(p[key]);
      p[key] = key === "notch_freqs" ? tokens : tokens.length ? tokens : null;
    }
  }
  if (typeof p.source_map === "string") {
    const names = splitNames(p.source_map);
    const pairs = names.map((line) => line.split("="));
    if (pairs.some((a) => a.length !== 2 || !a[0] || !a[1])) throw Error("通道映射请使用 Fp1=E22 这样的格式。");
    p.source_map = names.length ? Object.fromEntries(pairs) : null;
  }
  return p;
}
// Immediate feedback for editable fields. The server revalidates the entire draft.
function preIssues(p, inputRate = null) {
  const errors = {},
    has = (value) => value !== "" && value != null;
  const rate = Number(p.target_sfreq),
    win = Number(p.window_seconds),
    low = Number(p.bandpass_low),
    high = Number(p.bandpass_high);
  if (!(rate > 50 && rate <= 4096)) errors.target_sfreq = "目标采样率须大于 50 且不超过 4096 Hz。";
  if (!(win > 0 && win <= 60)) errors.window_seconds = "窗长须大于 0 且不超过 60 秒。";
  else if (win * rate < 16) errors.window_seconds = "每个窗口至少需要 16 个采样点。";
  if (
    has(p.stride_seconds) &&
    (!(p.stride_seconds > 0 && p.stride_seconds <= 60) || Number(p.stride_seconds) * rate <= 0.5)
  )
    errors.stride_seconds = "步长取整后至少为一个采样点，且不超过 60 秒。";
  if (!has(p.bandpass_low) || !(low >= 0)) errors.bandpass_low = "带通下限不得小于 0 Hz。";
  const source = has(p.input_sfreq) ? Number(p.input_sfreq) : Number(inputRate);
  if (!(high > low)) errors.bandpass_high = "带通上限必须大于下限。";
  else if (high >= rate / 2) errors.bandpass_high = "上限须低于目标采样率的一半（" + fmt(rate / 2) + " Hz）。";
  else if (source > 0 && high >= source / 2)
    errors.bandpass_high = "上限须低于输入采样率的一半（" + fmt(source / 2) + " Hz）。";
  if (splitNames(listText(p.notch_freqs)).some((hz) => !(Number(hz) > 0 && Number(hz) < rate / 2)))
    errors.notch_freqs = "每项须为正数且低于目标采样率的一半。";
  if (!has(p.min_keep_fraction) || !(p.min_keep_fraction >= 0 && p.min_keep_fraction <= 1))
    errors.min_keep_fraction = "保留比例应在 0 到 1 之间。";
  if (has(p.target_count) && (!Number.isInteger(+p.target_count) || p.target_count < 1 || p.target_count > 256))
    errors.target_count = "通道数应为 1 到 256 之间的整数。";
  if (has(p.target_count) && splitNames(listText(p.target_channels)).length)
    errors.target_count = "目标通道数和目标列表只能填写一项。";
  if (has(p.input_sfreq) && !(p.input_sfreq > 0)) errors.input_sfreq = "输入采样率须大于 0。";
  if (p.events_tsv && p.ignore_annotations) errors.events_tsv = "使用事件表时，请取消“忽略注释”。";
  for (const key of ["input_channels", "target_channels", "online_reference", "eog_channels"]) {
    const names = splitNames(listText(p[key]));
    if (new Set(names).size !== names.length) errors[key] = "存在重复的通道名。";
  }
  if (typeof p.source_map === "string") {
    const pairs = splitNames(p.source_map).map((x) => x.split("="));
    if (pairs.some((a) => a.length !== 2 || !a[0] || !a[1]))
      errors.source_map = "请输入目标通道=源通道，例如 Fp1=E22。";
    else if ([0, 1].some((k) => new Set(pairs.map((a) => a[k])).size !== pairs.length))
      errors.source_map = "每个目标和源通道只能出现一次。";
  }
  return errors;
}
function PreFields({ data: p, onChange, issues }) {
  const put = (key, value) => onChange({ ...p, [key]: value });
  const field = (key, label, hint = "", type = "number") => (
    <Field
      key={key}
      label={label}
      type={type}
      issue={issues[key]}
      value={listText(p[key])}
      placeholder={hint}
      onChange={(value) => put(key, value)}
    />
  );
  const advanced = Object.keys(issues).some((k) =>
    [
      "events_tsv",
      "input_sfreq",
      "target_count",
      "target_channels",
      "input_channels",
      "online_reference",
      "source_map",
    ].includes(k),
  );
  return (
    <div className="e-stack">
      <div className="e-form-grid">
        {field("target_sfreq", "目标采样率 (Hz)")}
        {field("window_seconds", "窗长 (s)")}
        {field("stride_seconds", "步长 (s)", "默认等于窗长")}
        {field("bandpass_low", "带通下限 (Hz)")}
        {field("bandpass_high", "带通上限 (Hz)")}
        {field("notch_freqs", "陷波频率 (Hz)", "留空禁用", "text")}
      </div>
      <div className="e-form-grid">
        <SelectField
          label="ICA 去眼电"
          value={p.use_ica ? p.ica_mode : "none"}
          options={[
            ["none", "关闭"],
            ["real_eog", "真实 EOG"],
            ["auto", "自动选择"],
            ["proxy", "额区代理"],
          ]}
          onChange={(mode) => onChange({ ...p, use_ica: mode !== "none", ica_mode: mode })}
        />
        {field("eog_channels", "EOG 通道", "如 VEOG, HEOG", "text")}
        {field("min_keep_fraction", "最小保留比例 (0–1)")}
      </div>
      <small>ICA 选择真实 EOG 时，缺少可用眼电通道会跳过该步骤。请以实际运行记录为准。</small>
      <details className="e-detail">
        <summary>
          通道方案、事件与高级参数{advanced && <span className="e-issue"> · 有参数需修改</span>}
        </summary>
        <div className="e-stack">
          <small>目标数与目标列表只能选择一项。多个通道或频率用逗号分隔。</small>
          <div className="e-form-grid">
            {field("target_count", "目标通道数", "按原通道")}
            {field("target_channels", "目标通道列表", "F3, F4, C3, C4", "text")}
            {field("online_reference", "在线参考通道", "可选", "text")}
            {field("montage", "电极布局", "可选", "text")}
            <Field
              label="通道映射"
              issue={issues.source_map}
              value={
                typeof p.source_map === "string"
                  ? p.source_map
                  : Object.entries(p.source_map || {})
                      .map(([a, b]) => a + "=" + b)
                      .join(", ")
              }
              onChange={(x) => put("source_map", x)}
              placeholder="Fp1=E22, Fp2=E9"
            />
            {field("events_tsv", "事件 TSV 绝对路径", "位于数据根目录", "text")}
            {field("input_sfreq", "输入采样率 (Hz)", "从文件读取")}
            {field("input_channels", "输入通道名", "保持原顺序", "text")}
            <SelectField
              label="数值文件缺省单位"
              value={p.mat_unit}
              options={["V", "mV", "uV"]}
              onChange={(x) => put("mat_unit", x)}
            />
          </div>
          <div className="e-row">
            {[
              ["ignore_annotations", "忽略注释"],
              ["interpolate_missing", "插值缺失通道"],
              ["use_cache", "复用已验证的缓存"],
            ].map(([k, label]) => (
              <Toggle key={k} label={label} checked={p[k]} onChange={(x) => put(k, x)} />
            ))}
          </div>
        </div>
      </details>
    </div>
  );
}
function Preprocess({ c }) {
  const [proposal, setProposal] = useState(null);
  const [expanded, expand] = useState(true);
  const issues = preIssues(c.pre, c.record?.sfreq),
    invalid = Object.keys(issues).length > 0;
  if (c.isReady)
    return (
      <Panel title="当前记录已分窗">
        <p>重新预处理需要连续信号。可返回原始记录，或直接查看现有结果。</p>
        <div className="e-row">
          {c.allowed("inspect_output_metadata") && (
            <Button onClick={() => c.run("inspect_output_metadata")}>查看处理参数</Button>
          )}
          <Button onClick={() => c.choose("demo", { name: "continuous" })}>打开连续示例</Button>
        </div>
      </Panel>
    );
  function preview() {
    try {
      c.act("prepare", { tool: "preprocess_eeg", params: cleanPre(c.pre) });
    } catch (e) {
      c.setAlert(e.message);
    }
  }
  return (
    <div className={"e-pre-layout" + (expanded && c.signal ? " split" : "")}>
      {expanded && c.signal && <InputPreview c={c} />}
      <aside className="e-inspector" aria-label="预处理参数区">
        <Panel
          title="预处理参数"
          sub="仅处理当前连续信号。先预览，确认后另存。"
          tools={
            <div className="e-row">
              {c.signal && (
                <Button icon={Columns2} onClick={() => expand(!expanded)}>
                  {expanded ? "收起预览" : "展开预览"}
                </Button>
              )}
              <Button
                icon={RotateCcw}
                onClick={() => {
                  c.setDraft({});
                  setProposal(null);
                  c.setAlert("");
                }}
              >
                恢复默认
              </Button>
              <Button
                icon={SlidersHorizontal}
                onClick={() => c.run("propose_preprocessing", {}, (r) => setProposal(r.result))}
              >
                建议参数
              </Button>
            </div>
          }
        >
          {proposal && (
            <Note>
              <div className="e-stack">
                <strong>基于快速质控的建议 · {statusText[proposal.qc.status]}</strong>
                <span>
                  {proposal.proposal.target_sfreq} Hz · {proposal.proposal.bandpass_low}–
                  {proposal.proposal.bandpass_high} Hz · ICA {proposal.proposal.use_ica ? "开启" : "关闭"} ·
                  异常通道 {proposal.qc.flagged_channels.join(", ") || "无"}
                </span>
                <div>
                  <Button
                    onClick={() => {
                      c.setDraft({ ...c.pre, ...omitSource(proposal.proposal) });
                      setProposal(null);
                    }}
                  >
                    填入建议，暂不执行
                  </Button>
                </div>
              </div>
            </Note>
          )}
          {(c.record.n_channels === 1 ||
            Number(c.pre.target_count) === 1 ||
            splitNames(listText(c.pre.target_channels)).length === 1) && (
            <Note warn>输出只有一个 EEG 通道时会跳过公共平均参考，无法进行通道间连接分析。</Note>
          )}
          <PreFields data={c.pre} issues={issues} onChange={c.setDraft} />
          <div className="e-row spread e-below e-approval-bar">
            <small>{invalid ? "请先修改标记的参数。" : "确认前不会运行预处理。"}</small>
            <Button icon={ClipboardCheck} kind="primary" disabled={invalid} onClick={preview}>
              预览参数
            </Button>
          </div>
        </Panel>
      </aside>
    </div>
  );
}
function InputPreview({ c }) {
  const [power, showPower] = useState(false);
  const d = c.signal;
  return (
    <div data-testid="input-preview" className="e-preview">
      <Panel
        title="输入信号"
        sub={d.sfreq + " Hz · " + d.channels.length + " 通道 · 未应用草稿参数"}
        tools={<WindowStepper c={c} />}
      >
        <div className="e-row">
          <Button kind="pill" aria-pressed={!power} onClick={() => showPower(false)}>
            波形
          </Button>
          <Button kind="pill" aria-pressed={power} onClick={() => showPower(true)}>
            功率谱
          </Button>
        </div>
        {power ? <Spectrum c={c} /> : <TraceChart c={c} />}
        <ChannelPicker c={c} />
        <small>窗口数会受有效区间、注释、步长及剔除规则影响。输出质控中可核对保留情况。</small>
        {d.unit_assumed && <Note warn>文件未提供单位，输入预览按 {d.source_unit} 读取。请先确认单位。</Note>}
      </Panel>
    </div>
  );
}
function Batch({ c }) {
  const [p, setP] = useState(c.defaults.preprocess_eeg);
  const [batch, setBatch] = useState(c.defaults.batch_preprocess);
  const issues = preIssues(p);
  const previous = c.state.jobs.filter((x) => x.tool === "batch_preprocess");
  function preview() {
    try {
      c.act("prepare", {
        tool: "batch_preprocess",
        params: { ...batch, source_dir: c.folder, preprocessing: cleanPre(p) },
      });
    } catch (e) {
      c.setAlert(e.message);
    }
  }
  return (
    <div className="e-stack">
      <Panel
        title="目录批处理"
        sub="处理连续记录，排除输出目录及已分窗输入。预检后可逐一核对清单。"
        tools={
          <Button icon={FolderOpen} onClick={() => c.setModal("browse")}>
            选择目录
          </Button>
        }
      >
        <Field label="数据根目录内的路径" value={c.folder} onChange={c.setFolder} />
        <small className="e-path">数据根目录 · {c.state.data_root}</small>
        <div className="e-row">
          <Field
            type="number"
            label="最多处理文件数"
            value={batch.max_files}
            onChange={(x) => setBatch({ ...batch, max_files: x })}
          />
          <Toggle
            label="包含子目录"
            checked={batch.recursive}
            onChange={(x) => setBatch({ ...batch, recursive: x })}
          />
          <Toggle
            label="单个失败后继续"
            checked={batch.continue_on_error}
            onChange={(x) => setBatch({ ...batch, continue_on_error: x })}
          />
        </div>
        <PreFields data={p} issues={issues} onChange={setP} />
        <div className="e-row spread e-below">
          <small>批次使用独立参数，不继承当前记录。</small>
          <Button kind="primary" icon={ListChecks} disabled={Object.keys(issues).length > 0} onClick={preview}>
            预检批次
          </Button>
        </div>
      </Panel>
      {previous.length > 0 && (
        <Panel title="最近批次">
          {previous.slice(0, 6).map((j) => (
            <Job key={j.id} job={j} c={c} />
          ))}
        </Panel>
      )}
    </div>
  );
}
function Confirmation({ c, errors }) {
  const r = c.review,
    batch = r.tool === "batch_preprocess",
    initial = batch ? r.params.preprocessing : r.params;
  const [edit, toggle] = useState(false),
    [p, setP] = useState(omitSource(initial));
  const [opts, setOpts] = useState(omitSource(r.params));
  const issues = preIssues(p);
  function close() {
    c.setReview(null);
    c.act("cancel");
  }
  function revise() {
    try {
      const params = batch ? { ...opts, preprocessing: cleanPre(p) } : cleanPre(p);
      c.act("edit", { id: r.thread, ticket: r.ticket, params }, () => toggle(false));
    } catch (e) {
      c.setAlert(e.message);
    }
  }
  const t = r.params;
  const labels = {
    window_seconds: "窗长 (s)",
    stride_seconds: "步长 (s)",
    bandpass_low: "带通下限 (Hz)",
    bandpass_high: "带通上限 (Hz)",
    notch_freqs: "陷波 (Hz)",
    use_ica: "ICA",
    ica_mode: "ICA 模式",
    target_sfreq: "目标采样率 (Hz)",
    target_channels: "目标通道",
    target_count: "目标通道数",
    input_channels: "输入通道",
    input_sfreq: "输入采样率 (Hz)",
    mat_unit: "输入单位",
    recursive: "包含子目录",
    max_files: "文件数上限",
    continue_on_error: "失败后继续",
    use_cache: "缓存",
  };
  const renderChange = (value) =>
    value == null
      ? "默认"
      : typeof value === "boolean"
        ? value
          ? "开启"
          : "关闭"
        : typeof value === "object"
          ? JSON.stringify(value)
          : String(value);
  return (
    <Overlay title={(r.thread ? "Agent 审批 · " : "确认 · ") + c.state.titles[r.tool]} wide close={close}>
      <div className="e-stack" data-testid="confirmation">
        {errors}
        <b className="e-path">{batch ? t.source_dir : t.source}</b>
        {r.thread && (
          <small>
            任务 {r.thread} · {r.round ? "已修改 " + r.round + " 次，仍需明确批准" : "首次审批"}
          </small>
        )}
        {r.changes && !!Object.keys(r.changes).length && (
          <Table
            head={["参数", "修改前", "修改后"]}
            rows={Object.entries(r.changes).map(([key, [old, value]]) => [
              labels[key] || key,
              renderChange(old),
              renderChange(value),
            ])}
          />
        )}
        {r.thread && !batch && t.source !== c.state.source && (
          <Note warn>审批的是上方任务输入，和正在查看的文件不同。运行后保留当前选择。</Note>
        )}
        {edit ? (
          <>
            <PreFields data={p} issues={issues} onChange={setP} />
            {batch && (
              <div className="e-row">
                <Field
                  label="最多文件数"
                  value={opts.max_files}
                  type="number"
                  onChange={(x) => setOpts({ ...opts, max_files: x })}
                />
                <Toggle
                  label="包含子目录"
                  checked={opts.recursive}
                  onChange={(v) => setOpts({ ...opts, recursive: v })}
                />
                <Toggle
                  label="遇错继续"
                  checked={opts.continue_on_error}
                  onChange={(v) => setOpts({ ...opts, continue_on_error: v })}
                />
              </div>
            )}
            <div className="e-row">
              <Button onClick={() => toggle(false)}>返回核对</Button>
              <Button kind="primary" disabled={Object.keys(issues).length > 0} onClick={revise}>
                修改并重新审批
              </Button>
            </div>
          </>
        ) : (
          <>
            <Table
              head={["处理设置", "将提交的值"]}
              rows={[
                [
                  "采样率 / 带通",
                  initial.target_sfreq + " Hz · " + initial.bandpass_low + "–" + initial.bandpass_high + " Hz",
                ],
                [
                  "请求窗长 / 步长",
                  initial.window_seconds + " s / " + (initial.stride_seconds ?? initial.window_seconds) + " s",
                ],
                [
                  "实际窗长 / 步长",
                  fmt(r.effective.window_seconds, 6) +
                    " s / " +
                    fmt(r.effective.stride_seconds, 6) +
                    " s · " +
                    r.effective.window_samples +
                    " / " +
                    r.effective.stride_samples +
                    " 点",
                ],
                ["数值文件缺省单位", initial.mat_unit + " · NPZ 已声明单位时采用文件值"],
                ...(initial.input_sfreq ? [["指定输入采样率", initial.input_sfreq + " Hz"]] : []),
                ...(initial.input_channels ? [["指定输入通道", initial.input_channels.join("，")]] : []),
                ["陷波", initial.notch_freqs.length ? initial.notch_freqs.join(", ") + " Hz" : "关闭"],
                [
                  "ICA",
                  initial.use_ica
                    ? { none: "关闭", real_eog: "真实 EOG", proxy: "额区代理", auto: "自动选择" }[
                        initial.ica_mode
                      ]
                    : "关闭",
                ],
                ["最小保留比例", fmt(initial.min_keep_fraction * 100) + "%"],
                ["注释与事件", initial.ignore_annotations ? "忽略注释" : initial.events_tsv || "按文件注释"],
                ["目标通道", initial.target_channels?.join(", ") || initial.target_count || "按输入方案"],
                [
                  "插值 / 缓存",
                  (initial.interpolate_missing ? "开" : "关") + " / " + (initial.use_cache ? "开" : "关"),
                ],
              ]}
            />
            {r.plan && (
              <div className="e-stack">
                <b>
                  可处理 {r.plan.n_files_discovered} 条 · 跳过 {r.plan.skipped.length} 条
                  {r.retry ? " · 仅重试失败或未执行项" : ""}
                </b>
                <Table
                  head={["文件", "预检"]}
                  rows={[
                    ...r.plan.files.map((x) => [x.source, sizeText(x.size_bytes)]),
                    ...r.plan.skipped.map((x) => [x.source, warningText(x.reason)]),
                  ]}
                />
              </div>
            )}
            {r.warnings.map((w, i) => (
              <Note key={i} warn>
                {warningText(w)}
              </Note>
            ))}
            <Details data={r.params} label="完整执行参数" />
            <div className="e-row spread e-confirm-foot">
              <Button onClick={close}>{r.thread ? "稍后处理" : "取消"}</Button>
              <div className="e-row">
                {r.thread && (
                  <>
                    <Button
                      onClick={() => {
                        c.setReview(null);
                        c.act("reject", { id: r.thread, version: r.version });
                      }}
                    >
                      拒绝
                    </Button>
                    <Button disabled={r.round >= 2} onClick={() => toggle(true)}>
                      修改参数
                    </Button>
                  </>
                )}
                <Button
                  kind="primary"
                  icon={Play}
                  disabled={!!c.busy || r.plan?.n_files_discovered === 0}
                  onClick={c.confirm}
                >
                  {r.thread ? "批准运行" : "确认运行"}
                </Button>
              </div>
            </div>
          </>
        )}
      </div>
    </Overlay>
  );
}

function warningText(text) {
  const messages = {
    "Sub-2-second windows": "窗长不足 2 秒，δ 等低频成分的估计可能不稳定。",
    "Window contains fewer": "当前窗长在高通截止频率下不足 3 个周期，边缘效应可能较强。",
    "Stride exceeds": "步长大于窗长，部分时间段将跳过。",
    "Upsampling does not": "升采样无法恢复原采样率对应的奈奎斯特频率以上的信息。",
    "ICA needs": "ICA 需要足够长的连续数据，不能只用短窗训练。",
    "Interpolated channels": "插值通道属于估算值，请在分析中注明。",
    "Already windowed NPZ": "输入已经分窗，请选择连续记录。",
    "Fewer than 16 target": "每窗不到 16 个采样点，请增加窗长或采样率。",
    "The stride must be at least": "步长过小，舍入后不足一个采样点。",
  };
  return Object.entries(messages).find(([key]) => text.startsWith(key))?.[1] || text;
}
