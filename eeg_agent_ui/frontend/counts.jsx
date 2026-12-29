function CountPreview({ c }) {
  const [segment, setSegment] = useState(c.record.initial_counts);
  const [measure, width] = useMeasure();
  const [rate, setRate] = useState("");
  const [zero, setZero] = useState("");
  const [factor, setFactor] = useState("");
  const { page, pages, start, traces } = segment;
  const end = start + traces[0].length;
  const move = (next) => c.act("count_segment", { page: next }, (r) => setSegment(r.segment));
  const params = { sfreq: Number(rate), zero: Number(zero), uv_per_count: Number(factor) };
  const ready =
    params.sfreq > 0 &&
    params.sfreq <= 1e6 &&
    zero !== "" &&
    params.zero >= 0 &&
    params.zero < 2 ** 24 &&
    params.uv_per_count > 0 &&
    params.uv_per_count <= 1e6;
  return (
    <div className="e-stack">
      <Panel
        title="三通道原始计数"
        sub={"采样点 " + (start + 1) + " – " + end + " / " + c.record.n_samples + " · 每列按当前范围独立缩放"}
        tools={
          <div className="e-row">
            <Button disabled={!page} onClick={() => move(page - 1)}>
              上一段
            </Button>
            <span>
              {page + 1} / {pages}
            </span>
            <Button disabled={page + 1 >= pages} onClick={() => move(page + 1)}>
              下一段
            </Button>
          </div>
        }
      >
        {pages > 1 && (
          <select aria-label="跳至计数片段" value={page} onChange={(e) => move(Number(e.target.value))}>
            {Array.from({ length: pages }, (_, n) => (
              <option key={n} value={n}>
                第 {n + 1} 段 · 采样点 {1000 * n + 1} 起
              </option>
            ))}
          </select>
        )}
        <div ref={measure} data-testid="count-chart">
          {traces.map((row, i) => {
            const lo = Math.min(...row),
              hi = Math.max(...row);
            const points = row
              .map(
                (v, j) =>
                  ((j * (width - 2)) / (row.length - 1) + 1).toFixed(2) +
                  "," +
                  (hi === lo ? 37 : 68 - (62 * (v - lo)) / (hi - lo)).toFixed(2),
              )
              .join(" ");
            return (
              <div key={i}>
                <div className="e-row spread">
                  <b>第 {i + 1} 列</b>
                  <small>{lo === hi ? "平坦 · " + lo : lo + " – " + hi + " · 峰峰值 " + (hi - lo)}</small>
                </div>
                <svg width="100%" height="74" role="img" aria-label={"第 " + (i + 1) + " 列计数波形"}>
                  <path d={"M0 37H" + width} stroke="currentColor" opacity=".16" strokeDasharray="3 3" />
                  <polyline points={points} stroke="#11877f" strokeWidth="1.25" fill="none" />
                </svg>
              </div>
            );
          })}
        </div>
      </Panel>
      <Panel title="标定并另存" sub="电压（µV）=（原始计数 − 零点）× 换算系数">
        <Note warn>
          仅适用于三列共用同一标定的无符号十进制计数。请依据设备说明填写，参数未知时请保留计数预览。未标定前无法进行电压质控和预处理。
        </Note>
        <div className="e-form-grid">
          <Field type="number" label="采样率（Hz）" value={rate} onChange={setRate} />
          <Field type="number" label="零点（计数）" value={zero} onChange={setZero} />
          <Field type="number" label="换算系数（µV/计数）" value={factor} onChange={setFactor} />
        </div>
        <div className="e-row">
          <Button kind="primary" disabled={!ready} onClick={() => c.act("calibrate", { params })}>
            确认标定并另存 NPZ
          </Button>
          <small>保留原文件，按列顺序自动编号。</small>
        </div>
      </Panel>
    </div>
  );
}
