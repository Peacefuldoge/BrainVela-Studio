function WindowStepper({ c }) {
  const d = c.signal,
    w = d.window;
  const jump = (n) => {
    if (Number.isInteger(n) && n >= 0 && n < d.n_windows && n !== w)
      c.readSignal({ window: n, offset: 0, ...(d.kind === "continuous" ? { zoom: 1 } : {}) });
  };
  return (
    <div className="e-row e-stepper">
      <Button
        kind="small"
        icon={ChevronLeft}
        aria-label="上一窗"
        disabled={!w || !!c.busy}
        onClick={() => jump(w - 1)}
      />
      <b data-testid="window-count">
        {w + 1} / {d.n_windows}
      </b>
      <Button
        kind="small"
        icon={ChevronRight}
        aria-label="下一窗"
        disabled={w + 1 >= d.n_windows || !!c.busy}
        onClick={() => jump(w + 1)}
      />
      {d.n_windows > 2 && (
        <input
          type="number"
          key={w}
          aria-label="跳转窗口"
          min="1"
          max={d.n_windows}
          defaultValue={w + 1}
          onKeyDown={(e) => {
            if (e.key === "Enter") e.target.blur();
          }}
          onBlur={(e) => {
            jump(e.target.valueAsNumber - 1);
            e.target.value = w + 1;
          }}
        />
      )}
    </div>
  );
}
function ChannelPicker({ c }) {
  const d = c.signal,
    names = d.selected_channels;
  return (
    <div className="e-row e-channels">
      {names.map((ch) => (
        <Button
          key={ch}
          kind="small"
          aria-pressed={c.view.channel === ch}
          onClick={() => c.setView((v) => ({ ...v, channel: ch }))}
        >
          {ch}
        </Button>
      ))}
      {d.channels.length > names.length && (
        <select aria-label="定位通道" value="" onChange={(e) => focusChannel(c, e.target.value, c.view.tab)}>
          <option value="" disabled>
            全部 {d.channels.length} 通道
          </option>
          {d.channels.map((n) => (
            <option key={n}>{n}</option>
          ))}
        </select>
      )}
      {d.channels.length > 8 && (
        <select
          value=""
          aria-label="选择通道组"
          onChange={(e) =>
            c.readSignal({ channels: d.channels.slice(+e.target.value, +e.target.value + 8), edge: null })
          }
        >
          <option value="" disabled>
            通道组
          </option>
          {Array.from({ length: Math.ceil(d.channels.length / 8) }, (_, i) => (
            <option key={i} value={i * 8}>
              {i * 8 + 1}–{Math.min(i * 8 + 8, d.channels.length)}
            </option>
          ))}
        </select>
      )}
      {c.view.edge && (
        <Button kind="small" onClick={() => c.readSignal({ channels: null, edge: null })}>
          退出双通道
        </Button>
      )}
    </div>
  );
}
function focusChannel(c, name, tab = "wave") {
  if (!c.signal) return;
  const { channels, selected_channels: names } = c.signal;
  const start = Math.floor(channels.indexOf(name) / 8) * 8;
  if (!names.includes(name))
    c.readSignal({ channels: channels.slice(start, start + 8), channel: name, tab, edge: null });
  else c.setView((v) => ({ ...v, channel: name, tab }));
}
const waveScales = { channel: "逐通道", common: "统一量程", raw: "原始零点" };
function waveDomain(d) {
  // Full-window statistics keep scale and baseline fixed during horizontal zoom and pan.
  const raw = Math.max(1, Math.ceil((Math.max(...d.max_abs_uv) * 2.3) / 5) * 5);
  const available = !!(d.median_uv && d.p99_abs_dev_uv);
  const spans = d.ptp_uv.map((peak, i) => 2.4 * (d.p99_abs_dev_uv?.[i] || peak));
  const varying = spans.filter((span) => span > 0).sort((a, b) => a - b);
  const n = varying.length;
  const common = n ? (varying[(n - 1) >> 1] + varying[n >> 1]) / 2 : 1;
  return { raw, common, spans, available };
}
function waveTick(span) {
  const half = span / 2;
  const label = String(+half.toPrecision(3));
  return "±" + (label.length <= 6 ? label : half.toExponential(1).replace("+", ""));
}
function nearestTime(times, t) {
  // The shared time base can contain additional points at short peaks.
  let lo = 0,
    hi = times.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] < t) lo = mid + 1;
    else hi = mid;
  }
  return lo > 0 && t - times[lo - 1] < times[lo] - t ? lo - 1 : lo;
}
function TimePan({ c }) {
  const [pending, setPending] = useState(null);
  const v = c.view,
    d = c.signal;
  const commit = (e) => {
    const offset = e.currentTarget.valueAsNumber;
    setPending(null);
    if (!c.busy && offset !== v.offset) c.readSignal({ offset });
  };
  return (
    <label className="e-row">
      水平移动
      <input
        aria-label="波形平移"
        type="range"
        min="0"
        max="1"
        step=".001"
        disabled={!!c.busy}
        value={pending ?? v.offset}
        onChange={(e) => setPending(e.currentTarget.valueAsNumber)}
        onPointerUp={commit}
        onKeyUp={commit}
        onPointerCancel={() => setPending(null)}
        onBlur={() => setPending(null)}
      />
      {pending != null && (
        <small>
          起点 {fmt((d.window_start_sec ?? 0) + pending * d.window_seconds * (1 - 1 / v.zoom), 3)} s
        </small>
      )}
    </label>
  );
}
function TraceChart({ c, shared = null }) {
  const [ref, W] = useMeasure(),
    [cursor, setCursor] = useState(null);
  const d = c.signal,
    v = c.view,
    n = d.traces.length,
    L = 48,
    R = W - 14,
    T = 10;
  const row = shared ? 53 : Math.max(42, Math.min(105, Math.round((c.fit ? 610 : 316) / n))),
    B = T + n * row;
  const sel = d.selected_channels.indexOf(v.channel),
    active = Math.max(0, sel);
  const length = d.window_seconds / v.zoom,
    start = Math.max(0, Math.min(v.offset, 1)) * (d.window_seconds - length);
  const x = (t) => L + ((R - L) * (t - start)) / length;
  const domain = useMemo(() => waveDomain(d), [d]);
  const mode = domain.available ? shared?.wave_scale || v.wave_scale || "raw" : "raw";
  const middle = (i) => T + row * (i + 0.5);
  const rows = useMemo(
    () =>
      d.traces.map((trace, i) => {
        const center = mode === "raw" ? 0 : d.median_uv[i];
        const span = mode === "channel" ? domain.spans[i] || domain.common : domain[mode];
        const scale = shared?.amplitude || span / v.gain;
        const limit = (u) => Math.max(-0.5, Math.min(0.5, (u - center) / scale));
        const y = (u) => middle(i) - row * limit(u);
        const points = [],
          marks = [];
        let previous = 0;
        for (let j = 0; j < trace.length; j++) {
          const xx = x(d.time_sec[j]);
          // Preserve both bracketing points at fractional zoom boundaries. Keep off-scale
          // samples at the row edge, never in an adjacent channel. The cursor reads trace[j].
          points.push(xx.toFixed(2) + "," + y(trace[j]).toFixed(2));
          if (xx < L - 0.001 || xx > R + 0.001) continue;
          const delta = trace[j] - center;
          const side = Math.abs(delta) > scale / 2 ? Math.sign(delta) : 0;
          if (side && previous !== side) {
            const tip = middle(i) - side * (row / 2 - 1);
            marks.push("M" + xx.toFixed(2) + "," + tip + "l4," + 6 * side + "h-8Z");
          }
          previous = side;
        }
        return { center, scale, y, points: points.join(" "), marks: marks.join("") };
      }),
    [d, domain, mode, shared, v.gain, start, length, row, W],
  );
  const clipped = d.selected_channels.filter((name, i) => rows[i].marks);
  const flat = d.selected_channels.filter((name, i) => d.ptp_uv[i] === 0);
  const current = rows[active];
  const ticks = W < 420 ? 4 : W < 740 ? 6 : 10;
  const t0 = d.window_start_sec ?? 0;
  const index = cursor == null ? null : nearestTime(d.time_sec, start + cursor * length);
  const showCursor = index != null && x(d.time_sec[index]) >= L - 0.001 && x(d.time_sec[index]) <= R + 0.001;
  function move(e) {
    let rect = e.currentTarget.getBoundingClientRect();
    setCursor(Math.max(0, Math.min(1, (e.clientX - rect.left - L) / (R - L))));
  }
  const id = React.useId().replace(/:/g, "");
  return (
    <div className="e-chart" ref={ref} data-testid="wave-chart">
      <div className="e-chart-meta e-row spread">
        <span>
          {d.window_start_sec == null ? "窗内相对时间" : "原记录时间"} · {fmt(t0 + start, 3)} –{" "}
          {fmt(t0 + start + length, 3)} s
        </span>
        <span>
          {waveScales[mode]} · µV　{d.trace_decimated ? "抽取" : "原始分辨率"} · {d.traces[0].length} 点 / 通道
        </span>
      </div>
      <svg
        role="img"
        aria-label="多通道脑电波形，横轴为秒"
        width={W}
        height={B + 32}
        onPointerMove={move}
        onPointerDown={move}
        onPointerLeave={() => setCursor(null)}
        onClick={(e) => {
          const i = Math.floor((e.clientY - e.currentTarget.getBoundingClientRect().top - T) / row);
          if (i >= 0 && i < n) focusChannel(c, d.selected_channels[i]);
        }}
      >
        <defs>
          {d.traces.map((a, i) => (
            <clipPath key={i} id={id + i}>
              <rect x={L} y={T + i * row} width={R - L} height={row} />
            </clipPath>
          ))}
        </defs>
        <rect fill="var(--wash)" x={0} y={T + row * active} width={W} height={row} rx="5" />
        {Array.from({ length: ticks + 1 }, (_, i) => {
          const xx = L + ((R - L) * i) / ticks;
          return (
            <g key={i}>
              <line x1={xx} x2={xx} y1={T} y2={B} stroke="var(--grid)" />
              <text x={xx} y={B + 20} textAnchor={i === ticks ? "end" : "middle"}>
                {fmt(t0 + start + (length * i) / ticks, 3)}
              </text>
            </g>
          );
        })}
        {rows.map(({ center, scale, points, marks }, i) => {
          return (
            <g key={i}>
              <title>
                {d.selected_channels[i]} · 中线 {fmt(center, 4)} µV · 量程 ±{fmt(scale / 2, 4)} µV
              </title>
              <line x1={L} x2={R} y1={middle(i)} y2={middle(i)} stroke="var(--grid)" />
              <text className={i === active ? "active" : ""} x={4} y={middle(i) - 2}>
                {d.selected_channels[i].slice(0, 6)}
              </text>
              <text className="e-wave-tick" x={4} y={middle(i) + 12}>
                {d.ptp_uv[i] === 0 ? "平坦" : waveTick(scale)}
              </text>
              <polyline
                clipPath={"url(#" + id + i + ")"}
                points={points}
                fill="none"
                strokeLinejoin="round"
                stroke={i === active ? "var(--sea)" : "var(--blue)"}
                strokeWidth={i === active ? 1.65 : 1.2}
              />
              {marks && <path d={marks} fill="var(--amber)" />}
            </g>
          );
        })}
        {showCursor && (
          <g>
            <line
              x1={x(d.time_sec[index])}
              x2={x(d.time_sec[index])}
              y1={T}
              y2={B}
              stroke="var(--sub)"
              strokeDasharray="3 3"
            />
            <circle
              cx={x(d.time_sec[index])}
              cy={current.y(d.traces[active][index])}
              r="3.5"
              fill="var(--sea)"
            />
          </g>
        )}
      </svg>
      <div className="e-row spread e-chart-controls">
        <div className="e-row">
          <b>{v.channel}</b>
          <span>
            {!showCursor
              ? "全窗峰峰值 " + fmt(d.ptp_uv[active], 4) + " µV"
              : fmt(d.time_sec[index] + t0, 3) + " s · " + fmt(d.traces[active][index], 4) + " µV"}
          </span>
          <span>中线 {fmt(current.center, 4)} µV</span>
          <span data-testid="wave-range">量程 ±{fmt(current.scale / 2, 4)} µV</span>
        </div>
        {!c.readOnly && (
          <div className="e-row">
            <SelectField
              label="波形比例"
              options={Object.entries(waveScales)}
              value={mode}
              disabled={!domain.available}
              onChange={(wave_scale) => c.setView({ ...v, wave_scale })}
            />
            <SelectField
              label="增益"
              options={[0.25, 0.5, 1, 1.5, 2, 4].map((g) => [g, g + "×"])}
              value={v.gain}
              onChange={(g) => c.setView({ ...v, gain: +g })}
            />
            <div className="e-row e-wave-zoom">
              <Button
                icon={ZoomOut}
                kind="small"
                aria-label="时间缩小"
                disabled={v.zoom <= 1 || !!c.busy}
                onClick={() => c.readSignal({ zoom: v.zoom / 2 })}
              />
              <span aria-label="时间缩放倍数" data-testid="time-zoom">
                {v.zoom}×
              </span>
              <Button
                icon={ZoomIn}
                kind="small"
                aria-label="时间放大"
                disabled={v.zoom >= 8 || !!c.busy || d.samples_per_window < 4 * v.zoom}
                onClick={() => c.readSignal({ zoom: v.zoom * 2 })}
              />
            </div>
          </div>
        )}
      </div>
      {!c.readOnly && v.zoom > 1 && <TimePan c={c} />}
      <div className="e-wave-notes">
        <small>
          {mode === "raw"
            ? "原始零点保留通道偏移。"
            : mode === "channel"
              ? "按各通道中位数居中。行间量程不同，比较振幅请选统一量程。"
              : "按各通道中位数居中，各行量程相同。"}
          游标显示原始幅值。
        </small>
        {flat.length > 0 && <small>平坦通道 · {flat.join("、")}</small>}
        {clipped.length > 0 && (
          <small className="e-wave-limit">
            ▲ 显示超限 · {clipped.join("、")}。超出量程的部分在行边缘截断，
            {c.readOnly ? "可打开视图调整比例。" : "可降低增益。"}
          </small>
        )}
      </div>
    </div>
  );
}
function spectrumData(d, v) {
  const values = d.psd.values[Math.max(0, d.selected_channels.indexOf(v.channel))],
    f = d.psd.freq_hz;
  const count = v.full ? f.length : f.filter((x) => x <= 45).length;
  const a = values.slice(0, Math.max(2, count)),
    maxF = f[a.length - 1] || 1;
  const peak = a.indexOf(Math.max(...a));
  const data = v.db ? a.map((u) => 10 * Math.log10(Math.max(1e-16, u))) : a;
  const top = Math.max(0.000001, ...data) * 1.05,
    bottom = v.db ? Math.min(...data, 0) : 0;
  return { f, a, peak, data, top, bottom, maxF };
}
function Spectrum({ c, shared = null }) {
  const [ref, W] = useMeasure(),
    [cursor, setCursor] = useState(null);
  const d = c.signal,
    v = c.view,
    idx = d.channels.indexOf(v.channel),
    db = v.db,
    full = v.full;
  const sample = spectrumData(d, v),
    { a, data, f, peak } = sample;
  const { top, bottom, maxF } = shared || sample;
  const k = cursor != null && cursor < a.length ? cursor : peak;
  const L = 60,
    R = W - 13,
    T = 15,
    B = c.fit ? 470 : 252,
    y = (u) => B - ((B - T) * (u - bottom)) / (top - bottom),
    x = (t) => L + ((R - L) * t) / maxF;
  const band = d.bands.find((b) => b.name === v.band);
  const legend = db ? "dB re 1 µV²/Hz" : d.psd.unit;
  const ticks = W > 500 ? 9 : 4;
  function move(e) {
    const hz = ((e.clientX - e.currentTarget.getBoundingClientRect().left - L) / (R - L)) * maxF;
    setCursor(data.reduce((best, _, j) => (Math.abs(f[j] - hz) < Math.abs(f[best] - hz) ? j : best), 0));
  }
  return (
    <div className="e-chart" ref={ref} data-testid="psd-chart">
      <div className="e-row spread e-chart-meta">
        <span>
          Welch · {v.channel} · {legend}
        </span>
        {!c.readOnly && (
          <div className="e-row">
            <Toggle label="全部频率" checked={full} onChange={(full) => c.setView({ ...v, full })} />
            <Toggle label="分贝" checked={db} onChange={(db) => c.setView({ ...v, db })} />
          </div>
        )}
      </div>
      <svg
        role="img"
        aria-label="当前窗口的 Welch 功率谱"
        width={W}
        height={B + 32}
        onPointerMove={move}
        onPointerDown={move}
        onPointerLeave={() => setCursor(null)}
      >
        {band && (
          <rect
            x={x(band.range_hz[0])}
            y={T}
            width={x(band.range_hz[1]) - x(band.range_hz[0])}
            height={B - T}
            fill="var(--wash)"
          />
        )}
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}>
            <line x1={L} x2={R} y1={B - ((B - T) * i) / 4} y2={B - ((B - T) * i) / 4} stroke="var(--grid)" />
            <text x={L - 8} y={B - ((B - T) * i) / 4 + 4} textAnchor="end">
              {fmt(bottom + ((top - bottom) * i) / 4)}
            </text>
          </g>
        ))}
        {Array.from({ length: ticks + 1 }, (_, i) => (
          <text key={i} x={x((i / ticks) * maxF)} y={B + 20} textAnchor={i === ticks ? "end" : "middle"}>
            {fmt((i / ticks) * maxF, 1)}
            {i === ticks ? " Hz" : ""}
          </text>
        ))}
        <polyline
          points={data.map((u, j) => x(f[j]) + "," + y(u)).join(" ")}
          stroke="var(--sea)"
          strokeWidth="1.9"
          fill="none"
        />
        <line x1={x(f[k])} x2={x(f[k])} y1={T} y2={B} stroke="var(--sea)" strokeDasharray="4 3" />
        <circle cx={x(f[k])} cy={y(data[k])} r="4" fill="var(--sea)" />
      </svg>
      <div className="e-row spread">
        <b>
          {k === peak ? "峰值" : "游标"} · {fmt(f[k])} Hz　{fmt(data[k], 3)} {legend}
        </b>
        <small>
          当前窗 · 显示 {a.length} / {d.psd.full_bin_count} 个频点
          {d.psd.full_bin_count > f.length ? " · 保留峰值" : ""}
        </small>
      </div>
      {db && <small>零值显示下限为 −160 dB。读数来自预览频点。</small>}
      <div className="e-bands">
        {d.bands.map((b) => (
          <button
            type="button"
            key={b.name}
            aria-pressed={v.band === b.name}
            onClick={() => c.setView({ ...v, band: b.name })}
          >
            <strong>{labelBand(b.name)}</strong>
            <small>{b.range_hz.join("–")} Hz</small>
            <b>{fmt(b.power_uv2[idx], 3)} µV²</b>
            <small>{fmt(b.relative_pct[idx])}%</small>
          </button>
        ))}
      </div>
      {d.power_range_hz && <small>相对功率分母 · {d.power_range_hz.join("–")} Hz</small>}
    </div>
  );
}
