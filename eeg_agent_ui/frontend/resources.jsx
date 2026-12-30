const lemonImportHint =
  "压缩包仅支持 MPI LEMON 的 EEG_Raw_BIDS_ID 原始包 sub-*.tar.gz。预处理包和电极定位包无法导入。解包后的 VHDR、EEG、VMRK 保存在输出目录的 uploads 中，需要额外磁盘空间。";
const egiImportHint = "EGI .raw 仅支持未分段的连续记录。校准信息缺失时请核对幅值，ERP 默认不按事件自动分段。";
function Resources({ c }) {
  const { state: s, act, change, choose, setModal, rail, fileQuery, setFileQuery, openResult } = c;
  const listed = s.files.filter((f) => f.path.toLowerCase().includes(fileQuery.toLowerCase()));
  const paths = new Set(listed.map((f) => f.path)),
    children = new Map();
  const files = listed.filter((f) => {
    if (!f.parent || !paths.has(f.parent)) return true;
    if (!children.has(f.parent)) children.set(f.parent, []);
    children.get(f.parent).push(f);
    return false;
  });
  const row = (f, child = false) => (
    <button
      type="button"
      key={f.path}
      onClick={() => choose("file", { path: f.path })}
      title={f.path}
      className={"e-file" + (child ? " child" : "")}
      aria-current={s.source === f.path ? "true" : undefined}
    >
      {child ? <ChevronRight size={15} /> : <FileText size={15} />}
      <span>
        <span className="e-basename">{f.name}</span>
        <small>
          {f.sample ? "合成示例" : f.parent ? "处理输出" : "项目记录"} · {f.location}
        </small>
      </span>
    </button>
  );
  return (
    <aside className="e-side" aria-label="项目资源">
      <div className="e-row e-project">
        <FolderOpen size={17} />
        <select
          aria-label="切换项目"
          value={s.project}
          onChange={(e) => choose("project", { name: e.target.value })}
        >
          {s.projects.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
        <Button
          icon={FolderPlus}
          kind="ghost"
          aria-label="新建项目"
          title="新建项目"
          onClick={() => setModal("new_project")}
        />
        <Button icon={X} kind="ghost e-mobile-only" aria-label="关闭资源栏" onClick={() => c.setOpen(false)} />
      </div>
      <nav className="e-switch" aria-label="项目分区">
        {[
          ["files", "文件"],
          ["results", "结果"],
          ["chats", "对话"],
        ].map(([key, t]) => (
          <Button
            key={key}
            kind="ghost"
            aria-pressed={rail === key}
            onClick={() => {
              change(key);
              if (key === "files") c.go("signal");
            }}
          >
            {t}
          </Button>
        ))}
      </nav>
      {rail === "files" && (
        <>
          <div className="e-side-actions">
            <Button
              icon={Upload}
              kind="primary"
              onClick={c.useUpload}
              title={s.extensions.includes(".gz") ? lemonImportHint : undefined}
            >
              上传 EEG
            </Button>
            <Button icon={Folder} onClick={() => setModal("browse")}>
              浏览目录
            </Button>
          </div>
          <small className="e-side-label">示例记录</small>
          <div className="e-examples">
            {[
              ["TDBRAIN", "TDBRAIN"],
              ["PRED_CT", "PRED+CT"],
              ["continuous", "连续信号"],
            ].map(([name, text]) => (
              <Button
                kind="small"
                data-testid={"demo-" + name}
                key={name}
                onClick={() => choose("demo", { name })}
              >
                {text}
              </Button>
            ))}
          </div>
          <small className="e-side-label">项目记录 · {s.files.length}</small>
          {s.files.length > 5 && (
            <input
              className="e-search"
              aria-label="搜索项目记录"
              placeholder="按文件名或路径搜索"
              value={fileQuery}
              onChange={(e) => setFileQuery(e.target.value)}
            />
          )}
          <div className="e-tree">
            {files.slice(0, 100).map((f) => (
              <React.Fragment key={f.path}>
                {row(f)}
                {children.get(f.path)?.map((child) => row(child, true))}
              </React.Fragment>
            ))}
            {files.length > 100 && <small>显示前 100 条，可搜索其余记录</small>}
            {!files.length && <small>{fileQuery ? "没有匹配的记录" : "打开示例或导入第一条记录"}</small>}
          </div>
        </>
      )}
      {rail === "chats" && (
        <>
          <Button icon={Plus} onClick={() => setModal("new_chat")}>
            新建对话
          </Button>
          <div className="e-tree">
            {s.chats.map((chat) => (
              <button
                className="e-file"
                type="button"
                key={chat.id}
                aria-current={s.session === chat.id ? "true" : undefined}
                onClick={async () => {
                  const r = await act("chat", { id: chat.id });
                  if (r) c.enableDrawer("assistant");
                }}
              >
                <MessageSquare size={15} />
                <span>{chat.title}</span>
              </button>
            ))}
          </div>
        </>
      )}
      {rail === "results" && (
        <div className="e-tree">
          <small>最近结果 · {s.results.length}</small>
          {s.results.slice(0, 25).map((r) => (
            <button type="button" key={r.id} className="e-file" onClick={() => openResult(r.id)}>
              {r.pinned ? <Pin size={14} /> : <FileText size={14} />}
              <span>
                {r.title}
                <small>{baseName(r.source)}</small>
              </span>
            </button>
          ))}
        </div>
      )}
      {rail !== "results" && s.results.some((r) => r.pinned) && (
        <div className="e-pinned">
          <small className="e-side-label">固定的结果</small>
          {s.results
            .filter((r) => r.pinned)
            .slice(0, 6)
            .map((r) => (
              <button key={r.id} className="e-file" type="button" onClick={() => openResult(r.id)}>
                <Pin size={14} />
                <span>
                  {r.title}
                  <small>{baseName(r.source)}</small>
                </span>
              </button>
            ))}
        </div>
      )}
      <div className="e-side-foot">
        <Button icon={History} kind="ghost" onClick={() => c.enableDrawer("jobs")}>
          任务与审批
        </Button>
      </div>
    </aside>
  );
}
function RecordHead({ c }) {
  const r = recordOverview(c);
  return (
    <div className="e-record">
      <div className="e-record-name">
        <div className="e-row">
          <span className="e-badge">
            {r.error
              ? "待检查"
              : r.kind === "counts"
                ? "待标定"
                : r.kind === "windowed"
                  ? "已分窗"
                  : "连续信号"}
          </span>
          <h2 data-testid="active-source" title={r.path}>
            {r.name}
          </h2>
        </div>
        <div className="e-metadata">
          {[
            r.sfreq && fmt(r.sfreq) + " Hz",
            r.n_channels &&
              r.n_channels +
                (r.previewOnly
                  ? " EEG 通道（预览）"
                  : r.annotation_count != null
                    ? " 通道（完整记录）"
                    : " 通道"),
            r.n_windows && r.n_windows + " 窗",
            r.window_seconds && fmt(r.window_seconds, 6) + " s / 窗",
            r.duration_seconds && r.kind === "continuous" && fmt(r.duration_seconds) + " 秒",
            isEgi(r.path) && r.unit_assumed
              ? "校准待核对"
              : r.source_unit &&
                (c.record.source_unit ? "" : "读入 ") + r.source_unit + (r.unit_assumed ? "（假定）" : ""),
            sizeText(r.stamp?.[0]),
          ]
            .filter(Boolean)
            .map((x, i) => (
              <span key={i}>{x}</span>
            ))}
        </div>
      </div>
      <div className="e-row">
        {r.parent && (
          <Button icon={ArrowLeft} onClick={() => c.choose("file", { path: r.parent })}>
            返回原始
          </Button>
        )}
        {c.allowed("compare_eeg_quality") && (
          <Button icon={ClipboardCheck} onClick={() => c.run("compare_eeg_quality")}>
            处理前后质控
          </Button>
        )}
        {!r.error && r.kind !== "counts" && (
          <Button
            icon={Info}
            kind="ghost"
            onClick={() => {
              c.go("signal");
              c.tab("info");
            }}
          >
            记录信息
          </Button>
        )}
      </div>
    </div>
  );
}
function Welcome({ c }) {
  return (
    <div className="e-welcome">
      <div className="e-welcome-icon">
        <img src="/public/brainvela.svg" width="61" height="61" alt="" />
      </div>
      <h1>选择一条 EEG 记录</h1>
      <strong>读懂脑电，追溯证据。</strong>
      <p>导入连续信号进行预处理，或打开已分窗的 NPZ 查看波形、功率谱与连接。</p>
      <div className="e-row">
        <Button kind="primary" icon={Upload} onClick={c.useUpload}>
          上传记录
        </Button>
        <Button icon={FolderOpen} onClick={() => c.setModal("browse")}>
          从数据目录打开
        </Button>
      </div>
      <small>
        支持 {c.state.extensions.filter((ext) => ext !== ".gz").join(" · ")}　单文件上限 {props.upload_limit} MB
      </small>
      <small>BrainVision 与 EEGLAB 外部数据请同时选择配套文件，合计不超过 512 MB。</small>
      {c.state.extensions.includes(".gz") && <small>{lemonImportHint}</small>}
      {c.state.extensions.includes(".txt") && (
        <small>TXT 仅支持三列十进制计数的 *_still.txt（最大 32 MiB），可先预览再标定。</small>
      )}
      {c.state.extensions.includes(".raw") && <small>{egiImportHint}</small>}
      <div className="e-demo-list">
        {[
          ["TDBRAIN", "查看分窗波形", "6 通道 · 5 窗 · 250 Hz"],
          ["PRED_CT", "查看功率谱", "8 通道 · 10 窗 · 250 Hz"],
          ["continuous", "试用预处理", "10 通道 · 16 秒 · 250 Hz"],
        ].map(([name, label, info]) => (
          <button
            type="button"
            data-testid={"welcome-" + name}
            key={name}
            onClick={async () => {
              const reply = await c.act("demo", { name });
              if (reply) {
                c.go(name === "continuous" ? "pre" : "signal");
                if (name === "PRED_CT") c.tab("psd");
              }
            }}
          >
            <span className="e-badge">合成示例</span>
            <strong>
              {label} <ArrowRight size={15} />
            </strong>
            <small>{info}</small>
          </button>
        ))}
      </div>
    </div>
  );
}
function InputProblem({ c }) {
  return (
    <Panel title="记录暂不可分析">
      <Note warn>{c.record.error}</Note>
      {!c.record.output_sha256 && /[.](npz|npy|mat)$/i.test(c.currentTitle) && <InputSettings c={c} />}
      <Button icon={FolderOpen} onClick={() => c.setModal("browse")}>
        选择其他记录
      </Button>
    </Panel>
  );
}
function InputSettings({ c }) {
  const [rate, setRate] = useState(c.numeric.input_sfreq || "");
  const [unit, setUnit] = useState(c.numeric.mat_unit || "uV");
  const [channels, setChannels] = useState((c.numeric.input_channels || []).join(", "));
  return (
    <div className="e-stack">
      <div className="e-form-grid">
        <Field
          label="输入采样率 (Hz)"
          type="number"
          value={rate}
          onChange={setRate}
          placeholder="读取文件中的采样率"
        />
        <SelectField label="缺少单位时采用" value={unit} options={["uV", "mV", "V"]} onChange={setUnit} />
        <Field
          label="通道名（按数据顺序）"
          value={channels}
          onChange={setChannels}
          placeholder="F3, F4, C3, C4"
        />
      </div>
      <small>只用于连续数值输入。已声明单位的 NPZ 按文件记录读取。仅在明确采集信息时填写。</small>
      <div>
        <Button
          kind="primary"
          onClick={() =>
            c.act("configure", {
              params: {
                input_sfreq: rate ? Number(rate) : null,
                mat_unit: unit,
                input_channels: channels.trim() ? splitNames(channels) : null,
              },
            })
          }
        >
          应用输入设置
        </Button>
      </div>
    </div>
  );
}
function Browse({ c }) {
  const [dir, setDir] = useState(null),
    [q, query] = useState("");
  const read = (path, page = 0, search = "") =>
    c.act("browse", { path, page, query: search }, (r) => {
      setDir(r.directory);
      query(search);
    });
  useEffect(() => {
    read(c.folder);
  }, []);
  if (!dir) return <small>正在打开数据目录…</small>;
  return (
    <div className="e-stack">
      <small className="e-path">
        {c.state.data_root} / {dir.path}
      </small>
      {dir.items.some((x) => /\.tar\.gz$/i.test(x.name)) && <small>{lemonImportHint}</small>}
      {dir.items.some((x) => /\.raw$/i.test(x.name)) && <small>{egiImportHint}</small>}
      <div className="e-directory-search">
        <Button icon={ArrowLeft} disabled={!dir.parent} onClick={() => read(dir.parent)}>
          上一级
        </Button>
        <input
          className="e-search"
          value={q}
          placeholder="搜索当前目录"
          aria-label="搜索目录"
          onKeyDown={(e) => {
            if (e.key === "Enter") read(dir.path, 0, q);
          }}
          onChange={(e) => query(e.target.value)}
        />
        <Button icon={Search} onClick={() => read(dir.path, 0, q)}>
          搜索
        </Button>
      </div>
      <div className="e-tree">
        {dir.items.map((x) => (
          <button
            key={x.path}
            className="e-file"
            type="button"
            onClick={() => (x.directory ? read(x.path) : c.choose("open", { path: x.path }))}
          >
            {x.directory ? <Folder size={16} /> : <FileText size={16} />}
            <span>{x.name}</span>
            <small>{sizeText(x.bytes)}</small>
          </button>
        ))}
        {!dir.items.length && <small>目录中没有匹配的记录或子目录</small>}
      </div>
      <div className="e-row spread">
        <div className="e-row">
          <Button
            icon={ChevronLeft}
            aria-label="上一页"
            disabled={!dir.page}
            onClick={() => read(dir.path, dir.page - 1, dir.query)}
          />
          <small>
            {dir.page + 1} / {Math.max(1, Math.ceil(dir.total / 100))}
          </small>
          <Button
            icon={ChevronRight}
            aria-label="下一页"
            disabled={(dir.page + 1) * 100 >= dir.total}
            onClick={() => read(dir.path, dir.page + 1, dir.query)}
          />
        </div>
        <Button
          kind="primary"
          onClick={() => {
            c.setFolder(dir.path);
            c.setModal(null);
            c.go("batch");
          }}
        >
          用此目录批处理
        </Button>
      </div>
    </div>
  );
}
function ModalContent({ c, errors }) {
  const [name, setName] = useState("");
  const titles = {
    browse: "浏览数据目录",
    new_project: "新建项目",
    new_chat: "新建对话",
    qc: "快速质控设置",
    image: "查看原图",
    decline: "拒绝任务",
  };
  const kind = c.modal?.type || c.modal;
  const create = () => c.choose(kind, { name });
  return (
    <Overlay title={titles[kind]} wide={["image", "browse"].includes(kind)} close={() => c.setModal(null)}>
      {errors}
      {kind === "decline" ? (
        <div className="e-stack">
          <p>{c.modal.run.task}</p>
          <small>{c.modal.run.thread_id}</small>
          <p>拒绝后本次审批将终止，已经完成的步骤仍可查看。</p>
          <div className="e-row">
            <Button onClick={() => c.setModal(null)}>取消</Button>
            <Button
              kind="primary"
              onClick={() =>
                c.act("reject", { id: c.modal.run.thread_id, version: c.modal.run.updated_at }, () =>
                  c.setModal(null),
                )
              }
            >
              确认拒绝
            </Button>
          </div>
        </div>
      ) : kind === "browse" ? (
        <Browse c={c} />
      ) : kind === "qc" ? (
        <QcForm c={c} />
      ) : kind === "image" ? (
        <img className="e-full-image" src={c.modal.src} alt="分析图表" />
      ) : (
        <form
          className="e-stack"
          onSubmit={(e) => {
            e.preventDefault();
            create();
          }}
        >
          <Field label="名称" value={name} onChange={setName} maxLength={100} autoFocus />
          <Button kind="primary" disabled={!name.trim()} onClick={create}>
            创建
          </Button>
        </form>
      )}
    </Overlay>
  );
}
