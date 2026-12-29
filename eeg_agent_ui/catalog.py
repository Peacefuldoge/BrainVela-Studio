"""Explicit UI allowlist. Scientific defaults come from the installed Core."""

from __future__ import annotations

TITLES = {
    "inspect_eeg": "检查记录",
    "validate_eeg": "完整性校验",
    "assess_eeg_quality": "快速质控",
    "propose_preprocessing": "建议参数",
    "preprocess_eeg": "预处理",
    "compare_eeg_quality": "处理前后质控",
    "inspect_output_metadata": "处理参数与来源",
    "analyze_spectrum": "频谱统计",
    "transform_eeg": "信号变换",
    "compare_transforms": "变换对比",
    "analyze_connectivity": "功能连接",
    "extract_features": "提取特征",
    "visualize_eeg": "生成图表",
    "batch_preprocess": "批量预处理",
    "lookup_eeg_evidence": "证据检索",
    "compare_recordings": "记录对比",
    "view": "固定视图",
}

PLOT_GROUPS = {
    "信号": {"traces": "波形", "stacked_traces": "叠加波形"},
    "频谱": {"psd": "功率谱", "fft": "傅里叶谱", "spectrogram": "时频图"},
    "频带": {"bandpower": "频带功率", "bandpower_map": "脑地形图", "bandpower_time": "频带趋势"},
    "连接": {
        "fc_heatmap": "连接矩阵",
        "fc_circle": "连接圆图",
        "fc_network": "连接网络",
        "fc_strength": "节点强度",
        "fc_distribution": "连接分布",
    },
    "质控": {
        "rms": "均方根",
        "rms_time": "均方根趋势",
        "channel_qc": "通道质控",
        "qc_summary": "质控总览",
    },
}

NUMERIC_INPUTS = {"input_sfreq", "input_channels", "mat_unit"}
CONTINUOUS = {"preprocess_eeg", "propose_preprocessing"}
WINDOWED = {"visualize_eeg", "analyze_connectivity", "extract_features", "analyze_spectrum"}
APPROVAL = {"batch_preprocess", "preprocess_eeg"}


def defaults(session):
    """Expand defaults including default factories, without a file or an LLM."""
    result = {}
    for name, spec in session.tools.registry.items():
        if name not in TITLES or name == "compare_transforms":
            continue
        if name == "batch_preprocess":
            args = {"source_dir": "."}
        elif name == "lookup_eeg_evidence":
            args = {"query": "example"}
        else:
            args = {"source": "sample.npz"}
        result[name] = spec.args.model_validate(args).model_dump(mode="json", exclude=set(args))
    return result


def available(session, record):
    tools = {"batch_preprocess"}
    if session.rag_enabled:
        tools.add("lookup_eeg_evidence")
    if record and not record.get("error") and record.get("kind") == "counts":
        tools.add("transform_eeg")
    elif record and not record.get("error"):
        tools.update({"inspect_eeg", "validate_eeg", "assess_eeg_quality", "transform_eeg"})
        if record["kind"] == "continuous":
            tools.update(CONTINUOUS)
        if record["kind"] == "windowed":
            tools.update(WINDOWED)
            if record["n_channels"] < 2:
                tools.discard("analyze_connectivity")
            if record["metadata"]:
                tools.add("inspect_output_metadata")
                if record["paired"]:
                    tools.add("compare_eeg_quality")
    return sorted(tools.intersection(session.tools.registry))
