// Small controls shared across all functional areas.
const sections = [
  ["signal", "信号分析", Activity],
  ["transforms", "信号变换", Waves],
  ["pre", "预处理", SlidersHorizontal],
  ["features", "特征", BarChart3],
  ["gallery", "图表报告", Images],
  ["compare", "记录对比", Columns2],
  ["batch", "批处理", Layers],
];
const plots = {
  wave: "波形",
  psd: "功率谱",
  fc: "连接矩阵",
  map: "脑地形图",
  trend: "窗口趋势",
  qc: "通道质控",
  info: "记录信息",
};
const statusText = {
  completed: "已完成",
  running: "运行中",
  failed: "失败",
  awaiting_approval: "待审批",
  rejected: "已拒绝",
  interrupted: "中断",
  partial_success: "部分成功",
  started: "已开始",
  partial_failure: "部分失败",
  pending: "待执行",
  skipped: "跳过",
  pass: "通过",
  requires_review: "需复核",
  compared: "可比较",
  not_comparable: "不可比较",
  comparable: "可比较",
};
const bandsCN = { delta: "δ", theta: "θ", alpha: "α", beta: "β", gamma: "γ", broadband: "全频" };
const baseName = (p) =>
  String(p || "")
    .split(/[\\/]/)
    .pop();
const fmt = (x, n = 2) =>
  x == null || !Number.isFinite(+x)
    ? "—"
    : Math.abs(x) > 0 && Math.abs(x) < Math.pow(10, -n)
      ? (+x).toExponential(2)
      : String(+Number(x).toFixed(n));
const stampText = (x) =>
  x
    ? new Date(x).toLocaleString("zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "";
const sizeText = (bytes) =>
  bytes == null ? "" : bytes >= 1048576 ? fmt(bytes / 1048576, 1) + " MB" : fmt(bytes / 1024, 1) + " KB";
const labelBand = (b) => (bandsCN[b] || "") + " " + b;
const isEgi = (source) => /\.raw$/i.test(source);
const egiCalibration = "位深或量程缺失，每个输入计数暂按 1 µV 换算。请核对采集系统的校准信息。";
function UnitWarning({ signal }) {
  if (!signal?.unit_assumed) return null;
  return (
    <Note warn>
      {isEgi(signal.source)
        ? egiCalibration
        : "文件没有单位标记，当前按 " + signal.source_unit + " 读取。请先核对单位再解释振幅。"}
    </Note>
  );
}
const opName = {
  prepare: "正在校验处理方案",
  confirm: "执行中",
  signal: "正在读取信号",
  transform_info: "正在读取变换所需的通道信息",
  ask: "助手正在处理",
  open: "正在读取文件",
  demo: "正在打开示例",
  upload: "正在上传",
  compare: "正在对比记录",
  bundle: "正在打包报告",
};
const defaultView = () => ({
  tab: "wave",
  window: 0,
  channels: null,
  channel: null,
  band: "alpha",
  gain: 1,
  wave_scale: "channel",
  relative: false,
  zoom: 1,
  offset: 0,
  max_windows: 32,
  edge: null,
  fc_pair: null,
  scale: "auto",
  threshold: 0,
  db: false,
  full: false,
  metric: "rms_uv",
});
const api = async (payload) => {
  const answer = await callAction({ name: "workspace", payload });
  if (!answer?.success || !answer.response) throw Error("工作台连接已中断，请刷新页面重新连接。");
  return answer.response;
};
const downloadFile = (f) => {
  const a = document.createElement("a");
  a.href = apiClient.getElementUrl(f.id, props.transport);
  a.download = f.name;
  a.click();
};
function Button({ icon: Icon, children, kind = "", ...rest }) {
  return (
    <button type="button" className={"e-btn " + kind} {...rest}>
      {Icon && <Icon size={16} strokeWidth={1.8} aria-hidden="true" />}
      {children}
    </button>
  );
}
function Status({ value }) {
  return <span className={"e-status " + value}>{statusText[value] || value}</span>;
}
function SelectField({ label, value, options, onChange, disabled = false }) {
  return (
    <label className="e-field">
      <span>{label}</span>
      <select aria-label={label} disabled={disabled} value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) =>
          Array.isArray(o) ? (
            <option key={o[0]} value={o[0]}>
              {o[1]}
            </option>
          ) : (
            <option key={o} value={o}>
              {o}
            </option>
          ),
        )}
      </select>
    </label>
  );
}
function Field({ label, value, onChange, placeholder = "", type = "text", issue, ...rest }) {
  const issueId = React.useId();
  return (
    <label className="e-field">
      <span>{label}</span>
      <input
        {...rest}
        type={type}
        aria-label={label}
        aria-invalid={!!issue}
        aria-describedby={issue ? issueId : undefined}
        step={type === "number" ? "any" : undefined}
        placeholder={placeholder}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value)}
      />
      {issue && (
        <small className="e-issue" id={issueId}>
          {issue}
        </small>
      )}
    </label>
  );
}
function Toggle({ label, checked, onChange }) {
  return (
    <label className="e-toggle">
      <input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}
function Details({ data, label = "技术详情" }) {
  return (
    <details className="e-detail">
      <summary>{label}</summary>
      <pre>{JSON.stringify(data, null, 2)}</pre>
    </details>
  );
}
function Note({ children, warn = false }) {
  return <div className={"e-note" + (warn ? " warn" : "")}>{children}</div>;
}
function Empty({ title, children, icon: Icon = FileText }) {
  return (
    <div className="e-empty">
      <Icon size={29} strokeWidth={1.5} />
      <strong>{title}</strong>
      {children}
    </div>
  );
}
function Panel({ title, tools, children, sub }) {
  return (
    <section className="e-panel">
      <div className="e-row spread e-panel-title">
        <div>
          <h3>{title}</h3>
          {sub && <small>{sub}</small>}
        </div>
        {tools}
      </div>
      {children}
    </section>
  );
}
function Table({ head, rows, id }) {
  return (
    <div className="e-table-wrap" data-testid={id}>
      <table>
        <thead>
          <tr>
            {head.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((v, j) => (
                <td key={j}>{v ?? "—"}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function Overlay({ title, close, children, wide = false, drawer = false }) {
  const dialog = useRef(null);
  useEffect(() => {
    const prior = document.activeElement;
    const node = dialog.current;
    if (!node.open) node.showModal();
    return () => {
      node.close();
      prior?.focus();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      aria-label={title}
      className={"e-dialog" + (wide ? " wide" : "") + (drawer ? " drawer" : "")}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="e-row spread e-dialog-head">
        <h2>{title}</h2>
        <Button icon={X} aria-label="关闭" kind="ghost" onClick={close} />
      </div>
      <div className="e-dialog-body">{children}</div>
    </dialog>
  );
}
function useMeasure() {
  const [node, setNode] = useState(null),
    [width, setWidth] = useState(620);
  useEffect(() => {
    if (!node) return;
    const measure = () => setWidth(Math.max(180, Math.floor(node.clientWidth)));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [node]);
  return [setNode, width];
}
