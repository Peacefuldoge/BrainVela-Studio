// The server owns the method catalogue and parameter ranges. A draft only
// survives navigation within the selected recording / session.
function transformInput(c) {
  const d = c.signal;
  if (!d || d.source !== c.state.source) return c.transform?.info;
  const continuous = d.kind === "continuous";
  return {
    channels: d.channels,
    sfreq: d.sfreq,
    n_windows: continuous ? 1 : d.n_windows,
    n_samples: Math.round((continuous ? d.recording_seconds : d.window_seconds) * d.sfreq),
    kind: d.kind,
  };
}
function transformDraft(c, info) {
  const counts = info.kind === "counts";
  return {
    method: "fft",
    channel: info.channels.includes(c.view.channel) ? c.view.channel : info.channels[0],
    window: info.kind === "windowed" ? (c.signal?.window ?? 0) + 1 : 1,
    start_sec: info.kind === "continuous" ? c.signal?.window_start_sec || 0 : 0,
    duration_sec: 2,
    start_sample: 1,
    sample_count: 1000,
    detrend: counts ? "constant" : "none",
    options: {},
    editing: true,
    ...c.transform,
  };
}
// Match Python round() at exact half-sample boundaries.
function tfRound(n) {
  const lower = Math.floor(n);
  return n - lower === 0.5 && lower % 2 === 0 ? lower : Math.round(n);
}
function transformNumberIssue(f, value) {
  if (value == null || value === "") return f.default === null ? "" : "请填写数值";
  const n = Number(value);
  if (!Number.isFinite(n)) return "请填写有限数值";
  if (f.type === "int" && !Number.isInteger(n)) return "请填写整数";
  if (f.min != null && n < f.min) return "最小为 " + f.min;
  if (f.max != null && n > f.max) return "最大为 " + f.max;
  return "";
}
function transformParams(draft, spec, info) {
  const windowed = info.kind === "windowed",
    counts = info.kind === "counts";
  const params = {
    method: spec.method,
    channel: draft.channel,
    window: windowed ? Number(draft.window) - 1 : 0,
    detrend: draft.detrend,
  };
  const issues = {};
  if (windowed)
    issues.window = transformNumberIssue({ type: "int", min: 1, max: info.n_windows }, draft.window);
  const from = counts ? "start_sample" : "start_sec",
    length = counts ? "sample_count" : "duration_sec";
  params[from] = Number(draft[from]) - (counts ? 1 : 0);
  params[length] = Number(draft[length]);
  issues[from] = transformNumberIssue({ min: counts ? 1 : 0, type: counts ? "int" : "number" }, draft[from]);
  issues[length] = transformNumberIssue(counts ? { type: "int", min: 32, max: 65536 } : {}, draft[length]);
  const start = counts ? params[from] : tfRound(params[from] * info.sfreq);
  const wanted = counts ? params[length] : tfRound(params[length] * info.sfreq);
  const count = Math.min(wanted, info.n_samples - start);
  const decomposition = ["emd", "eemd", "ceemdan", "hht"].includes(draft.method);
  const limit = decomposition ? 16384 : 65536;
  if (!issues[from] && start >= info.n_samples)
    issues[from] = "起点须早于" + (windowed ? "当前窗" : "记录") + "末尾";
  if (!issues[from] && !issues[length]) {
    if (count < 32) issues[length] = "片段至少需要 32 个采样点";
    else if (count > limit) issues[length] = "片段最多 " + limit + " 点，请缩短片段";
  }
  const values = Object.fromEntries(spec.fields.map((f) => [f.name, draft.options[f.name] ?? f.default]));
  const fields = spec.fields.filter((f) =>
    Object.entries(f.when || {}).every(([k, opts]) => opts.includes(values[k])),
  );
  for (const f of fields) {
    const v = values[f.name];
    if (f.type === "select") params[f.name] = v;
    else {
      issues[f.name] = transformNumberIssue(f, v);
      if (v !== "" && v != null) params[f.name] = Number(v);
    }
  }
  if (params.trials && count * params.trials > 262144) issues.trials = "试验次数 × 片段点数不可超过 262144";
  if (params.noise_ratio === 0) issues.noise_ratio = "噪声系数须大于 0";
  const high = counts ? "fmax_cps" : "fmax_hz",
    low = counts ? "fmin_cps" : "fmin_hz";
  const nyquist = counts ? 0.5 : info.sfreq / 2;
  const wavelet = ["cwt", "morlet"].includes(spec.method);
  if (params[high] > nyquist || (wavelet && params[high] === nyquist))
    issues[high] = (wavelet ? "须低于 " : "不可超过 ") + fmt(nyquist, 5) + (counts ? " cycles/sample" : " Hz");
  if (params[high] > 0 && params[high] <= params[low]) issues[high] = "上限须高于频率下限";
  if (wavelet) {
    const top = params[high] || (counts ? 0.4 : Math.min(45, 0.4 * info.sfreq));
    if (params[low] >= top && !params[high]) issues[low] = "须低于自动上限 " + fmt(top, 5);
    if (params.n_freqs * count > 2 ** 21) issues.n_freqs = "矩阵过大，请减少频率点数或缩短片段";
  }
  if (["fft", "stft"].includes(spec.method)) {
    const frame = counts ? params.window_samples : tfRound(params.window_seconds * info.sfreq);
    const nfft = spec.method === "stft" ? Math.min(count, Math.max(8, frame)) : count;
    if (params.n_fft > 0 && params.n_fft < nfft) issues.n_fft = "请填 0 或至少 " + nfft + " 点";
    if (spec.method === "stft") {
      const hop = Math.max(1, nfft - tfRound(nfft * params.overlap));
      const frames = 1 + Math.floor((count - nfft) / hop);
      const points = params.n_fft || nfft;
      if ((Math.floor(points / 2) + 1) * frames > 2 ** 21)
        issues.n_fft = "矩阵过大，请减少 FFT 点数、重叠比例或片段长度";
      if (params[high] > 0 && params[high] < (counts ? 1 : info.sfreq) / points)
        issues[high] = "上限须覆盖至少一个非零频点";
    }
  }
  if (spec.method === "wpd" && params.level > 0 && params.node_index >= 2 ** params.level)
    issues.node_index = "此层最大节点序号为 " + (2 ** params.level - 1);
  const valid = info.channels.includes(params.channel) && !Object.values(issues).some(Boolean);
  const clipped = counts ? count < wanted : params.duration_sec > (info.n_samples - start) / info.sfreq + 1e-12;
  return { params, count, start, clipped, fields, values, issues, valid };
}
function TransformMethods({ methods, selected, choose, busy }) {
  const groups = [...new Set(methods.map((m) => m.group))];
  return (
    <div className="e-tf-methods" data-testid="transform-methods">
      {groups.map((group) => (
        <div className="e-tf-family" key={group}>
          <small>{group}</small>
          <div className="e-row">
            {methods
              .filter((m) => m.group === group)
              .map((m) => (
                <Button
                  key={m.method}
                  title={m.title + " · " + m.description}
                  kind="small"
                  disabled={busy}
                  aria-pressed={selected === m.method}
                  onClick={() => choose(m.method)}
                >
                  {m.method.toUpperCase()}
                </Button>
              ))}
          </div>
        </div>
      ))}
    </div>
  );
}
function tfChoice(name) {
  return (
    {
      boxcar: "矩形窗 · boxcar",
      hann: "汉宁窗 · hann",
      hamming: "汉明窗 · hamming",
      symmetric: "对称延拓",
      periodization: "周期延拓",
      emd: "EMD",
      eemd: "EEMD",
      ceemdan: "CEEMDAN",
    }[name] || name
  );
}
function TransformOptions({ config, update }) {
  const { fields, values, issues } = config;
  if (!fields.length) return <small>此方法使用所选片段直接计算，无需额外参数。</small>;
  return (
    <div className="e-tf-fields">
      {fields.map((f) => (
        <div key={f.name} data-testid={"transform-field-" + f.name}>
          {f.type === "select" ? (
            <SelectField
              label={f.label}
              value={values[f.name]}
              options={f.choices.map((v) => [v, tfChoice(v)])}
              onChange={(x) => update(f.name, x)}
            />
          ) : (
            <Field
              label={f.label}
              type="number"
              value={values[f.name]}
              min={f.min}
              max={f.max}
              placeholder={f.default === null ? "自动" : ""}
              issue={issues[f.name]}
              onChange={(x) => update(f.name, x)}
            />
          )}
          {f.hint && <small>{f.hint}</small>}
        </div>
      ))}
    </div>
  );
}
function TransformSetup({ info, draft, spec, config, update, run, busy, close }) {
  const { issues, count, clipped, start, valid } = config;
  const counts = info.kind === "counts",
    windowed = info.kind === "windowed";
  const scope = windowed ? "当前窗" : "整条记录";
  return (
    <Panel
      title={spec.title}
      sub={spec.description}
      tools={
        close && (
          <Button kind="ghost" icon={ArrowLeft} onClick={close}>
            返回上次结果
          </Button>
        )
      }
    >
      <fieldset disabled={busy} className="e-tf-setup">
        <div>
          <div className="e-row spread">
            <b>分析片段</b>
            <small>
              {scope} ·{" "}
              {counts
                ? info.n_samples + " 点"
                : fmt(info.n_samples / info.sfreq, 4) + " s · " + info.sfreq + " Hz"}
            </small>
          </div>
          <div className="e-tf-fields">
            <SelectField
              label="分析通道"
              options={info.channels}
              value={draft.channel}
              onChange={(channel) => update({ channel })}
            />
            {windowed && (
              <Field
                type="number"
                label="窗口序号"
                min={1}
                max={info.n_windows}
                value={draft.window}
                issue={issues.window}
                onChange={(window) => update({ window })}
              />
            )}
            {counts ? (
              <>
                <Field
                  type="number"
                  label="起始采样点"
                  min={1}
                  max={info.n_samples}
                  value={draft.start_sample}
                  issue={issues.start_sample}
                  onChange={(start_sample) => update({ start_sample })}
                />
                <Field
                  type="number"
                  label="片段点数"
                  min={32}
                  max={65536}
                  value={draft.sample_count}
                  issue={issues.sample_count}
                  onChange={(sample_count) => update({ sample_count })}
                />
              </>
            ) : (
              <>
                <Field
                  type="number"
                  label="起点 (s)"
                  min={0}
                  value={draft.start_sec}
                  issue={issues.start_sec}
                  onChange={(start_sec) => update({ start_sec })}
                />
                <Field
                  type="number"
                  label="时长 (s)"
                  min={0}
                  value={draft.duration_sec}
                  issue={issues.duration_sec}
                  onChange={(duration_sec) => update({ duration_sec })}
                />
              </>
            )}
            <SelectField
              label="去趋势"
              value={draft.detrend}
              options={[
                ["none", "保留原值"],
                ["constant", "减去均值"],
                ["linear", "移除线性趋势"],
              ]}
              onChange={(detrend) => update({ detrend })}
            />
          </div>
          <small>
            {counts ? "记录采样点从 1 编号，图内相对采样点从 0 开始。" : "起点相对" + scope + "开头。"}
            {windowed ? "窗口序号从 1 开始，片段不跨窗。" : ""}去趋势只影响本次计算。
          </small>
        </div>
        <div>
          <div className="e-row spread">
            <b>方法参数</b>
            <Button kind="ghost small" icon={RotateCcw} onClick={() => update({ options: {} })}>
              恢复默认参数
            </Button>
          </div>
          <TransformOptions
            config={config}
            update={(key, v) => update({ options: { ...draft.options, [key]: v } })}
          />
        </div>
      </fieldset>
      <div className="e-row e-below spread">
        <div className="e-tf-ready">
          {valid ? (
            <>
              <strong>
                {draft.channel} ·{" "}
                {counts
                  ? "采样点 " + (start + 1) + " – " + (start + count)
                  : fmt(start / info.sfreq, 5) + " – " + fmt((start + count) / info.sfreq, 5) + " s"}{" "}
                · {count} 点
              </strong>
              <small className={clipped ? "e-tf-warning" : ""}>
                {clipped ? "片段已缩短至" + scope + "末尾。" : ""}结果将保存在当前项目。
              </small>
            </>
          ) : (
            <small className="e-tf-warning">请先调整标出的参数。</small>
          )}
        </div>
        <Button kind="primary" icon={Play} disabled={busy || !valid} onClick={run}>
          {busy ? "请稍候…" : "运行变换"}
        </Button>
      </div>
    </Panel>
  );
}

const tfCountsHint =
  "未标定计数。横轴按采样点或归一化频率（cycles/sample）显示，振幅以计数表示。请勿与已标定信号直接比较。";
function TransformDesk({ c }) {
  const info = transformInput(c);
  const allowed = c.allowed("transform_eeg");
  const requested = useRef(false);
  const methods = c.state.transforms || [];
  const busy = !!c.busy;
  const update = (patch) => c.setTransform((old) => ({ ...old, ...patch }));
  const load = () => c.act("transform_info", {}, (r) => update({ info: r.info }));
  useEffect(() => {
    if (allowed && !busy && !info && !requested.current) {
      requested.current = true;
      load();
    }
  }, [allowed, busy, info]);
  if (!allowed || !methods.length)
    return (
      <Empty title="这条记录暂不能直接变换" icon={Waves}>
        <p>
          {c.record.kind === "counts"
            ? "计数文件尚未标定。请先核对采样率和单位，转换为连续信号。"
            : "请打开受支持的连续信号或分窗 NPZ。"}
        </p>
        <Button onClick={() => c.go("signal")}>返回信号分析</Button>
      </Empty>
    );
  if (!info?.channels?.length)
    return (
      <Empty title={busy ? "正在读取 EEG 通道…" : "未找到可用的 EEG 通道"}>
        {!busy && (
          <Button icon={RefreshCw} onClick={load}>
            重新读取
          </Button>
        )}
      </Empty>
    );
  const draft = transformDraft(c, info);
  const { row, other, editing } = draft;
  const spec = methods.find((m) => m.method === draft.method) || methods[0];
  const config = transformParams(draft, spec, info);
  const run = () =>
    c.run("transform_eeg", config.params, (result) => {
      if (!result?.result?.plots?.length || result.status === "failed") {
        c.setAlert(result?.result?.error || result?.file_warning || "本次变换未得到可绘制的数据。");
        return;
      }
      update({ ...draft, row: result, other: null, editing: false });
    });
  function compare(id) {
    if (!id) return update({ other: null });
    const wanted = c.state.results.find((r) => String(r.id) === id);
    if (!wanted || wanted.id === row.id) return;
    c.act("pair", { ids: [row.id, wanted.id] }, (r) => {
      const current = r.pair.find((item) => item.id === row.id);
      const other = r.pair.find((item) => item.id === wanted.id);
      if (current && other) update({ row: current, other });
    });
  }
  return (
    <div className="e-stack e-tf-desk">
      <TransformMethods
        methods={methods}
        selected={editing ? spec.method : row.result.method}
        busy={busy}
        choose={(method) =>
          update({ method, editing: true, options: method === draft.method ? draft.options : {} })
        }
      />
      {editing ? (
        <>
          {info.kind === "counts" ? <Note warn>{tfCountsHint}</Note> : <UnitWarning signal={c.signal} />}
          {info.kind !== "counts" && info.warnings?.length > 0 && <Note warn>{info.warnings.join(" ")}</Note>}
          <TransformSetup
            info={info}
            draft={draft}
            spec={spec}
            config={config}
            busy={busy}
            update={update}
            run={run}
            close={row && (() => update({ editing: false }))}
          />
        </>
      ) : (
        <TransformReview
          c={c}
          row={row}
          other={other}
          edit={() => update({ editing: true })}
          compare={compare}
        />
      )}
    </div>
  );
}
function TransformReview({ c, row, other, edit, compare }) {
  const rows = other ? [row, other] : [row];
  const counts = row.result.kind === "counts";
  const prior = c.state.results.filter(
    (x) =>
      x.tool === "transform_eeg" &&
      x.status === "completed" &&
      x.id !== row.id &&
      (x.transform_kind === "counts") === counts,
  );
  return (
    <>
      <div className="e-row spread e-tf-actions">
        <div className="e-row">
          <Button icon={Settings2} kind="tint" onClick={edit}>
            调整参数
          </Button>
          <SelectField
            label="选择对照结果"
            value={other?.id || ""}
            disabled={!prior.length || !!c.busy}
            onChange={compare}
            options={[
              ["", prior.length ? "单图查看" : "再次运行后可对照"],
              ...prior.map((x) => [x.id, "#" + x.id + " · " + x.title + " · " + baseName(x.source)]),
            ]}
          />
        </div>
        <Button
          icon={FileDown}
          disabled={!!c.busy}
          onClick={() => c.act("bundle", { ids: rows.map((r) => r.id) })}
        >
          {other ? "导出对照报告" : "导出报告"}
        </Button>
      </div>
      {other && (
        <small>
          两图使用各自的坐标范围和刻度。比较前请核对{counts ? "列号和采样点范围" : "通道和采样率"}
          、变换方法及实际参数。
        </small>
      )}
      <div className={other ? "e-twins" : "e-stack"}>
        {rows.map((r, i) => (
          <Panel
            key={r.id}
            title={(other ? (i ? "B · " : "A · ") : "") + r.result.title}
            sub={"#" + r.id + " · " + baseName(r.source) + " · " + stampText(r.created)}
            tools={
              <div className="e-row">
                {r.files
                  .filter((f) => /\.(npz|csv)$/i.test(f.name))
                  .map((f) => (
                    <Button
                      kind="small"
                      key={f.index}
                      title={f.name + " · " + sizeText(f.bytes)}
                      icon={Download}
                      disabled={!!c.busy}
                      onClick={() => c.act("download", { id: r.id, index: f.index })}
                    >
                      {f.name.endsWith(".csv") ? "下载主图 CSV" : "下载 NPZ"}
                    </Button>
                  ))}
                <Button kind="small" onClick={() => c.openResult(r.id)}>
                  结果详情
                </Button>
              </div>
            }
          >
            <TransformResult c={c} row={r} compact={!!other} />
            {r.file_warning && <Note warn>{r.file_warning}</Note>}
          </Panel>
        ))}
      </div>
      {other && row.transform_comparison && <TransformDeltas data={row.transform_comparison} />}
    </>
  );
}
const tfExportHint = "报告包和 NPZ 含完整系数及可还原波形的分析片段。分享前请核对记录标识与数据授权。";
const tfDetrends = { none: "保留原值", constant: "减去均值", linear: "移除线性趋势" };
const tfEffectiveLabels = {
  window_samples: "窗长 (采样点)",
  hop_samples: "步长 (采样点)",
  unused_samples: "末尾未纳入点数",
  frame_count: "分析窗数量",
  bin_width_hz: "频点间距 (Hz)",
  bin_width_cps: "频点间距 (cycles/sample)",
  enbw_hz: "等效噪声带宽 (Hz)",
  enbw_cps: "等效噪声带宽 (cycles/sample)",
  coherent_gain: "相干增益",
  reconstruction_target: "逆变换重构对象",
  frequency_spacing: "频率间距模式",
  node_paths: "节点路径",
  max_level: "可用最大层数",
  fmin_hz: "最低频率 (Hz)",
  fmax_hz: "最高频率 (Hz)",
  window_seconds: "窗长 (s)",
  fmin_cps: "最低归一化频率",
  fmax_cps: "最高归一化频率",
};
function TransformResult({ c, row, compact = false }) {
  const r = row.result;
  const [plot, setPlot] = useState(r.plots?.length > 1 ? 1 : 0);
  const selected = r.plots?.[plot];
  const fields = c.state.transforms?.find((m) => m.method === r.method)?.fields || [];
  const fieldNames = Object.fromEntries(fields.map((f) => [f.name, f.label]));
  const summary = Object.entries(r.summary || {}).filter(([, v]) => v != null && typeof v !== "object");
  const valueText = (v) =>
    typeof v === "number" ? fmt(v, 5) : typeof v === "boolean" ? (v ? "是" : "否") : String(v);
  if (!selected) return <Note warn>此结果缺少交互图数据，请检查输出文件。</Note>;
  return (
    <div className="e-stack e-tf-result" data-testid="transform-result">
      <div className="e-tf-context">
        <div className="e-row">
          <strong>{r.channel}</strong>
          {r.window != null && r.kind === "windowed" && <span>第 {r.window + 1} 窗</span>}
          {r.kind === "counts" ? (
            <span>
              采样点 {r.start_sample + 1} – {r.start_sample + r.n_samples}
            </span>
          ) : (
            <>
              <span>
                {fmt(r.start_sec, 5)} – {fmt(r.start_sec + r.duration_sec, 5)} s
              </span>
              <span>{r.sfreq} Hz</span>
            </>
          )}
          <span>{r.n_samples} 点</span>
          <span>{tfDetrends[r.detrend] || r.detrend}</span>
        </div>
        <small>{tfExportHint}</small>
      </div>
      {r.kind === "counts" && !r.warnings?.some((x) => x.includes("未标定")) && (
        <Note warn>{tfCountsHint}</Note>
      )}
      {r.warnings?.length > 0 && <Note warn>{r.warnings.join(" ")}</Note>}
      <div className="e-row e-tf-tabs" data-testid="transform-plots">
        {r.plots.map((p, i) => (
          <Button
            key={i}
            kind="small"
            aria-pressed={plot === i}
            onClick={() => setPlot(i)}
            data-testid={"transform-plot-" + i}
          >
            {p.title}
          </Button>
        ))}
      </div>
      <TransformViewport
        key={row.id + "-" + plot}
        c={c}
        id={row.id}
        index={plot}
        result={r}
        selected={selected}
        compact={compact}
      />
      {summary.length > 0 && (
        <div className="e-tf-summary" data-testid="transform-summary">
          {summary.map(([name, value]) => (
            <div key={name}>
              <small>{name}</small>
              <strong>{valueText(value)}</strong>
            </div>
          ))}
        </div>
      )}
      <details className="e-detail">
        <summary>实际参数与输入来源</summary>
        <small>{row.source}</small>
        <Table
          head={["参数", "实际取值"]}
          rows={Object.entries(r.effective || {}).map(([key, value]) => [
            fieldNames[key] || tfEffectiveLabels[key] || key,
            typeof value === "object" ? JSON.stringify(value) : valueText(value),
          ])}
        />
      </details>
    </div>
  );
}

function TransformViewport({ c, id, index, result, selected, compact }) {
  const [region, setRegion] = useState(null);
  const [dbRange, setDbRange] = useState(0);
  const plot = region || selected;
  const load = (xmin, xmax) =>
    c.act("transform_plot", { id, plot: index, xmin, xmax }, (r) => setRegion(r.plot));
  return (
    <TransformChart
      key={region ? plot.x[0] + "-" + plot.x[plot.x.length - 1] : "full"}
      p={plot}
      compact={compact}
      result={result}
      dbRange={dbRange}
      setDbRange={setDbRange}
      warn={c.setAlert}
      load={load}
      busy={!!c.busy}
      reset={region ? () => setRegion(null) : null}
    />
  );
}
// Coordinates are physical values, not indices. A reduced preview can have
// non-uniform sample spacing; use the actual coordinates for both drawing and picking.
const tfClamp = (x, a, b) => Math.min(b, Math.max(a, x));
const tfTick = (v) => {
  if (!Number.isFinite(v)) return "—";
  const text = String(+v.toPrecision(4));
  return text.length > 7 ? v.toExponential(1).replace("+", "") : text;
};
const tfTicks = (low, high, n) => Array.from({ length: n }, (_, i) => low + ((high - low) * i) / (n - 1));
const tfPalette = ["#211e53", "#354f91", "#227e9c", "#1ba28b", "#75c76f", "#d6df50", "#ffec82"];
function tfSeries(p) {
  const heat = p.kind === "heatmap",
    stack = p.kind === "stack",
    bar = p.kind === "bar";
  const rows = heat ? p.z : stack ? p.y : [p.y];
  let min = Infinity,
    max = -Infinity,
    best = -1,
    peak = { i: 0, j: 0 };
  const ranges = rows.map((values, j) => {
    let low = bar ? 0 : Infinity,
      high = bar ? 0 : -Infinity;
    values.forEach((v, i) => {
      // Never convert an invalid instantaneous frequency to a zero.
      if (!Number.isFinite(v)) return;
      low = Math.min(low, v);
      high = Math.max(high, v);
      if (Math.abs(v) > best) {
        best = Math.abs(v);
        peak = { i, j };
      }
    });
    min = Math.min(min, low);
    max = Math.max(max, high);
    if (low === Infinity) return [-1, 1];
    const gap = low === high ? Math.max(1, Math.abs(low) * 0.05) : (high - low) * 0.06;
    return [low >= 0 ? Math.max(0, low - gap) : low - gap, high + gap];
  });
  return { heat, stack, bar, rows, min, max, peak, ranges, n: p.x.length };
}
function tfGeometry(p, data, width, first, count, compact) {
  const { bar, stack, heat, n, ranges, rows } = data;
  const left = stack ? 78 : 57,
    right = width - 16,
    top = 13;
  const rowHeight = stack ? (compact ? 66 : 74) : compact || width < 480 ? 210 : 290;
  const bottom = top + rowHeight * (stack ? rows.length : 1);
  const last = first + count - 1;
  const edge = (coords, k, dir) =>
    coords[k] +
    (dir * (Math.abs(coords[k + dir] - coords[k]) || Math.abs(coords[k - dir] - coords[k]) || 1)) / 2;
  const a = bar ? first - 0.5 : heat || count === 1 ? edge(p.x, first, -1) : p.x[first];
  const b = bar ? last + 0.5 : heat || count === 1 ? edge(p.x, last, 1) : p.x[last];
  const xCoord = (value) => left + ((right - left) * (value - a)) / (b - a);
  const x = (i) => xCoord(bar ? i : p.x[i]);
  const xPick = (pixel) => {
    const v = a + ((b - a) * (pixel - left)) / (right - left);
    return tfClamp(bar ? Math.round(v) : nearestTime(p.x, v), first, last);
  };
  const yMin = heat ? edge(p.y, 0, -1) : 0;
  const yMax = heat ? edge(p.y, p.y.length - 1, 1) : 0;
  const yCoord = (v) => bottom - ((bottom - top) * (v - yMin)) / (yMax - yMin);
  const y = (v, j) => {
    if (heat) return yCoord(p.y[j]);
    const [low, high] = ranges[j];
    return top + (j + (high - v) / (high - low)) * rowHeight;
  };
  const yPick = (pixel) =>
    heat
      ? nearestTime(p.y, yMin + ((yMax - yMin) * (bottom - pixel)) / (bottom - top))
      : tfClamp(Math.floor((pixel - top) / rowHeight), 0, rows.length - 1);
  return {
    width,
    height: bottom + 31,
    left,
    right,
    top,
    bottom,
    rowHeight,
    first,
    last,
    count,
    x,
    xPick,
    y,
    yPick,
    xCoord,
    yCoord,
  };
}
function TransformHeat({ g, data, dbRange, factor }) {
  const ref = useRef(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas.getContext("2d");
    // Rasterise at display resolution, preserving nearest-bin boundaries.
    const w = canvas.width,
      h = canvas.height;
    const palette = document.createElement("canvas");
    palette.width = 256;
    palette.height = 1;
    const colors = palette.getContext("2d"),
      ramp = colors.createLinearGradient(0, 0, 256, 0);
    tfPalette.forEach((color, i) => ramp.addColorStop(i / (tfPalette.length - 1), color));
    colors.fillStyle = ramp;
    colors.fillRect(0, 0, 256, 1);
    const lut = new Uint32Array(colors.getImageData(0, 0, 256, 1).data.buffer);
    const image = ctx.createImageData(w, h);
    const pixels = new Uint32Array(image.data.buffer);
    const xs = Array.from({ length: w }, (_, i) => g.xPick(g.left + ((i + 0.5) * (g.right - g.left)) / w));
    for (let y = 0; y < h; y++) {
      const row = data.rows[g.yPick(g.top + ((y + 0.5) * (g.bottom - g.top)) / h)];
      for (let x = 0; x < w; x++) {
        const v = row[xs[x]];
        const t = dbRange
          ? v > 0
            ? tfClamp(1 + (factor * Math.log10(v / data.max)) / dbRange, 0, 1)
            : 0
          : (v - data.min) / (data.max - data.min || 1);
        pixels[y * w + x] = lut[Math.round(255 * t)];
      }
    }
    ctx.putImageData(image, 0, 0);
  }, [g, data, dbRange, factor]);
  return (
    <canvas
      ref={ref}
      aria-hidden="true"
      width={2 * (g.right - g.left)}
      height={2 * (g.bottom - g.top)}
      style={{ left: g.left, top: g.top, width: g.right - g.left, height: g.bottom - g.top }}
    />
  );
}
function tfCurve(values, j, g) {
  let path = "",
    connected = false;
  for (let i = g.first; i <= g.last; i++) {
    const v = values[i];
    if (!Number.isFinite(v)) {
      connected = false;
      continue;
    }
    path += (connected ? "L" : "M") + g.x(i).toFixed(2) + " " + g.y(v, j).toFixed(2);
    if (!connected && (i === g.last || !Number.isFinite(values[i + 1]))) path += "l0.1 0";
    connected = true;
  }
  return path;
}
function TransformAxes({ p, g, data }) {
  const { left, right, top, bottom, first, last, count, rowHeight, x, y } = g;
  const { heat, stack, bar, rows, ranges } = data;
  const sparse = g.width < 440;
  const xTicks = bar
    ? Array.from({ length: count }, (_, i) => i + first).filter(
        (i) => (i - first) % Math.ceil((count * 70) / (right - left)) === 0,
      )
    : count === 1
      ? [p.x[first]]
      : tfTicks(p.x[first], p.x[last], sparse ? 3 : 6);
  const yTicks = heat
    ? p.y.length === 1
      ? [p.y[0]]
      : tfTicks(p.y[0], p.y[p.y.length - 1], 5)
    : tfTicks(...ranges[0], 5);
  return (
    <>
      {xTicks.map((tick, i) => {
        const xp = bar ? x(tick) : g.xCoord(tick);
        const text = bar ? (p.labels?.[tick] ?? p.x[tick]) : tfTick(tick);
        return (
          <g key={i}>
            {!heat && <line x1={xp} x2={xp} y1={top} y2={bottom} stroke="var(--grid)" strokeDasharray="3 4" />}
            <text x={xp} y={bottom + 20} textAnchor={xp > right - 24 ? "end" : "middle"}>
              {String(text).length > 10 ? String(text).slice(0, 9) + "…" : text}
            </text>
          </g>
        );
      })}
      {!stack &&
        yTicks.map((tick, i) => {
          const yp = heat ? g.yCoord(tick) : y(tick, 0);
          return (
            <g key={i}>
              {!heat && <line x1={left} x2={right} y1={yp} y2={yp} stroke="var(--grid)" />}
              <text x={left - 7} y={yp + 4} textAnchor="end">
                {tfTick(tick)}
              </text>
            </g>
          );
        })}
      {stack &&
        rows.map((_, j) => {
          const mid = top + (j + 0.5) * rowHeight;
          const label = String(p.labels?.[j] ?? j + 1);
          return (
            <g key={j}>
              <line x1={left} x2={right} y1={mid} y2={mid} stroke="var(--grid)" />
              <text x={left - 7} y={mid + 4} textAnchor="end" className="active">
                <title>{label}</title>
                {label.length > 8 ? label.slice(0, 7) + "…" : label}
              </text>
              <text x={left - 7} y={mid - 15} textAnchor="end">
                {tfTick(ranges[j][1])}
              </text>
              <text x={left - 7} y={mid + 22} textAnchor="end">
                {tfTick(ranges[j][0])}
              </text>
            </g>
          );
        })}
      {!heat &&
        !bar &&
        rows.map((row, j) => (
          <path
            key={j}
            d={tfCurve(row, j, g)}
            fill="none"
            stroke={j % 2 ? "var(--blue)" : "var(--sea)"}
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ))}
      {bar &&
        rows[0].slice(first, last + 1).map((v, k) => {
          const w = Math.min(68, (0.72 * (right - left)) / count);
          return (
            <rect
              key={k}
              x={x(k + first) - w / 2}
              width={w}
              y={y(Math.max(0, v), 0)}
              height={Math.abs(y(0, 0) - y(v, 0))}
              rx={Math.min(3, w / 4)}
              fill="var(--sea)"
            />
          );
        })}
    </>
  );
}

const tfAxis = {
  s: "片段内时间 (s)",
  Hz: "频率 (Hz)",
  samples: "片段内采样点（从 0 起）",
  "cycles/sample": "归一化频率 (cycles/sample)",
};
function TransformChart({ p, result, compact, load, busy, reset, dbRange, setDbRange, warn }) {
  const [ref, width] = useMeasure();
  const data = useMemo(() => tfSeries(p), [p]);
  const { n, peak, rows, heat, stack, bar } = data;
  const [cursor, setCursor] = useState(peak);
  const [range, setRange] = useState({ first: 0, count: n });
  const { first, count } = range;
  const [fit, setFit] = useState(true);
  const factor = p.unit?.includes("²") ? 10 : 20;
  const scale = heat && data.max > 0 ? dbRange : 0;
  const legendLeft = scale ? "−" + scale + " dB" : tfTick(data.min);
  const legendRight = (scale ? "0 dB = " : "") + tfTick(data.max) + " " + p.unit;
  const geometryData = useMemo(() => {
    if (!fit || heat || count === n) return data;
    const y = stack ? rows.map((row) => row.slice(first, first + count)) : p.y.slice(first, first + count);
    return { ...data, ranges: tfSeries({ ...p, y }).ranges };
  }, [fit, heat, count, first, n, p, data, rows, stack]);
  const g = useMemo(
    () => tfGeometry(p, geometryData, width, first, count, compact),
    [p, geometryData, width, first, count, compact],
  );
  const axes = useMemo(() => <TransformAxes p={p} g={g} data={geometryData} />, [p, g, geometryData]);
  const save = (event) => {
    const area = event.currentTarget.closest(".e-tf-chart");
    const origin =
      result.kind === "counts"
        ? "起点 " + (result.start_sample + 1) + " 点"
        : (result.kind === "windowed" ? "第 " + (result.window + 1) + " 窗  " : "") +
          "起点 " +
          fmt(result.start_sec, 6) +
          " s";
    const title = [result.method.toUpperCase(), result.channel, origin, tfDetrends[result.detrend]].join(
      "  ·  ",
    );
    const label = [
      bar ? "类别" : tfAxis[p.x_unit] || p.x_unit,
      heat ? tfAxis[p.y_unit] || p.y_unit : p.unit,
      stack && "各行独立量程",
    ]
      .filter(Boolean)
      .join("  /  ");
    saveTransformFigure(area, p, g, title, label, legendLeft + "   →   " + legendRight).catch(() =>
      warn("当前图像导出失败。可用“导出报告”保存主图。"),
    );
  };
  const { i, j } = cursor;
  const value = rows[j][i];
  const valid = Number.isFinite(value);
  const xp = g.x(i),
    yp = valid ? g.y(value, j) : null;
  const minCount = Math.min(n, bar ? 2 : 4);
  const magnification = bar || n === 1 ? n / count : (p.x[n - 1] - p.x[0]) / (p.x[g.last] - p.x[first]);
  const zoom = (amount) => {
    const size = tfClamp(Math.round(count * amount), minCount, n);
    setRange({ first: tfClamp(i - Math.floor(size / 2), 0, n - size), count: size });
  };
  const pan = (offset) => {
    setRange({ first: offset, count });
    setCursor({ i: i + offset - first, j });
  };
  function move(e) {
    const rect = e.currentTarget.getBoundingClientRect();
    const u = g.xPick(e.clientX - rect.left),
      v = g.yPick(e.clientY - rect.top);
    if (i !== u || j !== v) setCursor({ i: u, j: v });
  }
  function keyboard(e) {
    const deltas = {
      ArrowRight: [1, 0],
      ArrowLeft: [-1, 0],
      ArrowUp: [0, heat ? 1 : -1],
      ArrowDown: [0, heat ? -1 : 1],
    };
    const pair = deltas[e.key];
    if (!pair) return;
    e.preventDefault();
    setCursor({ i: tfClamp(i + pair[0], first, g.last), j: tfClamp(j + pair[1], 0, rows.length - 1) });
  }
  return (
    <div className="e-tf-chart">
      <div className="e-row spread">
        <div className="e-row e-tf-readout" data-testid="transform-readout" aria-live="polite">
          {stack && <strong>{p.labels?.[j] || "分量 " + (j + 1)}</strong>}
          {bar ? (
            <span>{p.labels?.[i] ?? p.x[i]}</span>
          ) : (
            <span>
              {fmt(p.x[i], 6)} {p.x_unit}
            </span>
          )}
          {heat && (
            <span>
              {fmt(p.y[j], 5)} {p.y_unit}
            </span>
          )}
          <b>{valid ? fmt(value, 6) + " " + p.unit : "此点无有效值"}</b>
        </div>
        <div className="e-row e-tf-zoom">
          <Button
            kind="small"
            icon={ZoomIn}
            disabled={busy || count <= minCount}
            aria-label="横轴放大"
            title="以光标位置为中心放大"
            onClick={() => zoom(0.5)}
          />
          <span>{fmt(magnification, 1)}×</span>
          <Button
            kind="small"
            icon={ZoomOut}
            disabled={busy || count === n}
            aria-label="横轴缩小"
            title="横轴缩小"
            onClick={() => zoom(2)}
          />
          <Button
            kind="small"
            icon={RotateCcw}
            disabled={busy || count === n}
            aria-label="重置缩放"
            title="显示全部"
            onClick={() => setRange({ first: 0, count: n })}
          />
        </div>
      </div>
      <div className="e-row spread">
        <small>
          {heat ? tfAxis[p.y_unit] || p.y_unit : p.title + (p.unit ? " (" + p.unit + ")" : "")}
          {stack ? " · 各行独立量程" : ""}
        </small>
        <small>{bar ? "类别" : tfAxis[p.x_unit] || p.x_unit}</small>
      </div>
      <div ref={ref} className="e-tf-figure">
        {heat && <TransformHeat data={data} g={g} dbRange={scale} factor={factor} />}
        <svg
          data-testid={"transform-" + p.kind}
          width={g.width}
          height={g.height}
          tabIndex={0}
          role="img"
          aria-label={p.title + "，可用方向键移动光标"}
          onPointerMove={move}
          onPointerDown={move}
          onKeyDown={keyboard}
        >
          {axes}
          <line
            x1={xp}
            x2={xp}
            y1={g.top}
            y2={g.bottom}
            stroke={heat ? "white" : "var(--sub)"}
            strokeDasharray="4 3"
          />
          {heat && <line x1={g.left} x2={g.right} y1={yp} y2={yp} stroke="white" strokeDasharray="4 3" />}
          {valid && (
            <circle
              cx={xp}
              cy={yp}
              r="4"
              strokeWidth="2"
              stroke={heat ? "#fff" : "var(--paper)"}
              fill={heat ? "#122946" : "var(--sea)"}
            />
          )}
        </svg>
      </div>
      {heat && (
        <div className="e-row e-tf-legend">
          <select
            aria-label="热图色阶"
            value={scale}
            disabled={data.max <= 0}
            onChange={(e) => setDbRange(Number(e.target.value))}
          >
            <option value={0}>线性</option>
            {[40, 60, 80].map((v) => (
              <option key={v} value={v}>
                相对峰值 · {v} dB
              </option>
            ))}
          </select>
          <small>{legendLeft}</small>
          <i style={{ background: "linear-gradient(to right," + tfPalette.join(",") + ")" }} />
          <small>{legendRight}</small>
        </div>
      )}
      {count < n && (
        <input
          type="range"
          aria-label="变换图平移"
          min={0}
          max={n - count}
          step={1}
          disabled={busy}
          value={first}
          onChange={(e) => pan(e.currentTarget.valueAsNumber)}
        />
      )}
      <div className="e-row spread">
        <small>
          移动指针、点按或使用方向键读数。横轴围绕光标放大。
          {scale > 0 && "色阶相对当前图峰值，低于下限的值同色。光标保留原单位。"}
          {p.reduced && (
            <strong>图形已抽样，{n > minCount ? "放大后可加载区间明细。" : ""}完整数据见 NPZ。</strong>
          )}
        </small>
        <div className="e-row">
          {!heat && count < n && (
            <Button kind="small" aria-pressed={fit} onClick={() => setFit(!fit)}>
              纵轴适配可见区间
            </Button>
          )}
          {p.kind === "line" &&
            p.x[0] === 0 &&
            p.x.length > 2 &&
            ["Hz", "cycles/sample"].includes(p.x_unit) && (
              <Button kind="small" disabled={busy} onClick={() => load(Number.MIN_VALUE, p.x[n - 1])}>
                隐藏零频
              </Button>
            )}
          <Button kind="small" icon={Download} onClick={save}>
            保存当前图 PNG
          </Button>
          {p.reduced && count < n && (
            <Button
              kind="small tint"
              icon={ScanLine}
              disabled={busy}
              onClick={() => load(p.x[first], p.x[g.last])}
            >
              加载区间明细
            </Button>
          )}
          {reset && (
            <Button kind="small" icon={ArrowLeft} disabled={busy} onClick={reset}>
              返回全图
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
