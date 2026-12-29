function Heatmap({ data, choose, first, caption, view, onView, fixed = false }) {
  const names = data.channels,
    values = data.matrix,
    n = names.length;
  const [ref, width] = useMeasure(),
    canvas = useRef(null);
  const idx = Math.max(0, names.indexOf(first));
  const strongest = (i) =>
    values[i].reduce(
      (best, r, j) =>
        j !== i && Number.isFinite(r) && (best === i || Math.abs(r) > Math.abs(values[i][best])) ? j : best,
      i,
    );
  const [a, setA] = useState(view?.fc_pair ? names.indexOf(view.fc_pair[0]) : idx),
    [b, setB] = useState(() => (view?.fc_pair ? names.indexOf(view.fc_pair[1]) : strongest(idx)));
  const [localRange, setRange] = useState(view?.scale || "auto");
  const [threshold, setThreshold] = useState(view?.threshold ?? 0);
  function filter(value) {
    setThreshold(value);
    if (onView) onView((v) => ({ ...v, threshold: value }));
  }
  const range = fixed ? "fixed" : localRange;
  const changeRange = (scale) => {
    setRange(scale);
    if (onView) onView((v) => ({ ...v, scale }));
  };
  const i = Math.max(0, Math.min(a, n - 1)),
    j = Math.max(0, Math.min(b, n - 1));
  const signed = values.some((row) => row.some((v) => v < 0)) || data.method === "pearson";
  const peak = useMemo(() => Math.max(0.01, ...values.map((row, k) => Math.abs(row[strongest(k)]))), [values]);
  const max = range === "fixed" ? 1 : Math.ceil(peak * 100) / 100;
  const w = Math.min(525, width),
    pad = w < 350 ? 33 : 43,
    box = (w - pad - 3) / n;
  const select = (i, j) => {
    setA(i);
    setB(j);
    if (onView) onView((v) => ({ ...v, fc_pair: [names[i], names[j]] }));
  };
  const flat = new Set(data.flat_channels || []);
  useEffect(() => {
    const node = canvas.current;
    if (!node || !n) return;
    const ratio = window.devicePixelRatio || 1;
    node.width = Math.round(w * ratio);
    node.height = Math.round(w * ratio);
    const ctx = node.getContext("2d");
    ctx.scale(ratio, ratio);
    const css = getComputedStyle(node);
    ctx.font = "11px system-ui";
    ctx.textBaseline = "middle";
    const step = Math.max(1, Math.ceil(28 / box));
    for (let r = 0; r < n; r++) {
      if (r % step === 0) {
        ctx.fillStyle = css.getPropertyValue("--sub");
        ctx.textAlign = "right";
        ctx.fillText(names[r], pad - 5, pad + (r + 0.5) * box, pad - 6);
        ctx.textAlign = "center";
        ctx.fillText(names[r], pad + (r + 0.5) * box, pad - 12, Math.max(20, box - 2));
      }
      for (let k = 0; k < n; k++) {
        const v = values[r][k],
          x = pad + k * box,
          y = pad + r * box;
        const missing =
          r === k || !Number.isFinite(v) || Math.abs(v) < threshold || flat.has(names[r]) || flat.has(names[k]);
        const opacity = missing ? 1 : Math.min(1, Math.abs(v) / max) * 0.91 + 0.055;
        ctx.globalAlpha = opacity;
        ctx.fillStyle = missing ? css.getPropertyValue("--soft") : v < 0 ? "#cb671e" : "#196ba8";
        const gap = box > 15 ? 2 : 0;
        ctx.fillRect(x, y, box - gap, box - gap);
        ctx.globalAlpha = 1;
        if (box >= 46) {
          ctx.textAlign = "center";
          ctx.fillStyle = opacity > 0.66 && !missing ? "white" : css.getPropertyValue("--ink");
          ctx.fillText(missing ? "–" : v.toFixed(2), x + box / 2 - 1, y + box / 2 - 1);
        }
      }
    }
    ctx.lineWidth = 2;
    ctx.strokeStyle = css.getPropertyValue("--ink");
    ctx.strokeRect(pad + j * box, pad + i * box, Math.max(3, box - 1), Math.max(3, box - 1));
  }, [w, values, i, j, max, threshold]);
  if (n < 2) return <Note>至少需要两个通道才可显示连接。</Note>;
  const valid = i !== j && Number.isFinite(values[i][j]) && !flat.has(names[i]) && !flat.has(names[j]);
  return (
    <div ref={ref} className="e-heat" data-testid="fc-chart">
      <div className="e-row spread">
        <small>{caption} · 对角线省略</small>
        <SelectField
          label="色标"
          value={range}
          disabled={fixed}
          onChange={changeRange}
          options={[
            ["auto", "按当前极值"],
            ["fixed", "固定范围"],
          ]}
        />
      </div>
      <div className="e-heat-body">
        <canvas
          ref={canvas}
          style={{ width: w, height: w, maxWidth: "100%" }}
          aria-label="连接矩阵，点击单元格选择通道对，也可以使用起点和终点菜单"
          onPointerDown={(e) => {
            const rect = e.currentTarget.getBoundingClientRect(),
              col = Math.floor((e.clientX - rect.left - pad) / box),
              row = Math.floor((e.clientY - rect.top - pad) / box);
            if (row >= 0 && row < n && col >= 0 && col < n) select(row, col);
          }}
        />
        <div className="e-stack e-heat-side">
          <strong>
            {names[i]} ↔ {names[j]}
          </strong>
          <h2>{valid ? fmt(values[i][j], 5) : "无有效连接"}</h2>
          {valid && Math.abs(values[i][j]) < threshold && <small>所选连接低于显示阈值，保留原始读数。</small>}
          <div className="e-row">
            <SelectField
              label="起点"
              value={names[i]}
              options={names}
              onChange={(name) => {
                const k = names.indexOf(name);
                select(k, strongest(k));
              }}
            />
            <SelectField
              label="终点"
              value={names[j]}
              options={names}
              onChange={(name) => select(i, names.indexOf(name))}
            />
          </div>
          <div>
            <div className={"e-scale " + (signed ? "signed" : "")} />
            <div className="e-row spread">
              <small>{signed ? "−" + max : "0"}</small>
              {signed && <small>0</small>}
              <small>{max}</small>
            </div>
          </div>
          <label className="e-stack e-threshold">
            <span className="e-row spread">
              最小绝对连接值 <b>{threshold.toFixed(2)}</b>
            </span>
            <input
              aria-label="最小绝对连接值"
              type="range"
              min="0"
              max="1"
              step="0.05"
              value={threshold}
              onChange={(e) => filter(Number(e.target.value))}
            />
            <small>阈值只过滤显示，不改变矩阵和统计量。</small>
          </label>
          <Button kind="tint" icon={Network} onClick={() => select(i, strongest(i))}>
            定位最强连接
          </Button>
          {choose && (
            <Button
              kind="primary"
              icon={Activity}
              disabled={!valid}
              onClick={() => choose([names[i], names[j]])}
            >
              联动双通道波形
            </Button>
          )}
          <small>连接值描述统计关联，不用于推断因果关系。</small>
        </div>
      </div>
    </div>
  );
}
function Scalp({ c, shared = null }) {
  const [ref, W] = useMeasure();
  const d = c.signal,
    v = c.view,
    points = d.positions_xy;
  const band = d.bands.find((b) => b.name === v.band);
  if (!points) return <Note warn>{d.position_reason || "缺少可靠的电极坐标，无法绘制地形图。"}</Note>;
  if (!band) return <Note>当前窗口可用频点不足，无法绘制频带功率。</Note>;
  const values = v.relative ? band.relative_pct : band.power_uv2;
  const unit = v.relative ? "%" : "µV²",
    max = shared?.max ?? Math.max(1e-12, ...values.filter(Number.isFinite));
  const w = Math.min(W, 470),
    R = w * 0.405,
    center = w / 2;
  const radius = Math.max(1e-8, ...points.map(([x, y]) => Math.hypot(x, y)));
  const pick = (name) => (c.readOnly ? c.setView({ ...v, channel: name }) : focusChannel(c, name, "map"));
  return (
    <div className="e-stack" ref={ref} data-testid="scalp-chart">
      {c.readOnly ? (
        <b>
          {labelBand(v.band)} · {unit}
        </b>
      ) : (
        <div className="e-row spread">
          <SelectField
            label="频带"
            value={band.name}
            options={d.bands.map((b) => [b.name, labelBand(b.name) + " · " + b.range_hz.join("–") + " Hz"])}
            onChange={(name) => c.setView({ ...v, band: name })}
          />
          <Toggle
            label="相对功率"
            checked={v.relative}
            onChange={(relative) => c.setView({ ...v, relative })}
          />
        </div>
      )}
      <div className="e-heat-body">
        <svg width={w} height={w} role="img" aria-label="按真实通道坐标投影的频带功率，圆点为电极">
          <circle cx={center} cy={center} r={R} fill="var(--soft)" stroke="var(--sub)" strokeWidth="1.4" />
          <path
            d={
              "M" +
              (center - R * 0.1) +
              " " +
              (center - R) +
              " l" +
              R * 0.1 +
              " " +
              -0.13 * R +
              " l" +
              R * 0.1 +
              " " +
              0.13 * R
            }
            fill="none"
            stroke="var(--sub)"
          />
          {[-1, 1].map((k) => (
            <path
              key={k}
              d={
                "M" +
                (center + k * R) +
                " " +
                (center - 0.15 * R) +
                " q" +
                k * 0.11 * R +
                " " +
                0.15 * R +
                " 0 " +
                0.3 * R
              }
              stroke="var(--sub)"
              fill="none"
            />
          ))}
          {points.map(([x, y], i) => {
            const name = d.channels[i],
              active = name === v.channel;
            const r = Math.max(3, Math.min(13, w / (Math.sqrt(points.length) * 6)));
            return (
              <g
                key={i}
                transform={
                  "translate(" +
                  (center + (0.88 * R * x) / radius) +
                  "," +
                  (center - (0.88 * R * y) / radius) +
                  ")"
                }
                onClick={() => pick(name)}
                style={{ cursor: "pointer" }}
              >
                <title>{name + " · " + fmt(values[i], 4) + " " + unit}</title>
                <circle
                  r={r}
                  fill={values[i] == null ? "var(--grid)" : "var(--sea)"}
                  fillOpacity={0.12 + (0.88 * (values[i] || 0)) / max}
                  stroke={active ? "var(--ink)" : "var(--paper)"}
                  strokeWidth={active ? 2.5 : 1}
                />
                {(points.length <= 16 || active) && (
                  <text x="0" y={-r - 5} textAnchor="middle">
                    {name}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
        <div className="e-stack e-heat-side">
          <strong>{v.channel}</strong>
          <h2>
            {fmt(values[d.channels.indexOf(v.channel)], 4)} {unit}
          </h2>
          <div>
            <div className="e-scale scalp" />
            <div className="e-row spread">
              <small>0</small>
              <small>
                {fmt(max)} {unit}
              </small>
            </div>
          </div>
          {!c.readOnly && (
            <Button icon={Activity} onClick={() => c.tab("wave")}>
              定位波形
            </Button>
          )}
          <small>坐标来源 · {d.position_source}</small>
          <small>
            只显示电极位置上的功率，不对空白区域插值。{shared ? "两图共用色标。" : "色标随当前窗口变化。"}
          </small>
        </div>
      </div>
    </div>
  );
}
function Trend({ c, shared = null }) {
  const d = c.signal,
    v = c.view,
    metric = v.metric,
    setMetric = (metric) => c.setView({ ...v, metric });
  const idx = d.channels.indexOf(v.channel);
  const nums = d.trend.map((t) => t[metric]?.[idx] ?? t.bands[metric]?.[idx]);
  const max = shared?.max ?? Math.max(1e-12, ...nums.filter(Number.isFinite));
  return (
    <div className="e-stack">
      <div className="e-row spread">
        <SelectField
          label="指标"
          disabled={c.readOnly}
          value={metric}
          onChange={setMetric}
          options={[
            ["rms_uv", "RMS · µV"],
            ["power_uv2", "总功率 · µV²"],
            ...d.bands.map((b) => [b.name, labelBand(b.name) + " · µV²"]),
          ]}
        />
        {!c.readOnly && (
          <SelectField
            label="抽样窗上限"
            value={v.max_windows}
            onChange={(n) => c.readSignal({ max_windows: +n })}
            options={[8, 16, 32, 64, 128]}
          />
        )}
      </div>
      <small>
        通道 {v.channel} · 实际取 {d.trend.length} / {d.n_windows} 窗{!c.readOnly && "，点击定位到相应窗口。"}
      </small>
      <div className="e-trend">
        {d.trend.map((t, i) => (
          <button
            type="button"
            key={t.window}
            aria-pressed={t.window === v.window}
            onClick={() => c.readSignal({ window: t.window, tab: "wave" })}
          >
            <small>{fmt(nums[i], 3)}</small>
            <span style={{ height: Math.max(1, (170 * (nums[i] || 0)) / max) }} />
            <b>{t.window + 1}</b>
          </button>
        ))}
      </div>
    </div>
  );
}
