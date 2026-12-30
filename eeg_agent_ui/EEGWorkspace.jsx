import React, { useState, useEffect, useRef, useMemo } from "react";
import {
  Activity,
  Waves,
  SlidersHorizontal,
  BarChart3,
  Images,
  Columns2,
  Layers,
  Folder,
  FolderOpen,
  FolderPlus,
  FileText,
  Upload,
  ArrowLeft,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  BookOpen,
  MessageSquare,
  Plus,
  PanelLeft,
  X,
  RefreshCw,
  Play,
  Pin,
  Download,
  Search,
  Settings2,
  Info,
  History,
  ClipboardCheck,
  Check,
  ListChecks,
  Maximize2,
  Minimize2,
  ExternalLink,
  Send,
  FileDown,
  Sparkles,
  RotateCcw,
  ZoomIn,
  ZoomOut,
  ScanLine,
  CircleAlert,
  Bot,
  FileCheck2,
  Network,
} from "lucide-react";

/* COMPONENTS */

export default function EEGWorkspace() {
  const [state, setState] = useState(props.initial);
  const [page, setPage] = useState("signal"),
    [rail, setRail] = useState("files");
  const [open, setOpen] = useState(() => window.innerWidth > 940);
  // Chainlit remounts the custom element on some native chat messages.
  // Preserve only the presentation mode within this browser tab and transport.
  const nativeKey = "eeg-native-" + props.transport;
  const [native, setNative] = useState(() => sessionStorage.getItem(nativeKey) === "1"),
    [drawer, setDrawer] = useState("");
  function switchMode(showNative) {
    if (showNative) sessionStorage.setItem(nativeKey, "1");
    else sessionStorage.removeItem(nativeKey);
    setNative(showNative);
    if (!showNative) act("sync", { reload: true });
  }
  const [modal, setModal] = useState(null),
    [alert, setAlert] = useState("");
  const [busy, setBusy] = useState(""),
    [live, setLive] = useState(null);
  const busyRef = useRef(null),
    rootRef = useRef(null),
    autoPreview = useRef(null);
  const [switching, setSwitching] = useState(false);
  const [view, setView] = useState(defaultView),
    [signal, setSignal] = useState(null);
  const [detail, setDetail] = useState(null),
    [qc, setQc] = useState(null);
  const [transform, setTransform] = useState(null);
  const [review, setReview] = useState(null),
    [draft, setDraft] = useState({});
  const [fileQuery, setFileQuery] = useState(""),
    [selected, setSelected] = useState([]);
  const [assistText, setAssistText] = useState(""),
    [evidence, setEvidence] = useState(null);
  const [related, setRelated] = useState(null);
  const [folder, setFolder] = useState("."),
    [fit, setFit] = useState(false);
  const scroll = useRef(null),
    uploadField = useRef(null);
  const record = state.record,
    allowed = (tool) => state.enabled.includes(tool);
  const isReady = record?.kind === "windowed" && !record.error;
  const numeric = record?.settings || {};
  const defaults = state.defaults;
  const preDefaults = { ...defaults.preprocess_eeg, ...numeric };
  const pre = { ...preDefaults, ...draft };
  const currentTitle = baseName(state.source);
  const hasTask = state.runs.some((r) => r.status === "awaiting_approval");
  function closeSmall() {
    if (window.innerWidth < 941) setOpen(false);
  }
  function go(next) {
    setPage(next);
    setAlert("");
    closeSmall();
    setFit(false);
    if (scroll.current) scroll.current.scrollTop = 0;
  }
  function change(key) {
    setRail(key);
    setOpen(true);
    if (key === "results") go("results");
  }
  function enableDrawer(which) {
    closeSmall();
    setDrawer(which);
    setAlert("");
  }
  function research(row) {
    setRelated(row);
    setEvidence(null);
    enableDrawer("rag");
  }
  function message(error) {
    return (error?.message || String(error)).replace(/^Error: /, "");
  }
  function applySignal(data, settings) {
    setSignal(data);
    const names = data.selected_channels;
    setView((old) => {
      let next = { ...old, ...settings, window: data.window, channels: names };
      if (!names.includes(next.channel)) next.channel = names[0];
      if (!data.bands.some((b) => b.name === next.band)) next.band = data.bands[0]?.name || "";
      return next;
    });
  }
  function applyState(next) {
    const changed = next.ctx !== state.ctx;
    if (changed) {
      autoPreview.current = null;
      setSignal(null);
      setTransform(null);
      setDetail(null);
      setQc(null);
      setView(defaultView());
      setDraft({});
      setReview(null);
      setAlert("");
      setFit(false);
      setFileQuery("");
      setRelated(null);
      setEvidence(null);
      if (next.session !== state.session) {
        setDrawer("");
        setSelected([]);
        setAssistText("");
        setEvidence(null);
        setRail("files");
        setFolder(".");
      }
      setPage("signal");
      closeSmall();
      if (scroll.current) scroll.current.scrollTop = 0;
    }
    setState(next);
  }
  async function act(op, values = {}, done = null) {
    // A first preview can still be in progress when a user makes a choice.
    if (busyRef.current?.op === "signal" && op !== "signal") await busyRef.current.ready;
    if (busyRef.current) {
      setAlert("操作仍在执行，可从任务栏查看进度。请在完成后重试。");
      return;
    }
    let release;
    busyRef.current = {
      op,
      ready: new Promise((resolve) => {
        release = resolve;
      }),
    };
    setSwitching(
      ["file", "demo", "open", "upload", "configure", "project", "new_project", "chat", "new_chat"].includes(
        op,
      ),
    );
    setAlert("");
    setLive(null);
    setBusy(state.titles[values.tool] || opName[op] || "正在读取");
    let poll = null,
      active = true;
    const pollLive = async () => {
      if (!active) return;
      try {
        const x = await api({ op: "live", ctx: state.ctx });
        if (active && x.title) setLive(x);
      } catch {}
      if (active) poll = setTimeout(pollLive, 600);
    };
    if (["ask", "confirm", "resume", "edit", "run"].includes(op)) poll = setTimeout(pollLive, 500);
    try {
      if (op === "upload") {
        const uploads = [];
        for (const file of values.files) {
          const item = await apiClient.uploadFile(
            file,
            (percent) => setBusy("上传 " + file.name + " · " + Math.round(percent) + "%"),
            props.transport,
          ).promise;
          uploads.push(item.id);
        }
        values = { uploads };
      }
      const reply = await api({ op, ctx: state.ctx, ...values });
      if (reply.state) applyState(reply.state);
      if (reply.error) throw Error(reply.error);
      if (reply.signal && op !== "signal") applySignal(reply.signal, reply.view || {});
      if (reply.review) {
        setReview(reply.review);
        setDrawer("");
        setModal(null);
      }
      if (reply.file) downloadFile(reply.file);
      if (done) done(reply);
      return reply;
    } catch (error) {
      if (op === "confirm") setReview(null);
      setAlert(message(error));
    } finally {
      active = false;
      clearTimeout(poll);
      setBusy("");
      setLive(null);
      setSwitching(false);
      busyRef.current = null;
      release();
    }
  }
  function run(tool, params = {}, done = showDetail) {
    return act("run", { tool, params }, (r) => done(r.detail));
  }
  function showDetail(value) {
    if (!value) return;
    setDetail(value);
    setDrawer("");
    setModal(null);
    go("detail");
  }
  function openResult(id) {
    act("result", { id }, (r) => {
      setDrawer("");
      setModal(null);
      if (r.view) go("signal");
      else showDetail(r.detail);
    });
  }
  function choose(op, values) {
    act(op, values, () => {
      setModal(null);
      setDrawer("");
      go("signal");
    });
  }
  function readSignal(changes = {}) {
    const v = { ...view, ...changes };
    return act(
      "signal",
      { window: v.window, channels: v.channels, max_windows: v.max_windows, zoom: v.zoom, offset: v.offset },
      (r) => applySignal(r.signal, changes),
    );
  }
  function tab(t) {
    setView((v) => ({ ...v, tab: t }));
    if (t === "qc" && !qc) run("assess_eeg_quality", {}, setQc);
  }
  function confirm() {
    const current = review;
    setReview(null);
    act("confirm", { ticket: current.ticket }, (r) => {
      if (r.detail) showDetail(r.detail);
      else if (!r.review) enableDrawer("assistant");
    });
  }
  function onUpload(e) {
    const list = Array.from(e.target.files);
    e.target.value = "";
    if (!list.length) return;
    if (
      list.some((f) => f.size > props.upload_limit * 1024 * 1024) ||
      list.reduce((a, f) => a + f.size, 0) > 512 * 1024 ** 2
    ) {
      setAlert("上传超过限制。可将记录放入数据根目录，再选择“浏览目录”。");
      return;
    }
    choose("upload", { files: list });
  }
  function useUpload() {
    if (!props.upload_enabled) {
      setAlert("当前 Chainlit 禁用了上传，请使用数据目录。");
      return;
    }
    uploadField.current?.click();
  }
  function askAbout(text) {
    setAssistText(text);
    enableDrawer("assistant");
  }
  useEffect(() => {
    const narrow = window.matchMedia("(max-width: 940px)");
    const sync = () => setOpen(!narrow.matches);
    narrow.addEventListener("change", sync);
    return () => narrow.removeEventListener("change", sync);
  }, []);
  useEffect(() => {
    if (
      record?.can_preview &&
      !record.error &&
      !signal &&
      !native &&
      !busy &&
      !drawer &&
      !modal &&
      !review &&
      ["signal", "pre"].includes(page) &&
      autoPreview.current !== state.ctx
    ) {
      autoPreview.current = state.ctx;
      readSignal();
    }
  }, [state.ctx, native, busy, page, drawer, modal, review]);
  useEffect(() => {
    const close = (e) => {
      if (e.key === "Escape" && !modal && !drawer && !review) {
        setFit(false);
        closeSmall();
      }
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [modal, drawer, review]);
  useEffect(() => {
    if (native) return;
    const parent = rootRef.current;
    const stop = (event) => {
      if (event.key === "Tab" && parent) {
        const scope = parent.querySelector(".e-mobile-only")?.getClientRects().length
          ? parent.querySelector(".e-side")
          : parent;
        const nodes = Array.from(
          scope.querySelectorAll(
            "button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea,summary,a,[tabindex='0']",
          ),
        ).filter((n) => n.getClientRects().length);
        if (parent.querySelector("dialog[open]") || !nodes.length) return;
        if (!scope.contains(document.activeElement)) {
          event.preventDefault();
          nodes[event.shiftKey ? nodes.length - 1 : 0].focus();
          return;
        }
        if (event.shiftKey && document.activeElement === nodes[0]) {
          event.preventDefault();
          nodes[nodes.length - 1].focus();
        }
        if (!event.shiftKey && document.activeElement === nodes[nodes.length - 1]) {
          event.preventDefault();
          nodes[0].focus();
        }
      }
    };
    document.addEventListener("keydown", stop);
    return () => document.removeEventListener("keydown", stop);
  }, [native]);
  if (native)
    return (
      <button
        type="button"
        style={{
          position: "fixed",
          right: 18,
          top: 60,
          zIndex: 100,
          background: "#075f58",
          color: "#fff",
          padding: "9px 14px",
          borderRadius: 8,
        }}
        onClick={() => switchMode(false)}
      >
        返回 BrainVela 工作台
      </button>
    );
  const ctx = {
    state,
    record,
    pre,
    preDefaults,
    draft,
    setDraft,
    numeric,
    defaults,
    allowed,
    isReady,
    view,
    setView,
    signal,
    transform,
    setTransform,
    readSignal,
    tab,
    act,
    run,
    go,
    choose,
    change,
    setModal,
    askAbout,
    showDetail,
    openResult,
    detail,
    review,
    setReview,
    confirm,
    modal,
    setAlert,
    alert,
    enableDrawer,
    drawer,
    setDrawer,
    live,
    busy,
    qc,
    setQc,
    selected,
    setSelected,
    assistText,
    setAssistText,
    evidence,
    setEvidence,
    folder,
    setFolder,
    currentTitle,
    useUpload,
    fit,
    setFit,
    open,
    setOpen,
    rail,
    setRail,
    fileQuery,
    setFileQuery,
    research,
    related,
  };
  const errors = alert && (
    <div role="alert" className="e-error">
      <CircleAlert size={16} />
      <span>{alert}</span>
      <Button icon={X} aria-label="忽略提示" kind="ghost" onClick={() => setAlert("")} />
    </div>
  );
  return (
    <div
      ref={rootRef}
      className={"eeg-app" + (open ? " expanded" : "") + (fit ? " focus" : "")}
      data-testid="workbench"
      aria-busy={!!busy}
    >
      <style>{/* STYLES */}</style>
      <input
        type="file"
        hidden
        multiple
        ref={uploadField}
        accept={[...state.extensions, ".eeg", ".vmrk", ".fdt"].join(",")}
        onChange={onUpload}
      />
      <header className="e-top">
        <div className="e-row e-brand">
          <Button
            kind="ghost"
            icon={PanelLeft}
            aria-label="切换资源栏"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          />
          <span className="e-logo">
            <img alt="" width="31" height="31" src="/public/brainvela.svg" />
          </span>
          <b>BrainVela<span className="e-brand-studio"> Studio</span></b>
        </div>
        <div className="e-row e-crumb">
          <span>工作台</span>
          <ChevronRight size={14} />
          <strong>{state.project}</strong>
        </div>
        <div className="e-row e-top-tools">
          <Button
            icon={RefreshCw}
            kind="ghost"
            aria-label="刷新工作区"
            title="刷新工作区"
            onClick={() => act("sync", { reload: true })}
          />
          <Button
            icon={BookOpen}
            kind="ghost"
            onClick={() => {
              setRelated(null);
              enableDrawer("rag");
            }}
          >
            知识库
          </Button>
          <Button icon={Bot} kind="tint" onClick={() => enableDrawer("assistant")}>
            助手
          </Button>
          <Button
            icon={ExternalLink}
            kind="ghost e-native"
            title="切换到原生聊天与命令"
            aria-label="原生聊天"
            disabled={!!busy}
            onClick={() => switchMode(true)}
          />
        </div>
      </header>
      <div className="e-body">
        {open && (
          <>
            <button type="button" className="e-mask" onClick={() => setOpen(false)} aria-label="收起资源栏" />
            <Resources c={ctx} />
          </>
        )}
        <div className="e-stage">
          <nav className="e-nav" aria-label="分析分区">
            {sections.map(([key, title, icon]) => (
              <Button key={key} icon={icon} kind="nav" aria-pressed={page === key} onClick={() => go(key)}>
                {title}
              </Button>
            ))}
          </nav>
          <main ref={scroll} className={"e-content" + (switching ? " e-switching" : "")} aria-busy={switching}>
            {errors}
            {page !== "results" && page !== "detail" && page !== "batch" && page !== "compare" && record && (
              <RecordHead c={ctx} />
            )}
            {page === "results" ? (
              <Results c={ctx} />
            ) : page === "detail" && detail ? (
              <ResultDetail c={ctx} />
            ) : page === "batch" ? (
              <Batch c={ctx} />
            ) : page === "compare" ? (
              <Compare c={ctx} />
            ) : !record ? (
              <Welcome c={ctx} />
            ) : record.error ? (
              <InputProblem c={ctx} />
            ) : page === "transforms" ? (
              <TransformDesk key={state.ctx} c={ctx} />
            ) : record.kind === "counts" ? (
              <CountPreview key={state.ctx} c={ctx} />
            ) : page === "pre" ? (
              <Preprocess c={ctx} />
            ) : page === "features" ? (
              <Features c={ctx} />
            ) : page === "gallery" ? (
              <Gallery c={ctx} />
            ) : (
              <SignalDesk c={ctx} />
            )}
          </main>
        </div>
      </div>
      <footer className="e-bottom">
        <Button kind="ghost" icon={ListChecks} onClick={() => enableDrawer("jobs")}>
          任务{hasTask ? " · 待审批" : ""}
        </Button>
        <div className="e-row e-progress" role="status">
          <span className={busy ? "e-spin" : "e-dot"} />
          {busy ? live?.title || busy : "就绪"}
          {live?.progress && (
            <span>
              {live.progress.completed ?? live.progress.index} / {live.progress.total} ·{" "}
              {baseName(live.progress.file)}
            </span>
          )}
        </div>
        <span className="e-footnote">本地工作区　·　仅供科研</span>
      </footer>
      {modal && <ModalContent c={ctx} errors={errors} />}
      {drawer && <Drawer c={ctx} errors={errors} />}
      {review && <Confirmation c={ctx} errors={errors} />}
    </div>
  );
}
