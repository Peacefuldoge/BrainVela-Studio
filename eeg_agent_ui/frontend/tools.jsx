function NeedsWindows({ c }) {
  return (
    <Empty title="请先取得已分窗的 EEG 记录" icon={Layers}>
      <p>当前是连续信号。预处理后将自动打开输出，也可直接查看原始波形。</p>
      <div className="e-row">
        <Button onClick={() => c.go("signal")}>信号分析</Button>
        <Button kind="primary" onClick={() => c.go("pre")}>
          配置预处理
        </Button>
      </div>
    </Empty>
  );
}
function Gallery({ c }) {
  const [plots, setPlots] = useState(["traces", "psd", "fc_heatmap", "channel_qc"]);
  const [windows, setWindows] = useState(c.defaults.visualize_eeg?.max_windows);
  if (!c.isReady) return <NeedsWindows c={c} />;
  const all = Object.values(c.state.plots).flatMap((x) => Object.keys(x));
  return (
    <Panel
      title="图表与报告"
      sub="多选图种。图表由 Core 生成，保留至项目结果并可下载。"
      tools={
        <div className="e-row">
          <Button onClick={() => setPlots(["traces", "psd", "fc_heatmap", "channel_qc"])}>常用图</Button>
          <Button onClick={() => setPlots(all)}>全选 {all.length} 种</Button>
          <Button onClick={() => setPlots([])}>清空</Button>
        </div>
      }
    >
      {Object.entries(c.state.plots).map(([label, types]) => (
        <div key={label} className="e-plot-group">
          <b>{label}</b>
          <div className="e-row">
            {Object.entries(types).map(([type, text]) => (
              <Button
                key={type}
                aria-pressed={plots.includes(type)}
                icon={plots.includes(type) ? Check : Plus}
                onClick={() => setPlots((a) => (a.includes(type) ? a.filter((n) => n !== type) : [...a, type]))}
              >
                {text}
              </Button>
            ))}
          </div>
        </div>
      ))}
      <Note>
        报告中的连接图来自文件自带的 FC 或 Core 回算的 Pearson
        相关。其他连接方法请在「特征」中计算并查看相应矩阵。
      </Note>
      <div className="e-control-row e-limited-action">
        <Field label="最多抽取窗口数" type="number" min="1" max="128" value={windows} onChange={setWindows} />
        <Button
          kind="primary"
          icon={Images}
          disabled={!plots.length || !!c.busy}
          onClick={() => c.run("visualize_eeg", { plots: plots.join(","), max_windows: windows })}
        >
          生成 {plots.length} 种图表
        </Button>
      </div>
    </Panel>
  );
}
function Features({ c }) {
  const def = c.defaults;
  const [conn, setConn] = useState(def.analyze_connectivity),
    [feat, setFeat] = useState(def.extract_features);
  const [spec, setSpec] = useState(def.analyze_spectrum.max_windows);
  const [custom, change] = useState(false);
  const [bands, setBands] = useState([
    ["delta", 1, 4],
    ["theta", 4, 8],
    ["alpha", 8, 13],
    ["beta", 13, 30],
    ["gamma", 30, 45],
  ]);
  if (!c.isReady) return <NeedsWindows c={c} />;
  function featureRun(tool, p) {
    const use = custom && (tool === "extract_features" || conn.method !== "pearson");
    if (
      use &&
      (!bands.length ||
        bands.some(([name, l, h]) => !name.trim() || !(+l > 0 && +h > +l && +h < c.record.sfreq / 2)) ||
        new Set(bands.map((x) => x[0].trim())).size !== bands.length)
    ) {
      c.setAlert("频带名称必须唯一且非空，起止频率应为正、递增并低于采样率的一半。");
      return;
    }
    const params = {
      ...p,
      bands: use ? Object.fromEntries(bands.map(([k, l, h]) => [k.trim(), [+l, +h]])) : null,
    };
    c.run(tool, params);
  }
  return (
    <div className="e-stack">
      <Panel title="功能连接" sub="按多个窗口计算连接，保留方法、观测数、每个频带的矩阵及其来源。">
        {!c.allowed("analyze_connectivity") && (
          <Note>至少需要两个通道才能计算连接。单通道记录仍可提取特征和计算频谱。</Note>
        )}
        <div className="e-form-grid">
          <SelectField
            label="连接方法"
            value={conn.method}
            onChange={(x) => setConn({ ...conn, method: x, backend: x === "pearson" ? "scipy" : conn.backend })}
            options={[
              ["pearson", "Pearson 相关"],
              ["coh", "相干性 · COH"],
              ["imcoh", "虚部相干 · ImCoh"],
              ["plv", "相位锁定值 · PLV"],
              ["pli", "相位滞后指数 · PLI"],
              ["wpli", "加权 PLI · wPLI"],
            ]}
          />
          <Field
            label="连接抽窗上限"
            type="number"
            value={conn.max_windows}
            onChange={(x) => setConn({ ...conn, max_windows: x })}
          />
          {conn.method !== "pearson" && (
            <>
              <SelectField
                label="计算后端"
                value={conn.backend}
                onChange={(x) => setConn({ ...conn, backend: x })}
                options={[
                  ["scipy", "SciPy"],
                  ["mne", "MNE（可选依赖）"],
                ]}
              />
              {conn.backend === "scipy" && (
                <Field
                  label="分段时长 (s)"
                  type="number"
                  value={conn.segment_seconds}
                  onChange={(x) => setConn({ ...conn, segment_seconds: x })}
                />
              )}
            </>
          )}
        </div>
        <div className="e-row spread">
          <small>
            {conn.method === "pearson"
              ? "宽带 · 逐窗相关取均值"
              : custom
                ? "采用下方自定义频带"
                : "采用 Core 默认频带"}
          </small>
          <Button
            icon={Network}
            kind="primary"
            disabled={!c.allowed("analyze_connectivity")}
            onClick={() => featureRun("analyze_connectivity", conn)}
          >
            计算连接矩阵
          </Button>
        </div>
      </Panel>
      <Panel title="手工特征" sub="提取逐窗、逐通道特征。生成 CSV、NPZ 和特征清单。">
        <div className="e-form-grid">
          <Field
            label="特征抽窗上限"
            type="number"
            value={feat.max_windows}
            onChange={(x) => setFeat({ ...feat, max_windows: x })}
          />
          <SelectField
            label="频带微分熵"
            value={feat.band_de_method}
            options={[
              ["filtered", "时域滤波"],
              ["psd", "谱积分"],
            ]}
            onChange={(x) => setFeat({ ...feat, band_de_method: x })}
          />
          <Field
            label="Welch 时长 (s)"
            type="number"
            value={feat.welch_seconds}
            onChange={(x) => setFeat({ ...feat, welch_seconds: x })}
          />
          <Field
            label="滤波阶数"
            type="number"
            value={feat.filter_order}
            onChange={(x) => setFeat({ ...feat, filter_order: x })}
          />
          {[0, 1].map((i) => (
            <Field
              key={i}
              label={i ? "总功率上限 (Hz)" : "总功率下限 (Hz)"}
              type="number"
              value={feat.total_band[i]}
              onChange={(x) =>
                setFeat({ ...feat, total_band: feat.total_band.map((v, j) => (i === j ? x : v)) })
              }
            />
          ))}
          <SelectField
            label="无单位时采用"
            value={feat.assume_unit}
            options={["uV", "mV", "V"]}
            onChange={(x) => setFeat({ ...feat, assume_unit: x })}
          />
        </div>
        <div>
          <Button kind="primary" icon={BarChart3} onClick={() => featureRun("extract_features", feat)}>
            提取特征
          </Button>
        </div>
      </Panel>
      <Panel
        title="频带设置"
        sub="自定义频带作用于特征和非 Pearson 连接。单窗预览与频谱统计仍采用各自的默认频带。"
      >
        <Toggle label="自定义频带" checked={custom} onChange={change} />
        {custom && (
          <>
            {bands.map((row, i) => (
              <div className="e-control-row e-band-fields" key={i}>
                {row.map((v, j) => (
                  <Field
                    key={j}
                    label={["名称", "下限 (Hz)", "上限 (Hz)"][j]}
                    value={v}
                    type={j ? "number" : "text"}
                    onChange={(x) =>
                      setBands((old) => old.map((a, k) => (k === i ? a.map((b, l) => (l === j ? x : b)) : a)))
                    }
                  />
                ))}
                <Button
                  icon={X}
                  aria-label={"删除频带 " + (i + 1)}
                  onClick={() => setBands((old) => old.filter((_, k) => k !== i))}
                />
              </div>
            ))}
            <div>
              <Button icon={Plus} onClick={() => setBands([...bands, ["", 1, 4]])}>
                增加频带
              </Button>
            </div>
          </>
        )}
      </Panel>
      <Panel title="跨窗频谱统计">
        <div className="e-control-row e-spectrum-actions">
          <Field label="频谱抽窗上限" type="number" value={spec} onChange={setSpec} />
          <Button icon={Activity} onClick={() => c.run("analyze_spectrum", { max_windows: spec })}>
            计算频谱
          </Button>
        </div>
      </Panel>
    </div>
  );
}
function Compare({ c }) {
  const files = c.state.files.filter((f) => /\.npz$/i.test(f.path) && (!f.kind || f.kind === "windowed"));
  const [chosen, set] = useState(() => (files.some((x) => x.path === c.state.source) ? [c.state.source] : []));
  const [limit, setLimit] = useState(32);
  return (
    <Panel title="跨记录对比" sub="选取 2 至 8 份已分窗的 NPZ。采用共同实测通道，对比频带功率、PSD 与连接。">
      <Note>同后缀的连续文件不参与比较。运行时核对通道、参考、频率范围和窗长。</Note>
      <div className="e-file-choices">
        {files.map((f) => (
          <Toggle
            key={f.path}
            label={f.name + " · " + (f.sample ? "合成示例" : f.location)}
            checked={chosen.includes(f.path)}
            onChange={(active) => set((a) => (active ? [...a, f.path] : a.filter((x) => x !== f.path)))}
          />
        ))}
      </div>
      {files.length < 2 && (
        <div className="e-row e-compare-demos">
          <small>可先把两份合成示例加入当前项目。</small>
          <Button
            onClick={async () => {
              const reply = await c.act("demo", { name: "TDBRAIN" });
              if (reply) c.go("compare");
            }}
          >
            打开 TDBRAIN
          </Button>
          <Button
            onClick={async () => {
              const reply = await c.act("demo", { name: "PRED_CT" });
              if (reply) c.go("compare");
            }}
          >
            打开 PRED+CT
          </Button>
        </div>
      )}
      <div className="e-control-row e-limited-action">
        <Field label="每份抽窗上限" type="number" value={limit} onChange={setLimit} />
        <Button
          kind="primary"
          icon={Columns2}
          disabled={chosen.length < 2 || chosen.length > 8}
          onClick={() =>
            c.act("compare", { sources: chosen, max_windows: Number(limit) }, (r) => c.showDetail(r.detail))
          }
        >
          对比 {chosen.length} 份记录
        </Button>
      </div>
    </Panel>
  );
}
