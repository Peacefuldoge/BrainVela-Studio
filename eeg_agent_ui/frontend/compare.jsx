// Paired inspection never changes the session's selected recording.
function sharedDomain(pair) {
  if (pair.some((row) => !row.signal)) return null;
  const [a, b] = pair.map((r) => r.parameters);
  if (a.tab !== b.tab) return null;
  if (a.tab === "fc") return { description: "Pearson r 固定 −1 至 1" };
  if (a.tab === "wave") {
    const domains = pair.map((r) => waveDomain(r.signal));
    const raw = domains.some((d) => !d.available) || [a, b].every((v) => v.wave_scale === "raw");
    return {
      wave_scale: raw ? "raw" : "common",
      amplitude: Math.max(...domains.map((d) => (raw ? d.raw : d.common))),
      description:
        (raw ? "原始零点" : "各通道按全窗中位数居中") +
        "，两图使用相同量程和 1× 增益。时间轴沿用各自窗口与缩放。",
    };
  }
  if (a.tab === "psd" && a.db === b.db) {
    const data = pair.map((r) => spectrumData(r.signal, r.parameters));
    return {
      bottom: Math.min(...data.map((p) => p.bottom)),
      top: Math.max(...data.map((p) => p.top)),
      maxF: Math.max(...data.map((p) => p.maxF)),
      description: "统一频率和功率范围，不补齐缺少的频点",
    };
  }
  if (a.tab === "map" && a.relative === b.relative && a.band === b.band) {
    const values = pair.flatMap(
      (r) => r.signal.bands.find((x) => x.name === a.band)?.[a.relative ? "relative_pct" : "power_uv2"] || [],
    );
    return {
      max: Math.max(1e-12, ...values.filter(Number.isFinite)),
      description: "相同频带与色标，电极位置按各自布局显示",
    };
  }
  if (a.tab === "trend" && a.metric === b.metric) {
    const values = pair.flatMap((r) => {
      const i = r.signal.channels.indexOf(r.parameters.channel);
      return r.signal.trend.map((t) => t[a.metric]?.[i] ?? t.bands[a.metric]?.[i]);
    });
    return {
      max: Math.max(1e-12, ...values.filter(Number.isFinite)),
      description: "相同指标和高度范围，窗号按各自记录显示",
    };
  }
  return null;
}
function SavedView({ row, c, shared }) {
  const [view, setView] = useState(row.parameters),
    signal = row.signal;
  const local = { view, setView, signal, readOnly: true, readSignal: () => c.openResult(row.id) };
  const display = { wave: TraceChart, psd: Spectrum, trend: Trend, map: Scalp }[view.tab];
  const Chart = display;
  return (
    <Panel
      title={row.title}
      sub={"#" + row.id + " · " + baseName(row.source)}
      tools={
        <Button kind="small" onClick={() => c.openResult(row.id)}>
          打开视图
        </Button>
      }
    >
      <small>
        {signal.sfreq} Hz · {fmt(signal.window_seconds, 3)} s ·{" "}
        {isEgi(signal.source) && signal.unit_assumed
          ? "校准待核对"
          : (signal.unit_assumed ? "单位假定为 " : "读入单位 ") + signal.source_unit}
      </small>
      {Chart ? (
        <Chart c={local} shared={shared} />
      ) : (
        <Heatmap
          data={signal.fc}
          caption="单窗 · Pearson r"
          view={view}
          first={view.channel}
          fixed={!!shared}
        />
      )}
      {signal.warnings.length > 0 && <Note>{signal.warnings.join(" ")}</Note>}
    </Panel>
  );
}
function TwinView({ pair, c, close }) {
  const domain = useMemo(() => sharedDomain(pair), [pair]),
    [unify, setUnify] = useState(true);
  return (
    <div className="e-stack">
      <div className="e-row spread">
        <Button icon={ArrowLeft} onClick={close}>
          返回结果列表
        </Button>
        {domain && <Toggle label="统一刻度" checked={unify} onChange={setUnify} />}
        <Button icon={FileDown} onClick={() => c.act("bundle", { ids: pair.map((r) => r.id) })}>
          导出原始结果
        </Button>
      </div>
      <small>
        {unify && domain ? domain.description : "按各自的量纲、抽窗和色标展示。请核对两项分析条件。"}
      </small>
      <div className="e-twins">
        {pair.map((row) =>
          row.signal ? (
            <SavedView key={row.id} c={c} row={row} shared={unify ? domain : null} />
          ) : (
            <ResultDetail key={row.id} c={c} row={row} compact />
          ),
        )}
      </div>
      <TransformDeltas data={pair[0].transform_comparison} />
    </div>
  );
}
