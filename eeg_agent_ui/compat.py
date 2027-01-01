"""Centralized compatibility boundary between optional UI and BrainVela Core.

UI may be upgraded independently as long as the installed core is compatible.
"""

from __future__ import annotations


def check_core():
    try:
        from eeg_agent import STRATEGIES, SUPPORTED_RAW, EEGSession
        from eeg_agent import __version__ as core_version
    except ImportError as exc:
        raise RuntimeError("Missing BrainVela Core: install brainvela-core[agent] first.") from exc
    major_minor = tuple(int(x) for x in core_version.split(".")[:2])
    if major_minor not in {(0, 4), (0, 5), (0, 6)}:
        raise RuntimeError(
            f"BrainVela Studio 0.6.x requires Core 0.6.x for Web or a compatible 0.4–0.5 CLI; found {core_version}"
        )
    return EEGSession, STRATEGIES, SUPPORTED_RAW


# Lazy bindings are not needed here: core imports no UI or model until used.
EEGSession, STRATEGIES, SUPPORTED_RAW = check_core()


def check_web_core():
    """The CLI still works with the earlier 0.4 API. The Web tools need the new contracts."""
    check_core()
    # Core probes this entry point before reusing an existing web environment.
    try:
        from eeg_agent_ui.message_markup import markup  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("工作台缺少 Markdown 依赖，请重新安装 brainvela-studio[web]。") from exc
    try:
        from inspect import signature

        from eeg_agent import batch, egi, lemon, mat, preview, quality_reports, science
        from eeg_agent.persistence import SessionStore
        from eeg_agent.schema import QcArgs
        from eeg_agent.transform_catalog import transform_catalog
        from eeg_agent.transform_compare import compare_transforms
        from eeg_agent.transforms import run_transform, transform_info

        if (
            not all(
                callable(entry)
                for entry in (
                    preview.inspect_numeric,
                    transform_catalog,
                    compare_transforms,
                    transform_info,
                    run_transform,
                    egi.check_egi,
                    lemon.unpack_lemon,
                    mat.matrix_header,
                    preview.signal_preview,
                    preview.compare_recordings,
                    batch.batch_outcome,
                    batch.preview_batch,
                    batch.preprocess_dataset,
                    science.effective_window,
                    EEGSession.select_output,
                    SessionStore.run_is_active,
                    quality_reports.read_verified_reports,
                )
            )
            or "input_sfreq" not in QcArgs.model_fields
            or "input_proof" not in signature(EEGSession.resume_run).parameters
            or "zoom" not in signature(preview.signal_preview).parameters
        ):
            raise AttributeError("incomplete workbench API")
    except (ImportError, AttributeError) as exc:
        raise RuntimeError(
            "当前 BrainVela Core 缺少工作台接口，请在同一环境安装配套的 BrainVela-Core 工作区版本。"
        ) from exc
