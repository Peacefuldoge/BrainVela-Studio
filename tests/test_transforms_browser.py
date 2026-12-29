"""Real browser tests of the transform desk with deterministic synthetic EEG."""

from __future__ import annotations

import hashlib
import json
import os
import re

import pytest
import test_workbench_browser as browser
from test_workbench_browser import btn, idle, snapshot

# Reuse the local Chainlit, model double and browser fixtures in this module.
model_url, server, page = browser.model_url, browser.server, browser.page

pytestmark = pytest.mark.skipif(
    os.getenv("EEG_BROWSER_TESTS") != "1",
    reason="set EEG_BROWSER_TESTS=1 with Playwright installed",
)


def open_tones(page, server, *, continuous=False, name="tones-windowed"):
    """F3 changes from 10 to 18 Hz. C4 remains at 20 Hz across the boundary."""
    import numpy as np
    from playwright.sync_api import expect

    path = server[1] / "data" / (name + ".npz")
    phase = 2 * np.pi * np.arange(512) / 256
    windows = [np.stack([8 * np.sin(f * phase), 5 * np.sin(20 * phase)]) for f in (10, 18)]
    np.savez(
        path,
        data=np.concatenate(windows, axis=1) if continuous else np.stack(windows),
        sfreq=256,
        channel_names=["F3", "C4"],
        data_unit="uV",
    )
    digest = hashlib.sha256(path.read_bytes()).digest()
    idle(page)
    btn(page, "浏览目录").click()
    page.get_by_role("dialog").get_by_text(path.name, exact=True).click()
    expect(page.get_by_test_id("active-source")).to_have_text(path.name)
    expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
    idle(page)
    btn(page, "信号变换").click(timeout=5000)
    return path, digest


def test_agent_prompt_tools_and_comparison_are_interactive(page, server):
    from playwright.sync_api import expect

    open_tones(page, server, continuous=True, name="comparison-agent")
    btn(page, "MORLET").click()
    page.get_by_label("分析通道", exact=True).select_option("C4")
    page.get_by_label("周期数", exact=True).fill("7")
    btn(page, "助手").click()
    pane = page.get_by_role("dialog")
    pane.get_by_label("模式", exact=True).select_option("agent")
    pane.get_by_label("执行策略", exact=True).select_option("react")
    btn(page, "带入 MORLET 参数").click()
    prompt = pane.get_by_label("提问内容")
    assert '"cycles":7' in prompt.input_value() and '"channel":"C4"' in prompt.input_value()
    btn(page, "分析 HHT").click()
    assert '"method":"hht"' in prompt.input_value() and '"cycles"' not in prompt.input_value()
    btn(page, "对比两通道频谱").click()
    assert "compare_transforms" in prompt.input_value()
    assert '"F3"' in prompt.input_value()
    pane.get_by_role("button", name="发送", exact=True).click()
    expect(pane).to_contain_text("两次变换和对照已完成", timeout=45000)
    page.keyboard.press("Escape")
    idle(page)
    btn(page, "结果").click()
    rows = page.locator(".e-open-result").filter(has_text="Agent")
    rows.filter(has_text="变换对比").first.click()
    peak = (
        page.get_by_test_id("transform-deltas").get_by_role("row").filter(has_text="峰值频率 (Hz)")
    )
    expect(peak.get_by_role("cell")).to_have_text(["峰值频率 (Hz)", "20", "10", "-10"])
    snapshot(page, "transform-agent-comparison")


def test_transform_fft_window_zoom_compare_history_and_download(page, server, tmp_path):
    from zipfile import ZipFile

    import numpy as np
    from playwright.sync_api import expect

    source, digest = open_tones(page, server)
    expect(page.get_by_test_id("transform-methods").get_by_role("button")).to_have_count(11)
    expect(page.get_by_label("分析通道", exact=True)).to_have_value("F3")
    expect(page.get_by_label("窗口序号", exact=True)).to_have_value("1")
    btn(page, "运行变换").click()
    chart = page.get_by_test_id("transform-line")
    expect(chart).to_be_visible(timeout=30000)
    readout = page.get_by_test_id("transform-readout")
    expect(readout).to_contain_text("10 Hz")
    expect(readout).to_contain_text("8 µV")
    btn(page, "横轴放大").click()
    expect(page.get_by_label("变换图平移", exact=True)).to_be_visible()
    chart.press("ArrowRight")
    expect(readout).to_contain_text("10.5 Hz")
    btn(page, "重置缩放").click()
    snapshot(page, "transform-fft")
    with page.expect_download() as pending:
        btn(page, "下载 NPZ").click()
    save = tmp_path / "fft.npz"
    pending.value.save_as(save)
    with np.load(save, allow_pickle=False) as data:
        peak = np.argmax(data["amplitude_uv"])
        assert data["freq_hz"][peak] == 10
        assert data["amplitude_uv"][peak] == pytest.approx(8)
    idle(page)
    with page.expect_download() as pending:
        btn(page, "下载主图 CSV").click()
    csv = tmp_path / "fft.csv"
    pending.value.save_as(csv)
    values = np.loadtxt(csv, skiprows=1, delimiter=",")
    np.testing.assert_allclose(values[np.argmax(values[:, 1])], [10, 8])
    idle(page)
    btn(page, "调整参数").click()
    page.get_by_label("窗口序号", exact=True).fill("2")
    btn(page, "运行变换").click()
    expect(readout).to_contain_text("18 Hz")
    page.get_by_label("选择对照结果", exact=True).select_option(index=1)
    expect(chart).to_have_count(2)
    expect(readout.nth(0)).to_contain_text("18 Hz")
    expect(readout.nth(1)).to_contain_text("10 Hz")
    comparison = page.get_by_test_id("transform-deltas")
    peak_row = comparison.get_by_role("row").filter(has_text="峰值频率 (Hz)")
    expect(peak_row.get_by_role("cell")).to_have_text(["峰值频率 (Hz)", "18", "10", "-8"])
    snapshot(page, "transform-comparison")
    comparison.scroll_into_view_if_needed()
    snapshot(page, "transform-deltas")
    with page.expect_download(timeout=60000) as pending:
        btn(page, "导出对照报告").click()
    archive = tmp_path / "comparison.zip"
    pending.value.save_as(archive)
    with ZipFile(archive) as report:
        assert report.testzip() is None
        assert "index.html" in report.namelist()
        summary = json.loads(report.read("comparison.json"))
        assert summary["comparable"]
        metrics = {entry["label"]: entry for entry in summary["metrics"]}
        assert metrics["峰值频率 (Hz)"]["delta"] == -8
        for name in ("overview.png", "coefficients.npz", "primary.csv", "transform.json"):
            assert sum(p.endswith("/" + name) for p in report.namelist()) == 2
    idle(page)
    btn(page, "结果详情").first.click()
    expect(chart).to_have_count(1)
    expect(readout).to_contain_text("18 Hz")
    btn(page, "结果").click()
    rows = page.locator(".e-result").filter(has_text=source.name)
    expect(rows).to_have_count(2)
    for row in rows.all():
        row.get_by_role("checkbox").check()
    btn(page, "并排查看").click()
    expect(chart).to_have_count(2)
    expect(comparison).to_be_visible()
    assert hashlib.sha256(source.read_bytes()).digest() == digest


def test_visible_figure_export_and_relative_color_limits(page, server, tmp_path):
    import numpy as np
    from PIL import Image
    from playwright.sync_api import expect

    open_tones(page, server, continuous=True, name="png-export")
    btn(page, "运行变换").click()
    btn(page, "隐藏零频").click()
    expect(btn(page, "返回全图")).to_be_visible()
    expect(btn(page, "隐藏零频")).to_have_count(0)
    expect(page.get_by_test_id("transform-readout")).to_contain_text("10 Hz")
    btn(page, "横轴放大").click()
    btn(page, "纵轴适配可见区间").click()
    expect(btn(page, "纵轴适配可见区间")).to_have_attribute("aria-pressed", "false")
    for method in ("FFT", "MORLET"):
        if method == "MORLET":
            btn(page, method).click()
            btn(page, "运行变换").click()
            expect(page.get_by_test_id("transform-heatmap")).to_be_visible(timeout=30000)
            readout = page.get_by_test_id("transform-readout").inner_text()
            plot = page.locator(".e-tf-figure canvas")
            before = plot.screenshot()
            page.get_by_label("热图色阶").select_option("60")
            expect(page.locator(".e-tf-legend")).to_contain_text("0 dB = ")
            assert readout == page.get_by_test_id("transform-readout").inner_text()
            assert before != plot.screenshot()
            snapshot(page, "transform-morlet-db")
        with page.expect_download(timeout=15000) as pending:
            btn(page, "保存当前图 PNG").click()
        image = tmp_path / (method + ".png")
        pending.value.save_as(image)
        with Image.open(image) as saved:
            assert saved.format == "PNG" and saved.width >= 1120 and saved.height > 500
            rgb = np.asarray(saved.convert("RGB"))
            assert np.ptp(rgb[:100]) > 100 and np.ptp(rgb[170:-140]) > 100
            if method == "MORLET":
                assert len(np.unique(rgb[rgb.shape[0] // 2], axis=0)) > 10


def test_transform_continuous_stft_mobile_and_bounds(page, server):
    from playwright.sync_api import expect

    source, digest = open_tones(page, server, continuous=True, name="tones-continuous")
    expect(page.get_by_label("窗口序号", exact=True)).to_have_count(0)
    btn(page, "STFT").click()
    page.get_by_label("分析通道", exact=True).select_option("C4")
    start = page.get_by_label("起点 (s)", exact=True)
    start.fill("3.99")
    expect(btn(page, "运行变换")).to_be_disabled()
    expect(page.get_by_text("片段至少需要 32 个采样点")).to_be_visible()
    start.fill("2")
    page.get_by_label("时长 (s)", exact=True).fill("3")
    expect(page.locator(".e-tf-ready")).to_contain_text("2 – 4 s · 512 点")
    expect(page.locator(".e-tf-ready")).to_contain_text("末尾")
    points = page.get_by_label("FFT 点数", exact=True)
    points.fill("32")
    expect(btn(page, "运行变换")).to_be_disabled()
    points.fill("0")
    snapshot(page, "transform-stft-settings")
    btn(page, "运行变换").click()
    chart = page.get_by_test_id("transform-heatmap")
    expect(chart).to_be_visible(timeout=30000)
    readout = page.get_by_test_id("transform-readout")
    expect(readout).to_contain_text("20 Hz")
    expect(readout).to_contain_text("µV²/Hz")
    chart.press("ArrowUp")
    expect(readout).to_contain_text("22 Hz")
    chart.hover(position={"x": 65, "y": 295})
    expect(readout).to_contain_text("0.25 s")
    btn(page, "短时傅里叶振幅").click()
    expect(readout).to_contain_text("5 µV")
    expect(page.get_by_test_id("transform-result")).not_to_contain_text("第 1 窗")
    snapshot(page, "transform-stft")
    page.set_viewport_size({"width": 390, "height": 844})
    chart.scroll_into_view_if_needed()
    expect(chart).to_be_visible()
    assert page.locator("main.e-content").evaluate("node => node.scrollWidth <= node.clientWidth+1")
    snapshot(page, "transform-stft-mobile")
    assert hashlib.sha256(source.read_bytes()).digest() == digest


def test_transform_zoom_reads_full_resolution_and_handles_phase_gaps(page, server):
    from playwright.sync_api import expect

    open_tones(page, server, name="long-spectrum")
    page.get_by_label("FFT 点数", exact=True).fill("8192")
    btn(page, "运行变换").click()
    expect(page.get_by_text("图形已抽样", exact=False)).to_be_visible(timeout=30000)
    for _ in range(3):
        btn(page, "横轴放大").click()
    btn(page, "加载区间明细").click()
    expect(btn(page, "返回全图")).to_be_visible()
    expect(page.get_by_text("图形已抽样", exact=False)).to_have_count(0)
    page.get_by_test_id("transform-line").press("ArrowRight")
    # The 8192 point grid has a frequency step of exactly 256/8192 Hz.
    expect(page.get_by_test_id("transform-readout")).to_contain_text("10.03125 Hz")
    snapshot(page, "transform-full-resolution")
    btn(page, "返回全图").click()
    btn(page, "调整参数").click()
    btn(page, "恢复默认参数").click()
    btn(page, "运行变换").click()
    btn(page, "傅里叶相位").click()
    readout = page.get_by_test_id("transform-readout")
    expect(readout).to_contain_text("10 Hz")
    page.get_by_test_id("transform-line").press("ArrowRight")
    expect(readout).to_contain_text("此点无有效值")


def test_transform_methods_components_and_conditional_fields(page, server):
    from playwright.sync_api import expect

    source, digest = open_tones(page, server, name="decomposition")
    for method in ("CWT", "MORLET", "DWT", "WPD", "EMD", "EEMD", "CEEMDAN", "HILBERT", "HHT"):
        btn(page, method).click()
        if method == "HHT":
            selector = page.get_by_label("分解方法", exact=True)
            selector.select_option("eemd")
            page.get_by_label("噪声系数", exact=True).fill("0")
            expect(btn(page, "运行变换")).to_be_disabled()
            selector.select_option("emd")
            expect(page.get_by_label("噪声系数", exact=True)).to_have_count(0)
        btn(page, "运行变换").click()
        result = page.get_by_test_id("transform-result")
        expect(result).to_be_visible(timeout=30000)
        tabs = page.get_by_test_id("transform-plots").get_by_role("button")
        assert tabs.count() >= 2
        kinds = set()
        for tab in tabs.all():
            tab.click()
            chart = result.locator("svg[role=img]")
            expect(chart).to_be_visible()
            assert not chart.evaluate("svg => /NaN|Infinity/.test(svg.outerHTML)")
            kinds.add(chart.get_attribute("data-testid"))
            if method == "HHT" and chart.get_attribute("data-testid") == "transform-stack":
                snapshot(page, "transform-hht-components")
        if method in ("WPD", "DWT", "EMD", "EEMD", "CEEMDAN", "HHT"):
            assert "transform-bar" in kinds
        if method in ("DWT", "EMD", "EEMD", "CEEMDAN", "HHT"):
            assert "transform-stack" in kinds
        if method in ("CWT", "MORLET", "HHT"):
            assert "transform-heatmap" in kinds
        if method == "HILBERT":
            assert kinds == {"transform-line"}
            expect(btn(page, "瞬时频率")).to_be_visible()
    assert hashlib.sha256(source.read_bytes()).digest() == digest


def test_transform_counts_only_use_sample_and_count_units(page, server):
    import numpy as np
    from playwright.sync_api import expect

    path = server[1] / "data" / "quarter_still.txt"
    x = np.tile([1000, 1100, 1000, 900], 500)
    np.savetxt(path, np.column_stack([x, x + 100, x + 200]), fmt="%d")
    digest = hashlib.sha256(path.read_bytes()).digest()
    idle(page)
    btn(page, "浏览目录").click()
    page.get_by_role("dialog").get_by_text(path.name, exact=True).click()
    expect(page.get_by_test_id("count-chart")).to_be_visible()
    btn(page, "信号变换").click()
    expect(page.get_by_label("起始采样点", exact=True)).to_have_value("1")
    expect(page.get_by_label("片段点数", exact=True)).to_have_value("1000")
    expect(page.get_by_label("去趋势", exact=True)).to_have_value("constant")
    expect(page.get_by_label("分析通道", exact=True)).to_have_value("列1")
    btn(page, "运行变换").click()
    readout = page.get_by_test_id("transform-readout")
    expect(readout).to_contain_text("0.25 cycles/sample", timeout=30000)
    expect(readout).to_contain_text("100")
    desk = page.locator(".e-tf-desk")
    expect(desk).to_contain_text("未标定")
    expect(desk).to_contain_text("采样点 1 – 1000")
    expect(desk).not_to_contain_text("第 1 窗")
    expect(desk).not_to_contain_text(re.compile(r"\b(?:s|Hz|µV)\b"))
    expect(page.get_by_label("选择对照结果", exact=True)).to_be_disabled()
    snapshot(page, "transform-counts")
    btn(page, "STFT").click()
    expect(page.get_by_label("窗长 (采样点)", exact=True)).to_have_value("128")
    page.get_by_label("起始采样点", exact=True).fill("1001")
    page.get_by_label("分析通道", exact=True).select_option("列2")
    btn(page, "运行变换").click()
    expect(page.get_by_test_id("transform-heatmap")).to_be_visible()
    expect(readout).to_contain_text("0.25 cycles/sample")
    expect(desk).to_contain_text("采样点 1001 – 2000")
    expect(page.get_by_label("选择对照结果", exact=True).locator("option")).to_have_count(2)
    btn(page, "CWT").click()
    expect(page.get_by_label("最低归一化频率", exact=True)).to_have_value("0.01")
    for method in ("CWT", "MORLET", "DWT", "WPD", "EMD", "EEMD", "CEEMDAN", "HILBERT", "HHT"):
        btn(page, method).click()
        btn(page, "运行变换").click()
        expect(page.get_by_test_id("transform-result")).to_be_visible(timeout=30000)
        expect(desk).to_contain_text("未标定")
        expect(desk).not_to_contain_text(re.compile(r"\b(?:s|Hz|µV)\b"))
    assert hashlib.sha256(path.read_bytes()).digest() == digest


def test_transform_without_wave_preview_resets_channel_on_file_change(page, server):
    """A FIF has no automatic preview. The transform form must request EEG picks itself."""
    import mne
    import numpy as np
    from playwright.sync_api import expect

    source, digest = open_tones(page, server, name="before-switch")
    page.get_by_label("分析通道", exact=True).select_option("C4")
    page.get_by_label("窗口序号", exact=True).fill("2")
    path = server[1] / "data" / "only-eeg_raw.fif"
    phase = 2 * np.pi * np.arange(256) / 128
    data = np.stack([np.sin(5 * phase), 7 * np.sin(13 * phase)]) * 1e-6
    meta = mne.create_info(["Blink", "Cz"], 128, ch_types=["eog", "eeg"])
    mne.io.RawArray(data, meta, verbose="ERROR").save(path, fmt="double", verbose="ERROR")
    before = hashlib.sha256(path.read_bytes()).digest()
    btn(page, "浏览目录").click()
    page.get_by_role("dialog").get_by_text(path.name, exact=True).click()
    expect(page.get_by_test_id("active-source")).to_have_text(path.name)
    idle(page)
    btn(page, "信号变换").click()
    field = page.get_by_label("分析通道", exact=True)
    expect(field).to_have_value("Cz", timeout=30000)
    expect(field.locator("option")).to_have_count(1)
    expect(page.get_by_label("窗口序号", exact=True)).to_have_count(0)
    btn(page, "运行变换").click()
    expect(page.get_by_test_id("transform-readout")).to_contain_text("13 Hz")
    expect(page.get_by_test_id("transform-readout")).to_contain_text("7 µV")
    assert hashlib.sha256(path.read_bytes()).digest() == before
    assert hashlib.sha256(source.read_bytes()).digest() == digest
