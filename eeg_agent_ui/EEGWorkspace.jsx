import React, { useState } from "react";

export default function EEGWorkspace() {
  const [section, select] = useState("项目");
  const [project, browse] = useState(null);
  const [tools, toggle] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const chosen = project || props.project;
  async function run(op, value = "") {
    setBusy(true);
    setError("");
    try {
      const reply = await callAction({ name: "workspace", payload: { op, value: String(value), session: props.session, source: props.source } });
      if (reply && reply.success === false) setError("操作未完成，请重试。");
    } catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }
  function action(label, op, value, active = false) {
    return <button key={op + ":" + value} disabled={busy} aria-current={active || undefined} onClick={() => run(op, value)}>{label}</button>;
  }
  return <div className="eeg-shell" data-tools={tools}>
    <style>{`
      .eeg-shell {color:inherit;font:inherit;--edge:hsl(var(--border));--surface:hsl(var(--background));--soft:hsl(var(--muted));}
      .eeg-shell aside,.eeg-shell nav {background:var(--surface);padding:14px;overflow:auto}
      .eeg-shell h2 {font-size:15px;font-weight:650;margin:4px 0 14px}
      .eeg-shell h3 {font-size:12px;opacity:.72;margin:16px 0 5px}
      .eeg-shell button,.eeg-shell select {font:inherit;font-size:14px;text-align:left;width:100%;padding:6px 8px;border-radius:5px;overflow-wrap:anywhere}
      .eeg-shell select {background:var(--soft);color:inherit}
      .eeg-shell button:hover,.eeg-shell button[aria-current=true] {background:var(--soft)}
      .eeg-shell button:disabled {opacity:.5}
      .eeg-shell nav {display:flex;gap:3px;padding:6px}
      .eeg-shell p {font-size:13px;overflow-wrap:anywhere}
      @media(min-width:1000px) {
        body:has(.eeg-shell) #root {margin-left:252px;margin-right:206px}
        body:has(.eeg-shell[data-tools=false]) #root {margin-right:0}
        .eeg-shell nav,.eeg-shell aside {position:fixed;top:0;bottom:0;z-index:15}
        .eeg-shell nav {left:0;width:56px;display:block;border-right:1px solid var(--edge)}
        .eeg-shell nav button {text-align:center;padding:12px 0;font-size:13px}
        .eeg-tree {left:56px;width:196px;border-right:1px solid var(--edge)}
        .eeg-tools {right:0;width:206px;border-left:1px solid var(--edge)}
      }
      @media(max-width:999px) {
        .eeg-shell {border:1px solid var(--edge);border-radius:8px}
        .eeg-shell nav {border-bottom:1px solid var(--edge)}
        .eeg-shell aside {max-height:260px}
      }`}</style>
    <nav aria-label="工作区导航">{["项目","文件","结果"].map(name =>
      <button key={name} aria-current={section === name} onClick={() => select(name)}>{name}</button>)}
      <button aria-expanded={tools} onClick={() => toggle(!tools)}>工具</button>
    </nav>
    <aside className="eeg-tree"><h2>{section}</h2>
      {section === "项目" && <>
        <select aria-label="浏览项目" value={chosen} onChange={e => browse(e.target.value)}>{props.projects.map(name => <option key={name}>{name}</option>)}</select>
        {action("＋ 新建项目", "new_project")}
        <h3>项目对话</h3>
        {props.chats.filter(chat => chat[1] === chosen).map(([id, group, title]) => action(title, "open_chat", id, id === props.session))}
        {action("＋ 新建对话", "new_chat", chosen)}
      </>}
      {section === "文件" && <><h3>{props.project}</h3>{action("＋ 上传 EEG", "upload")}
        {props.files.map(([path,name]) => action(name,"file",path,path === props.source))}
        {!props.files.length && <p>项目中还没有文件</p>}</>}
      {section === "结果" && <><h3>{props.project}</h3>{props.results.map(([id,title]) => action(title,"result",id))}
        {!props.results.length && <p>尚无分析结果</p>}</>}
    </aside>
    {tools && <aside className="eeg-tools"><h2>记录与工具</h2><h3>当前记录</h3><p>{props.filename || "尚未选择文件"}</p>
      {props.source ? <><h3>处理</h3>{action("检查记录","inspect")}{action("运行预处理","preprocess")}
        {props.plots.length > 0 && <h3>可视化</h3>}{props.plots.map(([kind,label]) => action(label,"plot",kind))}</> :
        action("上传 EEG","upload")}
      <h3>知识库</h3>
      {action(props.rag_enabled ? "检索文献/规范" : "检索文献/规范（未启用）", "rag_search")}
    </aside>}
    <p>{props.project} / {props.title}</p>{error && <p role="alert">{error}</p>}
  </div>;
}
