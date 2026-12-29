"""Validate reproducible view settings and draw a static copy for offline reports."""

from __future__ import annotations

from io import BytesIO
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LABELS = {"wave": "波形", "psd": "功率谱", "fc": "连接矩阵", "map": "脑地形图", "trend": "窗口趋势"}


class View(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    tab: Literal["wave", "psd", "fc", "map", "trend"]
    window: int = Field(ge=0)
    channels: list[str] = Field(min_length=1, max_length=32)
    channel: str
    gain: float = 1
    # Views saved before per-channel centering must keep their original zero.
    wave_scale: Literal["channel", "common", "raw"] = "raw"
    band: str = ""
    relative: bool = False
    zoom: int = 1
    offset: float = Field(default=0, ge=0, le=1)
    max_windows: int = Field(default=32, ge=1, le=128)
    edge: list[str] | None = None
    fc_pair: list[str] | None = None
    scale: Literal["auto", "fixed"] = "auto"
    threshold: float = Field(default=0, ge=0, le=1)
    metric: str = "rms_uv"
    full: bool = False
    db: bool = False

    def checked(self, signal):
        bands = [b["name"] for b in signal["bands"]]
        if (
            self.channel not in signal["selected_channels"]
            or self.gain not in [0.25, 0.5, 1, 1.5, 2, 4]
            or self.zoom not in [1, 2, 4, 8]
        ):
            raise ValueError("请选择有效通道、增益和缩放比例")
        if self.band and self.band not in bands:
            raise ValueError("当前窗口没有所选频带")
        if self.tab == "map" and (not signal.get("positions_xy") or not bands):
            raise ValueError("缺少可靠坐标或功率读数，无法固定地形图")
        if self.tab == "trend" and signal["kind"] != "windowed":
            raise ValueError("连续数据没有逐窗趋势")
        if self.tab == "fc" and len(signal["channels"]) < 2:
            raise ValueError("至少需要两个通道才能固定连接矩阵")
        if self.metric not in ["rms_uv", "power_uv2", *bands]:
            raise ValueError("趋势指标不存在")
        for pair in (self.fc_pair, self.edge):
            if pair is not None and (len(pair) != 2 or not set(pair) <= set(signal["channels"])):
                raise ValueError("通道对无效")
        params = self.model_dump(mode="json")
        if not self.band and bands:
            params["band"] = "alpha" if "alpha" in bands else bands[0]
        return params


def waveform_layout(data, view):
    """Display offsets and µV per row. Keep in sync with TraceChart."""
    import numpy as np

    n = len(data["selected_channels"])
    if view.wave_scale == "raw":
        span = max(1, float(np.ceil(np.max(data["max_abs_uv"]) * 2.3 / 5) * 5))
        return np.zeros(n), np.full(n, span / view.gain)
    centers = np.asarray(data["median_uv"], dtype=float)
    deviations = np.asarray(data["p99_abs_dev_uv"], dtype=float)
    spans = 2.4 * np.where(deviations > 0, deviations, data["ptp_uv"])
    active = spans[spans > 0]
    common = np.median(active) if active.size else 1.0
    spans = np.where((spans > 0) & (view.wave_scale == "channel"), spans, common)
    return centers, spans / view.gain


def plot_png(data, settings):
    """Render only the requested view using the same Core arrays as the Web client."""
    import numpy as np
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    v = View.model_validate(settings)
    idx = data["channels"].index(v.channel)
    names = data["selected_channels"]
    k = names.index(v.channel)
    band = next((b for b in data["bands"] if b["name"] == v.band), None)
    fig = Figure(
        figsize=(10, max(4.5, 0.48 * len(names)) if v.tab == "wave" else 5.2),
        dpi=135,
        layout="constrained",
    )
    canvas = FigureCanvasAgg(fig)
    ax = fig.subplots()
    ax.set_title(
        f"{v.channel}   /   window {v.window + 1}   /   {data['sfreq']:g} Hz",
        loc="left",
        parse_math=False,
    )
    if v.tab == "wave":
        traces = np.asarray(data["traces"])
        centers, spans = waveform_layout(data, v)
        duration = data["window_seconds"] / v.zoom
        origin = data["window_start_sec"] or 0
        start = origin + v.offset * (data["window_seconds"] - duration)
        t = np.asarray(data["time_sec"]) + origin
        labels = []
        for i, trace in enumerate(traces):
            relative = (trace - centers[i]) / spans[i]
            clipped = (abs(relative) > 0.5) & (t >= start) & (t <= start + duration)
            values = i - np.clip(relative, -0.5, 0.5)
            ax.plot(t, values, color="#00766d" if i == k else "#4169ae", lw=1)
            if clipped.any():
                ax.scatter(t[clipped], values[clipped], s=6, color="#b45817", zorder=3)
            suffix = " (flat)" if data["ptp_uv"][i] == 0 else ""
            labels.append(
                f"{names[i]}{suffix}   {spans[i]:.3g}"
                if v.wave_scale == "channel"
                else names[i] + suffix
            )
        ax.set_yticks(range(len(names)), labels)
        ax.set_ylim(len(names) - 0.5, -0.5)
        ax.set_xlim(start, start + duration)
        label = "Recording" if data["window_start_sec"] is not None else "Window"
        value = "per-channel" if v.wave_scale == "channel" else f"{spans[0]:g}"
        origin_label = "raw zero" if v.wave_scale == "raw" else "median centered"
        ax.set_xlabel(
            f"{label} time (s)    /    {origin_label}    /    {value} µV per row    /    orange = clipped"
        )
    elif v.tab == "psd":
        f = np.asarray(data["psd"]["freq_hz"])
        y = np.asarray(data["psd"]["values"][k])
        if v.db:
            y = 10 * np.log10(np.maximum(y, 1e-16))
        n = len(f) if v.full else max(2, int(np.count_nonzero(f <= 45)))
        if band:
            ax.axvspan(*band["range_hz"], color="#d9f5f1", label=v.band)
            ax.legend()
        ax.plot(f[:n], y[:n], color="#00766d")
        ax.set_xlim(0, f[:n][-1])
        ax.set_xlabel("Frequency (Hz)")
        ax.set_ylabel("dB re 1 µV²/Hz" if v.db else "µV²/Hz")
    elif v.tab == "fc":
        ch = data["channels"]
        values = np.array(data["fc"]["matrix"], dtype=float)
        np.fill_diagonal(values, np.nan)
        for name in data["fc"]["flat_channels"]:
            i = ch.index(name)
            values[i, :] = values[:, i] = np.nan
        maximum = (
            1
            if v.scale == "fixed"
            else max(0.01, float(np.ceil(np.max(np.abs(np.nan_to_num(values))) * 100) / 100))
        )
        values[np.abs(values) < v.threshold] = np.nan
        if v.threshold:
            ax.set_xlabel(f"Display threshold |r| ≥ {v.threshold:g}")
        image = ax.imshow(values, cmap="RdBu", vmin=-maximum, vmax=maximum)
        step = max(1, int(np.ceil(len(ch) / 24)))
        ax.set_xticks(range(0, len(ch), step), ch[::step], rotation=90)
        ax.set_yticks(range(0, len(ch), step), ch[::step])
        fig.colorbar(image, ax=ax, label="Pearson r")
    elif v.tab == "map" and band:
        xy = np.asarray(data["positions_xy"])
        values = band["relative_pct"] if v.relative else band["power_uv2"]
        dots = ax.scatter(xy[:, 0], xy[:, 1], c=values, cmap="viridis", vmin=0, s=80)
        ax.set_aspect("equal")
        ax.axis("off")
        for ch, point in zip(data["channels"], xy):
            if len(xy) <= 32 or ch == v.channel:
                ax.annotate(ch, point, xytext=(0, 6), textcoords="offset points", ha="center")
        fig.colorbar(dots, ax=ax, label=v.band + (" (%)" if v.relative else " (µV²)"))
    else:
        indices = [t["window"] + 1 for t in data["trend"]]
        values = [t.get(v.metric, t["bands"].get(v.metric))[idx] for t in data["trend"]]
        ax.bar(indices, [np.nan if n is None else n for n in values], color="#00766d")
        ax.set_xlabel("Sampled window number")
        ax.set_ylabel("RMS (µV)" if v.metric == "rms_uv" else v.metric + " (µV²)")
    out = BytesIO()
    canvas.print_png(out)
    return out.getvalue()
