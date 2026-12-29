function TransformDeltas({ data }) {
  if (!data?.metrics) return null;
  const show = (n) => (typeof n === "number" ? String(+n.toPrecision(6)) : (n ?? "—"));
  const label = (id, r) => {
    const origin =
      r.kind === "counts"
        ? "第 " + (r.start_sample + 1) + " 点"
        : (r.kind === "windowed" ? "第 " + (r.window + 1) + " 窗 · " : "") +
          show(r.start_sample / r.sfreq) +
          " s";
    return [id, r.method.toUpperCase(), r.channel, origin].join(" · ");
  };
  return (
    <Panel
      title="变换对比"
      sub={data.comparable ? "相同分析条件下，差值取 B 减 A。" : "分析条件不同，保留各自读数。"}
    >
      {data.warnings.map((warning, i) => (
        <Note warn key={i}>
          {warning}
        </Note>
      ))}
      <Table
        id="transform-deltas"
        head={["指标", label("A", data.left), label("B", data.right), "B − A"]}
        rows={data.metrics.map((r) => [r.label, show(r.left), show(r.right), show(r.delta)])}
      />
    </Panel>
  );
}
