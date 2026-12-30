"""Human-readable, offline report content. Every source string is untrusted text."""

import json
from html import escape

HEAD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BrainVela Studio · EEG 研究报告</title>
<style>
body{font:15px/1.65 system-ui,sans-serif;color:#14324b;background:#f6f9fc;max-width:1040px;
margin:36px auto;padding:0 18px;overflow-wrap:anywhere}
h1,h2,h3{line-height:1.3}h2{font-size:21px}h3{font-size:16px}small{color:#45657a}
pre{white-space:pre-wrap;font-size:12px;overflow-wrap:anywhere}
section{border:1px solid #d5e3e9;background:white;padding:22px;border-radius:14px;margin:22px 0}
table{width:100%;border-collapse:collapse;margin-bottom:20px}
td,th{padding:6px 10px;text-align:left;border-bottom:1px solid #e2e9ef}
th{background:#edf5f9}a{color:#00675f;margin-right:1em}
img{display:block;width:100%;height:auto;margin:20px 0}
summary{cursor:pointer;font-weight:600}details{margin:14px 0}
aside{background:#fef6dc;padding:8px 12px}article{border-left:3px solid #1b8f82;padding-left:12px}
@media print{body{background:white}section{padding:0;border:0}img,table,article{break-inside:avoid}}
</style></head><body>
<h1>BrainVela Studio · EEG 研究报告</h1>
<p>结果用于描述和科研复核。图表可能仅覆盖抽样窗口。请核对单位、来源、通道及分析参数。</p>
<aside>报告可能包含本地路径与记录标识。共享前请先复核并脱敏。</aside>"""

FIELDS = {
    "sfreq": "采样率 (Hz)",
    "source_unit": "输入单位",
    "unit_assumed": "单位是否假定",
    "window_seconds": "实际窗长 (s)",
    "shape": "数据形状",
    "n_windows": "窗口数",
    "n_channels": "通道数",
    "n_features": "特征数",
    "n_windows_sampled": "抽样窗数",
    "n_observations": "观测数",
    "peak_psd_frequency_hz": "峰值频率 (Hz)",
    "status": "检查状态",
    "cache_hit": "缓存命中",
    "qc_comparison_status": "配对状态",
    "qc_paired_windows": "匹配窗口",
    "paired_windows": "匹配窗口",
    "method": "方法",
    "channel": "通道",
    "detrend": "去趋势方式",
    "n_samples": "片段点数",
    "start_sec": "起点 (s)",
    "duration_sec": "实际时长 (s)",
    "completed": "完成",
    "failed": "失败",
    "pending": "待处理",
    "requires_review": "需复核",
    "n_skipped": "跳过",
    "common_channels": "共同实测通道",
    "error": "错误",
    "reason": "原因",
    "query": "检索问题",
    "hit_count": "命中条数",
    "flagged_channels": "标记通道",
    "scientific_warnings": "分析提示",
    "warnings": "适用限制",
}
SETTINGS = {
    "target_sfreq": "目标采样率 (Hz)",
    "window_seconds": "请求窗长 (s)",
    "stride_seconds": "请求步长 (s)",
    "bandpass_low": "带通下限 (Hz)",
    "bandpass_high": "带通上限 (Hz)",
    "notch_freqs": "陷波 (Hz)",
    "use_ica": "ICA",
    "ica_mode": "ICA 模式",
    "min_keep_fraction": "最低保留比例",
    "input_sfreq": "指定输入采样率 (Hz)",
    "method": "方法",
    "bands": "频带 (Hz)",
    "max_windows": "抽样上限",
    "max_raw_seconds": "秒数上限",
    "flat_uv": "平坦阈值 (µV)",
    "high_amplitude_uv": "高幅阈值 (µV)",
    "line_ratio_limit": "工频比值上限",
    "channel": "显示通道",
    "gain": "显示增益",
    "zoom": "时间缩放",
    "band": "频带",
    "db": "分贝显示",
    "metric": "趋势指标",
    "plots": "请求图种",
    "recursive": "包含子目录",
    "max_files": "文件数上限",
    "mode": "检索方式",
    "top_k": "命中上限",
}


def text(value):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, (dict, list)):
        return escape(json.dumps(value, ensure_ascii=False))
    return escape(str(value))


def table(headers, rows):
    body = "".join("<tr>" + "".join(f"<td>{text(v)}</td>" for v in row) + "</tr>" for row in rows)
    if not body:
        return ""
    labels = "".join(f"<th>{text(h)}</th>" for h in headers)
    return f"<table><thead><tr>{labels}</tr></thead><tbody>{body}</tbody></table>"


def transform_delta(data):
    def heading(key, side):
        r = data[side]
        if r["kind"] == "counts":
            start = f"第 {r['start_sample']+1} 点"
        else:
            window = f"第 {r['window']+1} 窗 · " if r["kind"] == "windowed" else ""
            start = f"{window}{r['start_sample']/r['sfreq']:.6g} s"
        return f"{key} · {r['method'].upper()} · {r['channel']} · {start}"

    rows = [(r["label"], r["left"], r["right"], r["delta"]) for r in data["metrics"]]
    warnings = "".join(f"<aside>{text(w)}</aside>" for w in data["warnings"])
    return "<h2>变换对比</h2>" + warnings + table(
        ["指标", heading("A", "left"), heading("B", "right"), "B − A"], rows
    )


def summary(row):
    data = row["result"]
    params = row["parameters"]
    info = []
    if row.get("tool") == "compare_transforms" and "metrics" in data:
        info.append(transform_delta(data))
    if row.get("tool") == "transform_eeg" and "summary" in data:
        info.append("<aside>含分析片段和完整系数，分享前请先核对数据授权。</aside>")
        if data.get("kind") == "counts":
            info.append(f"<p>未标定计数 · 起始采样点 {int(data['start_sample'])+1}</p>")
        if data.get("kind") == "windowed":
            info.append(f"<p>第 {int(data['window'])+1} 窗，时间相对于该窗起点。</p>")
        info.append(table(["变换指标", "结果"], list(data["summary"].items())))
    if row.get("related_id"):
        info.append(f"<p>关联分析结果 #{int(row['related_id'])}</p>")
    items = [
        (label, data[key]) for key, label in FIELDS.items() if key in data and data[key] is not None
    ]
    info.append(table(["结果", "记录值"], items))
    if data.get("citations"):
        info.append("<h3>引用片段</h3>")
        for hit in data["citations"]:
            ref = " · ".join(
                text(hit[k])
                for k in ("source", "year", "section", "doi", "document_id", "chunk_id")
                if hit.get(k)
            )
            info.append(
                f"<article><b>[{text(hit.get('id'))}] {text(hit.get('title'))}</b>"
                f"<br><small>{ref}</small><p>{text(hit.get('snippet'))}</p></article>"
            )
    if row.get("tool") == "assess_eeg_quality":
        info.append(
            table(
                ["通道", "平坦窗比例", "高幅窗比例", "标记"],
                (
                    (
                        ch.get("name"),
                        ch.get("flat_window_fraction"),
                        ch.get("excessive_amplitude_window_fraction"),
                        ch.get("issues"),
                    )
                    for ch in data.get("channels", [])
                ),
            )
        )
    if data.get("mean_bandpower_uv2"):
        info.append(table(["频带", "平均功率 (µV²)"], data["mean_bandpower_uv2"].items()))
    if data.get("metrics_by_band"):
        info.append(
            table(
                ["频带", "绝对连接均值", "最大绝对值"],
                (
                    (band, m.get("mean_absolute_connectivity"), m.get("max_absolute_connectivity"))
                    for band, m in data["metrics_by_band"].items()
                ),
            )
        )
    if data.get("summary_by_feature"):
        info.append(
            table(
                ["特征", "均值", "标准差", "缺失数"],
                (
                    (name, m.get("mean"), m.get("std"), m.get("invalid_count"))
                    for name, m in data["summary_by_feature"].items()
                ),
            )
        )
    if data.get("pairs"):
        info.append(
            table(
                ["记录对", "PSD JS (bit)", "FC 平均绝对差", "说明"],
                (
                    (
                        f"{p['left'] + 1} ↔ {p['right'] + 1}",
                        p.get("psd_js"),
                        p.get("fc_mae"),
                        p.get("reasons"),
                    )
                    for p in data["pairs"]
                ),
            )
        )
    entries = {**params, **(params.get("preprocessing") or {})}
    settings = [
        (label, entries[key]) for key, label in SETTINGS.items() if entries.get(key) is not None
    ]
    info.append(table(["本次参数", "设置值"], settings))
    return "".join(info)
