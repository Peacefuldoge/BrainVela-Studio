"""Bounded views over locally saved, verified transform coefficients."""

from __future__ import annotations

import json
import math
from io import BytesIO
from zipfile import ZipFile

import numpy as np

from eeg_agent_ui.artifacts import verified


def _grid(n, limit, peak):
    if n <= limit:
        return np.arange(n)
    return np.unique(np.r_[np.linspace(0, n - 1, limit - 1, dtype=int), peak])


def _extrema(y, valid, limit=1600):
    """Keep peaks and invalid gaps, including the outer samples of each series."""
    n = y.shape[-1]
    if n <= limit:
        return np.arange(n)
    data = np.atleast_2d(y)
    mask = np.atleast_2d(valid) if valid is not None else None
    buckets = max(1, (limit - 2) // ((3 if mask is not None else 2) * len(data)))
    width = math.ceil(n / buckets)
    chosen = [0, n - 1]
    for start in range(0, n, width):
        part = data[:, start : start + width]
        if mask is not None:
            ok = mask[:, start : start + width]
            chosen.extend(start + ok.argmin(axis=1))
            chosen.extend(start + np.where(ok, part, np.inf).argmin(axis=1))
            chosen.extend(start + np.where(ok, part, -np.inf).argmax(axis=1))
        else:
            chosen.extend(start + part.argmin(axis=1))
            chosen.extend(start + part.argmax(axis=1))
    return np.unique(chosen)


def _render(chart, arrays, bounds=None):
    meta = {key: value for key, value in chart.items() if key not in ("x", "y", "z", "valid")}
    x = arrays[chart["x"]]
    y = arrays[chart["y"]]
    if bounds is None:
        left, right = 0, len(x)
    else:
        lo, hi = bounds
        if not all(type(v) in (int, float) and math.isfinite(v) for v in bounds) or lo >= hi:
            raise ValueError("请选择有效的横轴范围")
        left = int(np.searchsorted(x, lo, side="left"))
        right = int(np.searchsorted(x, hi, side="right"))
        if right <= left:
            raise ValueError("当前区间没有采样点，请扩大范围")
    x = x[left:right]
    if chart["kind"] == "heatmap":
        z = arrays[chart["z"]][:, left:right]
        peak_y, peak_x = np.unravel_index(z.argmax(), z.shape)
        rows = _grid(len(y), 192, peak_y)
        cols = _grid(len(x), 384, peak_x)
        return dict(
            meta,
            x=x[cols].tolist(),
            y=y[rows].tolist(),
            z=z[np.ix_(rows, cols)].tolist(),
            reduced=len(cols) < len(x) or len(rows) < len(y),
        )
    y = y[..., left:right]
    valid = None
    if chart.get("valid"):
        valid = arrays[chart["valid"]][..., left:right].astype(bool)
    points = _extrema(y, valid)
    data = y[..., points]
    if valid is not None:
        data = np.where(valid[..., points], data, None)
    if chart["kind"] == "bar":
        meta["labels"] = chart["labels"][left:right]
    return dict(meta, x=x[points].tolist(), y=data.tolist(), reduced=len(points) < len(x))


def plots(root, result, *, index=None, bounds=None):
    if not all(
        (result.get("artifact_sha256") or {}).get(k) for k in ("summary_json", "transform_npz")
    ):
        raise ValueError("缺少变换文件的原始校验值，请重新分析")
    manifest = verified(root, result, "summary_json")
    if manifest.stat().st_size > 4 * 1024**2:
        raise ValueError("变换清单超出读取上限")
    info = json.loads(manifest.read_text(encoding="utf-8"))
    if info["artifact_sha256"]["transform_npz"] != result["artifact_sha256"]["transform_npz"]:
        raise ValueError("变换文件与参数清单不对应")
    charts = info["plots"]
    if index is not None:
        if type(index) is not int or not 0 <= index < len(charts):
            raise ValueError("请选择已保存的变换图表")
        charts = [charts[index]]
    names = {c[k] for c in charts for k in ("x", "y", "z", "valid") if k in c}
    path = verified(root, result, "transform_npz")
    with ZipFile(path) as archive:
        if sum(archive.getinfo(name + ".npy").file_size for name in names) > 129 * 1024**2:
            raise ValueError("变换数据超过预览上限")
    with np.load(path, allow_pickle=False) as data:
        arrays = {name: data[name] for name in names}
    return [_render(chart, arrays, bounds) for chart in charts]


def overview_png(result, charts):
    """Offline overview of the input and main result, with units on both axes."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(10, 6), dpi=130, layout="constrained")
    canvas = FigureCanvasAgg(fig)
    top, ax = fig.subplots(2, 1, gridspec_kw={"height_ratios": [1, 2]})
    source, main = charts[:2]
    top.plot(source["x"], source["y"], color="#107971", lw=0.9)
    name = result["channel"]
    if result["kind"] == "counts":
        name = name.replace("列", "Column ")
    top.set_title(
        f"{result['method'].upper()}   /   {name}   /   {result['n_samples']} samples",
        parse_math=False,
        loc="left",
    )
    top.set_ylabel(source["unit"])
    top.set_xlabel(source["x_unit"])
    kind = main["kind"]
    if kind == "heatmap":
        mesh = ax.pcolormesh(main["x"], main["y"], main["z"], shading="auto", cmap="magma")
        fig.colorbar(mesh, ax=ax, label=main["unit"])
        ax.set_ylabel(main["y_unit"])
    else:
        if kind == "stack":
            for label, row in zip(main["labels"], main["y"], strict=True):
                legend = (
                    label.partition(" · ")[0]
                    .replace("模态 ", "IMF ")
                    .replace("细节 ", "")
                    .replace("近似 ", "")
                )
                ax.plot(main["x"], row, lw=0.9, label=legend)
            ax.legend(ncol=3, fontsize=8)
        elif kind == "bar":
            width = min(np.diff(main["x"])) * 0.82 if len(main["x"]) > 1 else 0.8
            ax.bar(main["x"], main["y"], width=width, color="#107971")
            if result["method"] == "dwt":
                ax.set_xticks(
                    main["x"], [s.partition(" · ")[0].split()[-1] for s in main["labels"]]
                )
            else:
                ax.set_xlabel("Node index")
        else:
            ax.plot(main["x"], main["y"], color="#107971", lw=1.1)
        ax.set_ylabel(main["unit"])
        ax.grid(alpha=0.15)
    if main["x_unit"]:
        ax.set_xlabel(main["x_unit"])
    if source["reduced"] or main["reduced"]:
        fig.supxlabel(
            "Display sampled for readability. Full resolution in coefficients.npz.", fontsize=9
        )
    output = BytesIO()
    canvas.print_png(output)
    return output.getvalue()
