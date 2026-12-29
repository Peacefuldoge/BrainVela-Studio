function Results({ c }) {
  const items = c.state.results,
    [q, setQ] = useState("");
  const [compare, setCompare] = useState(null);
  const visible = new Set(items.map((r) => r.id));
  const chosen = c.selected.filter((id) => visible.has(id));
  const pick = (id, value) =>
    c.setSelected((old) => (value ? [...new Set([...old, id])] : old.filter((k) => k !== id)));
  const filtered = items.filter((r) => (r.title + " " + r.source).toLowerCase().includes(q.toLowerCase()));
  async function sideBySide() {
    await c.act("pair", { ids: chosen }, (x) => setCompare(x.pair));
  }
  if (compare) return <TwinView pair={compare} c={c} close={() => setCompare(null)} />;
  return (
    <Panel
      title="项目结果"
      sub={"共 " + items.length + " 项 · 固定视图可恢复通道、窗口和增益。"}
      tools={
        <div className="e-row">
          <Button icon={Columns2} disabled={chosen.length !== 2} onClick={sideBySide}>
            并排查看
          </Button>
          <Button
            kind="primary"
            icon={FileDown}
            disabled={!chosen.length || chosen.length > 50}
            onClick={() => c.act("bundle", { ids: chosen })}
          >
            导出报告 ({chosen.length})
          </Button>
        </div>
      }
    >
      {items.some((r) => chosen.includes(r.id) && r.tool === "transform_eeg") && (
        <Note>变换报告包含分析片段和完整系数，分享前请核对数据权限。</Note>
      )}
      <div className="e-row spread">
        <input
          className="e-search"
          value={q}
          aria-label="搜索结果"
          placeholder="搜索记录或操作"
          onChange={(e) => setQ(e.target.value)}
        />
        <Button kind="ghost" onClick={() => c.setSelected([])}>
          取消选择
        </Button>
      </div>
      {!items.length && (
        <Empty title="本项目还没有结果">
          <Button onClick={() => c.go("signal")}>返回信号分析</Button>
        </Empty>
      )}
      {filtered.map((r) => (
        <div className="e-result" key={r.id}>
          <input
            type="checkbox"
            aria-label={"选择结果 " + r.id}
            checked={chosen.includes(r.id)}
            onChange={(e) => pick(r.id, e.target.checked)}
          />
          <button
            type="button"
            className="e-open-result"
            data-testid={r.tool === "view" ? "saved-view" : "result-" + r.id}
            onClick={() => c.openResult(r.id)}
          >
            <strong>{r.title}</strong>
            <small title={r.source}>
              #{r.id} · {baseName(r.source) || "项目"} · {r.origin === "agent" ? "Agent" : "工作台"} ·{" "}
              {stampText(r.created)}
            </small>
          </button>
          {r.tool !== "view" && <Status value={r.status} />}
          <Button
            kind={r.pinned ? "tint" : "ghost"}
            icon={Pin}
            aria-label={r.pinned ? "取消固定" : "固定结果"}
            aria-pressed={!!r.pinned}
            onClick={() => c.act("pin", { id: r.id, pinned: !r.pinned })}
          />
        </div>
      ))}
      <small>报告包包含结果、参数、图表与派生表格，可能含本地路径和记录标识。信号与矩阵 NPZ 需单独下载。</small>
    </Panel>
  );
}
function SavedImage({ c, row, file }) {
  const [src, setSrc] = useState(""),
    [error, setError] = useState("");
  const [ref, setRef] = useState(null);
  useEffect(() => {
    if (!ref) return;
    let active = true;
    const watcher = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        watcher.disconnect();
        api({ op: "download", ctx: c.state.ctx, id: row.id, index: file.index })
          .then((r) => {
            if (r.error) throw Error(r.error);
            if (active) setSrc(apiClient.getElementUrl(r.file.id, props.transport));
          })
          .catch((e) => {
            if (active) setError(e.message);
          });
      },
      { rootMargin: "180px" },
    );
    watcher.observe(ref);
    return () => {
      active = false;
      watcher.disconnect();
    };
  }, [ref, row.id, file.index, c.state.ctx]);
  const names = Object.assign({}, ...Object.values(c.state.plots));
  return (
    <button
      type="button"
      ref={setRef}
      className="e-saved-image"
      onClick={() => src && c.setModal({ type: "image", src })}
    >
      {src ? <img alt={file.name} src={src} /> : <small>{error || "正在载入图表…"}</small>}
      <span>
        {names[file.name.split(".")[0]] || file.name}
        <Maximize2 size={14} />
      </span>
    </button>
  );
}
function FeatureResult({ c, row }) {
  const result = row.result;
  const [hist, set] = useState(null);
  const names = result.feature_names;
  return (
    <div className="e-stack">
      <b>
        {result.n_windows_sampled} 窗 × {result.n_channels} 通道 × {result.n_features} 项特征
      </b>
      <div className="e-row">
        <select
          aria-label="选择特征分布"
          value={hist?.feature || ""}
          onChange={(e) => c.act("distribution", { id: row.id, feature: e.target.value }, set)}
        >
          <option value="" disabled>
            选择特征查看分布
          </option>
          {names.map((n) => (
            <option key={n}>{n}</option>
          ))}
        </select>
        {hist && (
          <small>
            {hist.unit} · 缺失 {hist.missing}
          </small>
        )}
      </div>
      {hist && (
        <div className="e-trend">
          {hist.counts.map((n, i) => (
            <div className="e-bin" key={i}>
              <small>{n}</small>
              <span style={{ height: Math.max(1, (114 * n) / Math.max(1, ...hist.counts)) }} />
              <small>
                {fmt(hist.edges[i], 3)}–{fmt(hist.edges[i + 1], 3)}
              </small>
            </div>
          ))}
        </div>
      )}
      <Table
        head={["特征", "单位", "均值", "标准差", "缺失"]}
        rows={names.map((name) => {
          const s = result.summary_by_feature[name];
          return [name, row.units?.[name], fmt(s.mean, 4), fmt(s.std, 4), s.invalid_count];
        })}
      />
      <small>相对功率为比例，分母频带为 {result.relative_power_denominator_hz.join("–")} Hz。</small>
    </div>
  );
}
function MatrixResult({ c, row }) {
  const r = row.result,
    keys = Object.keys(r.metrics_by_band);
  const [data, load] = useState(null),
    [err, setErr] = useState("");
  const [band, select] = useState(keys.includes("alpha") ? "alpha" : keys[0]);
  useEffect(() => {
    let valid = true;
    load(null);
    setErr("");
    api({ op: "matrix", ctx: c.state.ctx, id: row.id, band })
      .then((reply) => {
        if (reply.error) throw Error(reply.error);
        if (valid) load(reply.matrix);
      })
      .catch((error) => {
        if (valid) setErr(error.message);
      });
    return () => {
      valid = false;
    };
  }, [band, row.id, c.state.ctx]);
  return (
    <div className="e-stack">
      <div className="e-row spread">
        <b>
          {r.method} · {r.n_windows_sampled} 窗 · {r.n_observations} 个观测
        </b>
        <SelectField
          label="连接频段"
          value={band}
          options={keys.map((k) => [k, labelBand(k)])}
          onChange={select}
        />
      </div>
      {data && (
        <Heatmap
          key={band}
          data={data}
          caption={data.estimator}
          choose={
            r.source === c.state.source && c.signal
              ? (pair) => {
                  c.go("signal");
                  c.readSignal({ tab: "wave", edge: pair, channels: pair, channel: pair[0] });
                }
              : null
          }
        />
      )}
      {err && <Note warn>{err}</Note>}
      <Table
        head={["频带", "绝对值均值", "最大绝对值"]}
        rows={keys.map((k) => [
          labelBand(k),
          fmt(r.metrics_by_band[k].mean_absolute_connectivity, 4),
          fmt(r.metrics_by_band[k].max_absolute_connectivity, 4),
        ])}
      />
    </div>
  );
}
function MetricBars({ title, labels, items, testid }) {
  const valid = items.flatMap((item) => item.values).filter(Number.isFinite);
  const max = Math.max(0, ...valid);
  return (
    <section className="e-stack e-metrics" data-testid={testid} aria-label={title}>
      <div className="e-row spread">
        <strong>{title}</strong>
        <div className="e-row">
          {labels.map((name, i) => (
            <small key={name}>
              <i className={"e-key series-" + i} />
              {name}
            </small>
          ))}
        </div>
      </div>
      {!valid.length ? (
        <Note>此指标没有可用读数。</Note>
      ) : (
        <>
          <div className="e-series">
            {items.map(({ name, values }, index) => (
              <div key={index} className="e-metrics-row">
                <span title={name}>{name}</span>
                <div>
                  {values.map((value, i) => (
                    <div className="e-metric" key={i} title={labels[i] + " · " + fmt(value, 4)}>
                      <div className="e-track">
                        <i
                          className={"series-" + i}
                          style={{ width: (Number.isFinite(value) && max > 0 ? (100 * value) / max : 0) + "%" }}
                        />
                      </div>
                      <span aria-label={labels[i] + " " + fmt(value, 4)}>{fmt(value, 4)}</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <small>同一量程 · 0 至 {fmt(max, 4)}。横线表示缺少读数。</small>
        </>
      )}
    </section>
  );
}
function Paired({ data }) {
  const metrics = {
    flat_window_fraction: "平坦窗比例",
    excessive_amplitude_window_fraction: "高幅窗比例",
    median_rms_uv: "RMS 中位数 (µV)",
    median_peak_to_peak_uv: "峰峰值中位数 (µV)",
    line_noise_ratio_50hz: "50 Hz 比值",
    line_noise_ratio_60hz: "60 Hz 比值",
  };
  const [metric, select] = useState("median_rms_uv");
  if (data.status !== "compared") return <Note warn>不可比较 · {data.reason || "缺少可配对通道或时间窗"}</Note>;
  return (
    <div className="e-stack" data-testid="paired-qc">
      <div className="e-row">
        <b>
          {data.paired_windows} 个配对窗 · {data.paired_channels?.length} 个匹配通道
        </b>
        {data.before_status && (
          <>
            <Status value={data.before_status} />
            <ArrowRight size={15} />
            <Status value={data.after_status} />
          </>
        )}
      </div>
      {data.integrity === "legacy_structure_only" && (
        <Note warn>旧版输出缺少配对报告的散列，仅核对了输出身份和配对结构。</Note>
      )}
      <Table
        head={["配对指标", "处理前", "处理后", "后 − 前"]}
        rows={Object.entries(data.summary || {}).map(([k, v]) => [
          metrics[k] || k,
          fmt(v.before_mean, 4),
          fmt(v.after_mean, 4),
          fmt(v.mean_delta, 4),
        ])}
      />
      {data.per_channel && (
        <>
          <SelectField label="逐通道对照" options={Object.entries(metrics)} value={metric} onChange={select} />
          <MetricBars
            title={metrics[metric]}
            testid="paired-bars"
            labels={["处理前", "处理后"]}
            items={data.per_channel.map((x) => ({
              name: x.channel,
              values: [x.before[metric], x.after[metric]],
            }))}
          />
          <details className="e-detail">
            <summary>逐通道数值与差值</summary>
            <Table
              head={["通道", "处理前", "处理后", "差值"]}
              rows={data.per_channel.map((x) => [
                x.channel,
                fmt(x.before[metric], 4),
                fmt(x.after[metric], 4),
                fmt(x.delta_after_minus_before[metric], 4),
              ])}
            />
          </details>
        </>
      )}
      <small>仅对齐实际观测通道与保留的时间段，指标下降本身不能证明信号质量改善。</small>
    </div>
  );
}
function Comparison({ data }) {
  const rows = data.recordings;
  const checks = {
    present: "格式通过",
    missing: "未提供",
    invalid_shape: "形状不符",
    nonfinite: "含非有限值",
    invalid: "需复核",
  };
  const frequency = data.power_range_hz?.map((x) => fmt(x, 3)).join("–");
  const notes = [...new Set([...data.warnings, ...data.reasons])];
  const bands = Array.from(new Set(rows.flatMap((r) => r.bands.map((b) => b.name))));
  const [band, selectBand] = useState(bands.includes("alpha") ? "alpha" : bands[0]);
  return (
    <div className="e-stack">
      <div className="e-row">
        <Status value={data.status} />
        <span>共同实测通道 · {data.common_channels.join("，") || "无"}</span>
      </div>
      {notes.length > 0 && <Note warn>{notes.join(" ")}</Note>}
      <Table
        head={["记录", "采样率", "窗长", "实际抽窗", "来源单位", "参考", "平均 |r|", "预存 FC 检查"]}
        rows={rows.map((r, i) => [
          i + 1 + " · " + baseName(r.source),
          r.sfreq + " Hz",
          fmt(r.window_seconds) + " s",
          r.window_indices.length + " / " + r.n_windows,
          (r.unit_assumed ? "假定 " : "") + r.source_unit,
          r.reference || "未知",
          fmt(r.fc_mean_abs, 4),
          checks[r.fc_check?.status] || "未知",
        ])}
      />
      <small>
        {frequency
          ? "功率谱比较范围 " + frequency + " Hz · " + data.frequency_grid_size + " 个采样频点。"
          : "无可用的共同频率范围。"}
        连接指标由 Pearson 逐窗重算后取均值。预存 FC 单独检查形状、有限值、对称性、对角线和范围。
      </small>
      <details className="e-detail">
        <summary>抽窗与通道匹配详情</summary>
        <Table
          head={["记录", "所选窗号", "排除通道", "平坦通道", "预存 FC 最大不对称误差"]}
          rows={rows.map((r, i) => [
            i + 1 + " · " + baseName(r.source),
            r.window_indices.map((index) => index + 1).join("，"),
            r.excluded_channels?.join("，") || "无",
            r.flat_channels?.join("，") || "无",
            fmt(r.fc_check?.max_symmetry_error, 5),
          ])}
        />
      </details>
      <Table
        head={["记录对", "PSD JS (bit)", "FC 平均绝对差", "状态"]}
        rows={data.pairs.map((p) => [
          p.left + 1 + " ↔ " + (p.right + 1),
          fmt(p.psd_js, 5),
          fmt(p.fc_mae, 5),
          p.reasons?.join(" ") || statusText[p.status],
        ])}
      />
      {bands.length > 0 && (
        <>
          <SelectField
            label="对比频带"
            value={band}
            options={bands.map((b) => [b, labelBand(b)])}
            onChange={selectBand}
          />
          <MetricBars
            title={labelBand(band) + " · 共同通道平均功率 (µV²)"}
            testid="band-comparison"
            labels={["频带功率"]}
            items={rows.map((r, i) => ({
              name: i + 1 + " · " + baseName(r.source),
              values: [r.bands.find((b) => b.name === band)?.power_uv2],
            }))}
          />
          <Table
            head={["频带", ...rows.map((_, i) => "记录 " + (i + 1) + " (µV²)")]}
            rows={bands.map((k) => [
              labelBand(k),
              ...rows.map((r) => fmt(r.bands.find((b) => b.name === k)?.power_uv2, 4)),
            ])}
          />
        </>
      )}
    </div>
  );
}
function BatchData({ c, row }) {
  const r = row.result;
  return (
    <div className="e-stack">
      <b>
        已完成 {r.completed} · 失败 {r.failed} · 需复核 {r.requires_review || 0} · 待执行 {r.pending || 0} · 跳过 {row.batch.skipped.length}
      </b>
      <Table
        head={["输入", "状态", "产物或原因"]}
        rows={[
          ...row.batch.files.map((x) => [
            x.source,
            <Status value={x.status} />,
            x.output_npz ? (
              <Button kind="small" onClick={() => c.choose("file", { path: x.output_npz })}>
                打开输出
              </Button>
            ) : (
              x.status === "requires_review" ? (
                <span>
                  {x.qc?.flagged_channels?.length > 0 && ("标记通道 " + x.qc.flagged_channels.join("、") + " · ")}
                  {x.qc?.issues?.length
                    ? x.qc.issues.map((issue) => ({
                        flat_or_low_variance: "平直或低方差信号",
                        high_amplitude: "振幅过高",
                        line_noise: "工频干扰",
                        non_finite: "包含非有限值",
                      }[issue] || issue)).join("、")
                    : x.qc?.error || x.error} · 请单独检查该记录，批量审批不会跳过质控。
                </span>
              ) : x.error
            ),
          ]),
          ...row.batch.skipped.map((x) => [x.source, "跳过", x.reason]),
        ]}
      />
      {row.status === "partial_failure" && row.origin !== "agent" && (
        <div>
          <Button icon={RotateCcw} onClick={() => c.act("retry", { id: row.run_id })}>
            复核并重试未完成项
          </Button>
        </div>
      )}
    </div>
  );
}
function ResultDetail({ c, row = c.detail, compact = false }) {
  if (!row) return null;
  const r = row.result,
    tool = row.tool;
  const related = c.state.results.filter((other) => other.related_id === row.id);
  const images = row.files.filter((x) => x.image);
  const toolRows = Object.entries(r)
    .filter(
      ([k, v]) =>
        ["number", "string", "boolean"].includes(typeof v) &&
        !k.includes("json") &&
        !k.includes("html") &&
        !k.includes("npz") &&
        k !== "source",
    )
    .map(([k, v]) => [
      {
        sfreq: "采样率 (Hz)",
        window_seconds: "窗长 (s)",
        n_channels: "通道数",
        kind: "类型",
        duration_seconds: "累计时长 (s)",
        n_windows: "窗口数",
        samples_per_window: "每窗点数",
        cache_hit: "缓存命中",
        peak_psd_frequency_hz: "峰值频率 (Hz)",
        n_windows_sampled: "抽样窗数",
        size_bytes: "文件字节数",
        nonfinite_samples: "非有限采样点",
        annotation_count: "注释数",
        qc_comparison_status: "配对状态",
        qc_paired_windows: "配对窗口数",
      }[k] || k,
      typeof v === "boolean" ? (v ? "是" : "否") : String(v),
    ]);
  return (
    <div className="e-stack" key={row.id}>
      {!compact && c.record && (row.source === c.state.source || r.output_npz === c.state.source) && (
        <RecordHead c={c} />
      )}
      {!compact && (
        <div className="e-row spread">
          <Button kind="ghost" icon={ArrowLeft} onClick={() => c.go("results")}>
            全部结果
          </Button>
          <div className="e-row">
            <Button
              icon={Pin}
              onClick={() =>
                c.act("pin", { id: row.id, pinned: !c.state.results.find((x) => x.id === row.id)?.pinned })
              }
            >
              {c.state.results.find((x) => x.id === row.id)?.pinned ? "取消固定" : "固定结果"}
            </Button>
            {row.related_id && (
              <Button icon={ArrowLeft} onClick={() => c.openResult(row.related_id)}>
                返回关联结果
              </Button>
            )}
            {tool !== "lookup_eeg_evidence" && (
              <Button icon={BookOpen} onClick={() => c.research(row)}>
                查方法依据
              </Button>
            )}
            <Button icon={FileDown} onClick={() => c.act("bundle", { ids: [row.id] })}>
              导出报告
            </Button>
          </div>
        </div>
      )}
      <Panel
        title={row.title}
        sub={"#" + row.id + " · " + (baseName(row.source) || "项目") + " · " + stampText(row.created)}
        tools={<Status value={row.status} />}
      >
        {r.output_npz && (
          <div className="e-row">
            <Button kind="primary" icon={Activity} onClick={() => c.choose("file", { path: r.output_npz })}>
              打开输出波形
            </Button>
            {r.output_npz === c.state.source && <Button onClick={() => c.go("features")}>分析特征</Button>}
          </div>
        )}
        {row.status === "failed" ? (
          <Note warn>{r.error || "此步骤未完成"}</Note>
        ) : tool === "compare_transforms" ? (
          <TransformDeltas data={r} />
        ) : tool === "transform_eeg" ? (
          r.plots?.length ? (
            <TransformResult c={c} row={row} compact={compact} />
          ) : (
            <Table head={["指标", "值"]} rows={Object.entries(r.summary || {})} />
          )
        ) : tool === "analyze_connectivity" ? (
          <MatrixResult c={c} row={row} />
        ) : tool === "extract_features" ? (
          <FeatureResult c={c} row={row} />
        ) : tool === "assess_eeg_quality" ? (
          <QcTable data={r} />
        ) : tool === "compare_eeg_quality" ? (
          <Paired data={row.paired || r} />
        ) : tool === "compare_recordings" ? (
          <Comparison data={r} />
        ) : tool === "batch_preprocess" && row.batch ? (
          <BatchData c={c} row={row} />
        ) : r.citations ? (
          <Citations data={r} />
        ) : toolRows.length > 0 ? (
          <Table head={["项目", "值"]} rows={toolRows} />
        ) : null}
        {r.shape && <strong>输出形状 · {r.shape.join(" × ")}</strong>}
        {tool === "preprocess_eeg" && row.paired && (
          <details className="e-detail">
            <summary>查看处理前后质控</summary>
            <Paired data={row.paired} />
          </details>
        )}
        {r.channels && Array.isArray(r.channels) && !r.channels.some((x) => typeof x === "object") && (
          <p>{r.channels.join(" · ")}</p>
        )}
        {r.ica && <Details data={r.ica} label="ICA 实际执行记录" />}
        {r.window_qc && <Details data={r.window_qc} label="窗保留与剔除情况" />}
        {r.preprocessing_parameters && <Details data={r.preprocessing_parameters} label="实际处理参数" />}
        {r.mean_bandpower_uv2 && (
          <Table
            head={["频带", "功率 (µV²)"]}
            rows={Object.entries(r.mean_bandpower_uv2).map(([k, v]) => [k, fmt(v, 4)])}
          />
        )}
        {[...(r.issues || []), ...(r.scientific_warnings || [])].map((issue, i) => (
          <Note key={i} warn>
            {issue}
          </Note>
        ))}
        {row.file_warning && <Note warn>{row.file_warning}</Note>}
        {Object.entries(r.skipped_plots || {}).map(([name, reason]) => (
          <Note key={name} warn>
            跳过 {name} · {reason}
          </Note>
        ))}
        {!!images.length && (
          <div className="e-gallery">
            {images.map((file) => (
              <SavedImage key={file.name} file={file} row={row} c={c} />
            ))}
          </div>
        )}
        {row.files.length > 0 && (
          <div className="e-row">
            {row.files.map((file) => (
              <Button
                kind="small"
                icon={Download}
                key={file.index}
                title={sizeText(file.bytes)}
                onClick={() => c.act("download", { id: row.id, index: file.index })}
              >
                {file.name}
              </Button>
            ))}
          </div>
        )}
        {images.length > 0 && <small>需要离线浏览图文时，请导出报告并解压后打开 index.html。</small>}
        {!!related.length && (
          <div className="e-stack">
            <div className="e-row spread">
              <b>已关联的证据</b>
              <Button
                kind="small"
                onClick={() => c.act("bundle", { ids: [row.id, ...related.map((r) => r.id)] })}
              >
                连同引用导出
              </Button>
            </div>
            {related.map((item) => (
              <Button icon={BookOpen} key={item.id} onClick={() => c.openResult(item.id)}>
                #{item.id} · {item.title}
              </Button>
            ))}
          </div>
        )}
        <Details
          data={{
            输入: row.source,
            参数: row.parameters,
            任务: row.run_id,
            结果: tool === "transform_eeg" ? { ...r, plots: undefined } : r,
          }}
        />
      </Panel>
    </div>
  );
}
