function SignalDesk({ c }) {
  const { signal: d, record: r, view: v } = c;
  const selected = v.tab,
    t = !r.can_preview && !["info", "qc"].includes(selected) ? "info" : selected;
  const linked = !["info", "qc"].includes(t);
  const canPin =
    d &&
    linked &&
    (t !== "map" || (d.positions_xy && d.bands.length > 0)) &&
    (t !== "fc" || d.channels.length > 1);
  const titles = {
    wave: "多通道波形",
    psd: "功率谱密度",
    fc: "Pearson 相关",
    map: "频带功率地形图",
    trend: "跨窗口趋势",
  };
  const hint = d
    ? (d.kind === "continuous" ? "连续预览 · 片段" : "当前窗口") +
      " " +
      (d.window + 1) +
      " · " +
      fmt(d.window_seconds, 3) +
      " s"
    : "";
  return (
    <div className="e-stack">
      <div className="e-row spread">
        <div className="e-row e-pills">
          {Object.entries(plots)
            .filter(([k]) => k !== "info" && (r.can_preview || k === "qc") && (k !== "trend" || c.isReady))
            .map(([k, title]) => (
              <Button key={k} aria-pressed={t === k} kind="pill" onClick={() => c.tab(k)}>
                {title}
              </Button>
            ))}
        </div>
        <div className="e-row">
          {d && linked && (
            <Button
              icon={Pin}
              kind="ghost"
              disabled={!canPin}
              onClick={() =>
                c.act("pin_view", { view: v }, () => {
                  c.setRail("results");
                  c.setOpen(true);
                })
              }
            >
              固定视图
            </Button>
          )}
          {linked && (
            <Button
              icon={c.fit ? Minimize2 : Maximize2}
              kind="ghost"
              title="切换大图"
              aria-label="切换大图"
              onClick={() => c.setFit(!c.fit)}
            />
          )}
        </div>
      </div>
      {t === "info" ? (
        <Information c={c} />
      ) : t === "qc" ? (
        <Quality c={c} />
      ) : d ? (
        <Panel title={titles[t]} sub={hint} tools={<WindowStepper c={c} />}>
          {t === "wave" && <TraceChart c={c} />}
          {t === "psd" && <Spectrum c={c} />}
          {t === "fc" && (
            <Heatmap
              key={d.window + "-" + d.source}
              data={d.fc}
              caption="当前窗 · Pearson r"
              first={v.channel}
              view={v}
              onView={c.setView}
              choose={(pair) => c.readSignal({ tab: "wave", edge: pair, channels: pair, channel: pair[0] })}
            />
          )}
          {t === "map" && <Scalp c={c} />}
          {t === "trend" && <Trend c={c} />}
          <div className="e-row spread e-below">
            <ChannelPicker c={c} />
            <div className="e-row">
              {t === "psd" && c.isReady && (
                <Button icon={BarChart3} kind="tint" onClick={() => c.run("analyze_spectrum")}>
                  跨窗频谱统计
                </Button>
              )}
              {t === "fc" && c.isReady && d.channels.length > 1 && (
                <>
                  <Button
                    icon={BarChart3}
                    kind="tint"
                    disabled={!c.allowed("analyze_connectivity")}
                    onClick={() =>
                      c.run("analyze_connectivity", { method: "pearson", max_windows: v.max_windows })
                    }
                  >
                    跨窗 Pearson 均值
                  </Button>
                  <Button icon={Network} kind="tint" onClick={() => c.go("features")}>
                    更多连接算法
                  </Button>
                </>
              )}
              <Button icon={Sparkles} kind="ghost" onClick={() => c.askAbout(contextQuestion(c))}>
                解释此图
              </Button>
            </div>
          </div>
        </Panel>
      ) : (
        <Empty title={c.busy ? "正在读取信号…" : "暂时无法绘图"}>
          {!c.busy && (
            <Button icon={RefreshCw} onClick={() => c.readSignal()}>
              重试预览
            </Button>
          )}
        </Empty>
      )}
      {linked && d?.warnings?.length > 0 && <Note>{d.warnings.join(" ")}</Note>}
      {linked && d?.unit_assumed && (
        <Note warn>文件没有单位标记，当前按 {d.source_unit} 读取。请先核对单位再解释振幅。</Note>
      )}
      {linked && (
        <div className="e-row spread">
          <small>预览直接取自当前记录。处理和报告均需手动执行。</small>
          <Button kind="tint" icon={ArrowRight} onClick={() => c.go(c.isReady ? "gallery" : "pre")}>
            {c.isReady ? "选择报告图表" : "配置预处理"}
          </Button>
        </div>
      )}
    </div>
  );
}
function contextQuestion(c) {
  const d = c.signal,
    v = c.view,
    i = d.selected_channels.indexOf(v.channel),
    k = d.channels.indexOf(v.channel);
  const info = {
    图: plots[v.tab],
    采样率Hz: d.sfreq,
    窗口序号: d.window + 1,
    窗口秒: d.window_seconds,
    通道: v.channel,
    峰峰值微伏: d.ptp_uv[i],
    RMS微伏: d.rms_uv[k],
    各频带功率微伏平方: Object.fromEntries(d.bands.map((b) => [b.name, b.power_uv2[k]])),
    单位是否假定: d.unit_assumed,
    限制: d.warnings,
  };
  if (v.tab === "fc")
    info.Pearson相关 = Object.fromEntries(
      d.channels.map((name, j) => [name, d.fc.matrix[k][j]]).filter(([n]) => n !== v.channel),
    );
  return "请解释以下当前窗口的实测结果和分析限制，区分观察与推断，避免诊断。\n" + JSON.stringify(info);
}
function Information({ c }) {
  const r = c.record;
  return (
    <Panel
      title="记录概览"
      tools={
        <div className="e-row">
          <Button icon={ScanLine} onClick={() => c.run("inspect_eeg")}>
            检查记录
          </Button>
          <Button icon={FileCheck2} onClick={() => c.run("validate_eeg")}>
            完整性校验
          </Button>
          {c.allowed("inspect_output_metadata") && (
            <Button icon={FileText} onClick={() => c.run("inspect_output_metadata")}>
              处理参数与来源
            </Button>
          )}
        </div>
      }
    >
      <Table
        head={["项目", "值"]}
        rows={[
          ["路径", r.path],
          ["数据形状", r.shape?.join(" × ") || "请检查记录"],
          ["采样率", r.sfreq ? fmt(r.sfreq) + " Hz" : "请检查记录"],
          ...(r.source_unit ? [["输入单位", r.source_unit + (r.unit_assumed ? "（假定，请核对）" : "")]] : []),
          ...(r.channels_assumed ? [["通道来源", "自动编号，未确认电极位置"]] : []),
          ["通道", r.channels?.join(" · ") || "请检查记录"],
          [
            r.kind === "windowed" ? "窗口累计时长（含重叠）" : "记录时长",
            fmt(r.duration_seconds ?? r.window_seconds * r.n_windows) + " s",
          ],
          ["配对质控", r.paired && r.metadata ? "有伴随文件，打开时校验" : "缺少配套报告或尚未处理"],
        ]}
      />
      {!r.can_preview && <Note>当前格式可检查和预处理。请先处理为分窗 NPZ 再使用交互图表。</Note>}
      {r.kind !== "windowed" && /[.](npy|npz|mat)$/i.test(r.name) && <InputSettings c={c} />}
    </Panel>
  );
}
function QcTable({ data: d, locate }) {
  return (
    <div className="e-stack">
      <div className="e-row">
        <Status value={d.status} />
        <span>
          {d.n_windows} 个筛查窗 · {d.n_channels} 通道 · 缺失 {fmt(d.missing_fraction * 100, 4)}%
        </span>
      </div>
      {!!d.flagged_channels.length && <Note warn>需复核的通道 · {d.flagged_channels.join("、")}</Note>}
      <Table
        id="qc-table"
        head={["通道", "平坦窗", "高幅窗", "50 Hz 比值", "60 Hz 比值", "标记"]}
        rows={d.channels.map((q, i) => [
          locate ? (
            <Button kind="small" onClick={() => locate(q.name)}>
              {q.name}
            </Button>
          ) : (
            q.name
          ),
          fmt(q.flat_window_fraction * 100) + "%",
          fmt(q.excessive_amplitude_window_fraction * 100) + "%",
          fmt(d.line_noise_ratios?.["50"]?.[i]),
          fmt(d.line_noise_ratios?.["60"]?.[i]),
          q.issues.join(" · ") || "—",
        ])}
      />
    </div>
  );
}
function Quality({ c }) {
  return (
    <Panel
      title="通道质控"
      sub="按当前阈值筛查，标记只用于复核。"
      tools={
        <div className="e-row">
          <Button icon={Settings2} onClick={() => c.setModal("qc")}>
            设置阈值
          </Button>
          <Button
            icon={Play}
            kind="primary"
            onClick={() =>
              c.run("assess_eeg_quality", c.qc?.parameters ? omitSource(c.qc.parameters) : {}, c.setQc)
            }
          >
            快速质控
          </Button>
        </div>
      }
    >
      {c.qc ? (
        <>
          <QcTable data={c.qc.result} locate={c.signal ? (name) => focusChannel(c, name) : null} />
          <div className="e-row spread">
            <small>
              {c.isReady
                ? "取开头至多 " + c.qc.parameters.max_windows + " 窗"
                : "取开头至多 " + c.qc.parameters.max_raw_seconds + " 秒"}{" "}
              · 点击通道查看预览，不代表异常发生在当前窗口
            </small>
            <Button
              icon={Pin}
              onClick={() => c.act("pin", { id: c.qc.id, pinned: true }, () => c.setOpen(true))}
            >
              固定质控结果
            </Button>
          </div>
          <Details data={c.qc.parameters} label="本次筛查设置" />
        </>
      ) : (
        <Empty title={c.busy ? "正在计算通道指标…" : "可手动运行快速质控"} />
      )}
    </Panel>
  );
}
function QcForm({ c }) {
  const [p, set] = useState(c.qc ? omitSource(c.qc.parameters) : c.defaults.assess_eeg_quality);
  return (
    <div className="e-stack">
      {[
        [c.isReady ? "max_windows" : "max_raw_seconds", c.isReady ? "最大窗口数" : "最大秒数"],
        ["flat_uv", "平坦阈值 (µV)"],
        ["high_amplitude_uv", "高幅阈值 (µV)"],
        ["line_ratio_limit", "工频比值上限"],
      ].map(([key, label]) => (
        <Field key={key} label={label} type="number" value={p[key]} onChange={(x) => set({ ...p, [key]: x })} />
      ))}
      <Button
        kind="primary"
        onClick={() =>
          c.run("assess_eeg_quality", p, (result) => {
            c.setQc(result);
            c.setModal(null);
          })
        }
      >
        按此设置筛查
      </Button>
    </div>
  );
}
