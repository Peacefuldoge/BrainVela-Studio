"""Opt-in real browser/Chainlit integration. No remote model or dataset needed."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("EEG_BROWSER_TESTS") != "1", reason="set EEG_BROWSER_TESTS=1 with Playwright installed"
)


@pytest.fixture(scope="module")
def server(tmp_path_factory, model_url):
    root = tmp_path_factory.mktemp("eeg-browser")
    app = Path(__file__).parents[1] / "eeg_agent_ui" / "web_app.py"
    data = root / "data"
    data.mkdir()
    shutil.copyfile(app.parent / "samples" / "synthetic_TDBRAIN.npz", data / "ready.npz")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        # Keep local BrainVela data roots and service credentials out of synthetic tests.
        **{key: value for key, value in os.environ.items() if not key.startswith("BRAINVELA_")},
        "EEG_DATA_ROOT": str(data),
        "EEG_OUTPUT_ROOT": str(root / "analysis"),
        "CHAINLIT_APP_ROOT": str(root),
        "CHAINLIT_NO_TELEMETRY": "true",
        "PYTHONUTF8": "1",
        "EEG_RAG_BASE_URL": os.getenv("EEG_TEST_RAG", ""),
        "RAG_BASE_URL": "",
        "EEG_LLM_BASE_URL": model_url,
        "EEG_LLM_API_KEY": "testing",
        "EEG_LLM_MODEL": "stub",
        "DEEPSEEK_API_KEY": "offline-test-only",
        "EEG_RAG_API_KEY": "",
        "RAG_API_KEY": "",
    }
    base = f"http://127.0.0.1:{port}"
    log = root / "chainlit.log"
    with log.open("wb") as output:
        extra = ["--local-rag"] if os.getenv("EEG_TEST_LOCAL_RAG") == "1" else []
        # Exercise checkout and installed launcher independently. A real
        # Windows session must not depend on a preconfigured Agg backend.
        env.pop("MPLBACKEND", None)
        launcher = ["-m", "brainvela_studio.web_launcher"]
        if os.getenv("EEG_TEST_CHECKOUT") == "1":
            launcher = [str(app.parents[1] / "start_workbench.py")]
            env.pop("PYTHONPATH", None)
        proc = subprocess.Popen(
            [
                sys.executable,
                "-B",
                *launcher,
                *extra,
                "--headless",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            env=env,
            cwd=root,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise AssertionError(log.read_text(encoding="utf-8", errors="replace")[-1800:])
                try:
                    with urlopen(base + "/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.25)
            else:
                raise AssertionError("Chainlit startup timed out")
            yield base, root
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


@pytest.fixture
def page(server, request):
    from playwright.sync_api import sync_playwright

    url, root = server
    with sync_playwright() as p:
        options = {"headless": True}
        if os.getenv("EEG_BROWSER_EXE"):
            options["executable_path"] = os.environ["EEG_BROWSER_EXE"]
        browser = p.chromium.launch(**options)
        page = browser.new_page(viewport={"width": 1440, "height": 960}, locale="zh-CN")
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda msg: print(msg.text[:500]) if msg.type == "error" else None)
        page.goto(url, wait_until="domcontentloaded")
        try:
            page.get_by_test_id("workbench").wait_for(timeout=25000)
            yield page
            assert not errors, errors
        finally:
            snapshot(page, request.node.name)
            if (
                not page.get_by_test_id("workbench").is_visible()
                or errors
                or page.locator(".e-error").count()
            ):
                print(page.locator("body").inner_text()[:700], errors)
                print(page.locator(".e-error").all_text_contents())
                print((root / "chainlit.log").read_text(encoding="utf-8", errors="replace")[-1200:])
            browser.close()


def snapshot(page, name):
    if folder := os.getenv("EEG_TEST_ARTIFACTS"):
        page.screenshot(path=Path(folder) / (name + ".png"))


def btn(page, name):
    return page.get_by_role("button", name=name, exact=True)


def test_demo_signal_and_navigation(page):
    from playwright.sync_api import expect

    page.get_by_test_id("demo-TDBRAIN").click()
    expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
    snapshot(page, "signal")
    btn(page, "下一窗").click()
    expect(page.get_by_test_id("window-count")).to_have_text("2 / 5")
    btn(page, "功率谱").click()
    expect(page.get_by_test_id("psd-chart")).to_be_visible()
    btn(page, "固定视图").click()
    btn(page, "连接矩阵").click()
    expect(page.get_by_test_id("fc-chart")).to_be_visible()
    snapshot(page, "matrix")
    btn(page, "通道质控").click()
    expect(page.get_by_test_id("qc-table")).to_be_visible()
    btn(page, "结果").click()
    page.get_by_test_id("saved-view").first.click()
    expect(page.get_by_test_id("psd-chart")).to_be_visible()
    expect(page.get_by_test_id("window-count")).to_have_text("2 / 5")


def test_process_and_qc(page):
    from playwright.sync_api import expect

    page.get_by_test_id("demo-continuous").click()
    expect(page.get_by_test_id("active-source")).to_have_text("synthetic_continuous.npz")
    expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
    btn(page, "预处理").click()
    field = page.get_by_label("窗长 (s)", exact=True)
    expect(field).to_have_value("2")
    field.fill("0")
    expect(field).to_have_attribute("aria-invalid", "true")
    expect(btn(page, "预览参数")).to_be_disabled()
    expect(page.get_by_text("窗长须大于 0 且不超过 60 秒。")).to_be_visible()
    field.fill("1.5")
    expect(btn(page, "预览参数")).to_be_enabled()
    btn(page, "预览参数").click()
    expect(page.get_by_test_id("confirmation")).to_contain_text("1.5")
    snapshot(page, "approval")
    btn(page, "取消").click()
    btn(page, "预览参数").click()
    btn(page, "确认运行").click()
    expect(page.get_by_test_id("active-source")).to_contain_text("_preprocessed.npz", timeout=60000)
    btn(page, "处理前后质控").click()
    expect(page.get_by_test_id("paired-qc")).to_be_visible()
    expect(page.get_by_test_id("paired-bars")).to_be_visible()
    page.get_by_label("逐通道对照", exact=True).select_option("median_peak_to_peak_uv")
    expect(page.get_by_test_id("paired-bars")).to_contain_text("峰峰值")
    snapshot(page, "qc")
    btn(page, "返回原始").click()
    expect(page.get_by_test_id("active-source")).to_contain_text("synthetic_continuous.npz")


def idle(page, timeout=30000):
    page.locator('[data-testid="workbench"][aria-busy="false"]').wait_for(timeout=timeout)


def demo(page, name="TDBRAIN"):
    from playwright.sync_api import expect

    idle(page)
    page.get_by_test_id("demo-" + name).click()
    expect(page.get_by_test_id("active-source")).to_have_text("synthetic_" + name + ".npz")
    expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
    idle(page)


def test_gallery_download_and_bundle(page, tmp_path, server):
    from zipfile import ZipFile

    from playwright.sync_api import expect

    demo(page)
    btn(page, "图表报告").click()
    btn(page, "全选 17 种").click()
    btn(page, "生成 17 种图表").click()
    previews = page.locator(".e-saved-image")
    expect(previews).to_have_count(17, timeout=120000)
    for item in previews.all():
        item.scroll_into_view_if_needed()
        expect(item.locator("img")).to_be_visible()
        item.locator("img").evaluate("async image => await image.decode()")
    previews.first.click()
    expect(page.get_by_alt_text("分析图表")).to_be_visible()
    snapshot(page, "image")
    page.keyboard.press("Escape")
    with page.expect_download() as on_download:
        btn(page, "导出报告").click()
    save = tmp_path / "report.zip"
    on_download.value.save_as(save)
    with ZipFile(save) as archive:
        assert "index.html" in archive.namelist()
        assert len([x for x in archive.namelist() if x.endswith(".png")]) == 17
        assert not any(x.endswith(".npz") for x in archive.namelist())
        assert archive.testzip() is None
    logs = (server[1] / "chainlit.log").read_text(encoding="utf8", errors="replace")
    assert "Matplotlib GUI" not in logs and "Tcl_AsyncDelete" not in logs
    page.reload()
    expect(page.get_by_test_id("workbench")).to_be_visible(timeout=25000)


def test_features_and_connectivity(page, tmp_path):
    import re

    import numpy as np
    from playwright.sync_api import expect

    demo(page)
    btn(page, "特征").click()
    page.get_by_label("连接方法").select_option("plv")
    page.get_by_label("连接抽窗上限").fill("4")
    btn(page, "计算连接矩阵").click()
    expect(page.get_by_test_id("fc-chart")).to_be_visible()
    expect(page.get_by_label("连接频段")).to_have_value("alpha")
    page.get_by_label("连接频段").select_option("theta")
    expect(page.get_by_test_id("fc-chart")).to_be_visible()
    snapshot(page, "plv")
    btn(page, "特征").click()
    page.get_by_label("特征抽窗上限").fill("3")
    btn(page, "提取特征").click()
    expect(page.get_by_text("3 窗 × 6 通道 × 34 项特征", exact=True)).to_be_visible()
    page.get_by_label("选择特征分布").select_option(index=1)
    expect(page.locator(".e-bin").first).to_be_visible()
    snapshot(page, "features")
    with page.expect_download() as on_download:
        page.get_by_role("button", name=re.compile(r".*\.npz$")).last.click()
    path = tmp_path / "features.npz"
    on_download.value.save_as(path)
    with np.load(path) as data:
        assert data["features"].shape == (3, 6, 34)
    btn(page, "结果").click()
    for title in ("提取特征", "功能连接 · plv"):
        page.locator(".e-result").filter(has_text=title).first.get_by_role("checkbox").check()
    btn(page, "并排查看").click()
    expect(page.locator(".e-twins")).to_be_visible()
    expect(page.get_by_test_id("fc-chart")).to_be_visible()
    snapshot(page, "side-by-side")


def test_compare_and_inspect(page):
    import re

    from playwright.sync_api import expect

    demo(page)
    demo(page, "PRED_CT")
    btn(page, "记录对比").click()
    page.get_by_role("checkbox", name=re.compile("synthetic_TDBRAIN")).check()
    btn(page, "对比 2 份记录").click()
    expect(page.get_by_text("PSD JS (bit)")).to_be_visible()
    expect(page.get_by_text("格式通过", exact=True)).to_have_count(2)
    expect(page.locator("main.e-content")).to_contain_text("Pearson 逐窗重算")
    expect(page.locator("main.e-content")).to_contain_text("1–45 Hz")
    expect(page.get_by_test_id("band-comparison")).to_be_visible()
    snapshot(page, "comparison")
    btn(page, "信号分析").click()
    btn(page, "脑地形图").click()
    expect(page.get_by_test_id("scalp-chart")).to_be_visible()
    snapshot(page, "scalp")
    btn(page, "窗口趋势").click()
    snapshot(page, "trend")
    btn(page, "记录信息").click()
    snapshot(page, "info")


def test_directory_batch_and_resume(page, server):
    import numpy as np
    from playwright.sync_api import expect

    data = server[1] / "data" / "batch"
    data.mkdir(exist_ok=True)
    rng = np.random.default_rng(245)
    for name in ["a", "b"]:
        np.savez(
            data / (name + ".npz"),
            data=rng.normal(size=(4, 3000)),
            sfreq=250,
            channels=["F3", "F4", "C3", "C4"],
            data_unit="uV",
        )
    shutil.copyfile(data.parent / "ready.npz", data / "ready.npz")
    for index in range(21):
        np.save(data / f"no_rate_{index:02}.npy", rng.normal(size=(4, 3000)))
    # A separate flat recording must stop at QC, independently of the short file's processing failure.
    np.savez(data / "flat.npz", data=np.zeros((4, 3000)), sfreq=250,
             channel_names=["F3", "F4", "C3", "C4"], data_unit="uV")
    np.savez(
        data / "too_short.npz",
        data=np.tile(10 * np.sin(2 * np.pi * 10 * np.arange(110) / 250), (4, 1)),
        sfreq=250,
        channels=["F3", "F4", "C3", "C4"],
        data_unit="uV",
    )
    idle(page)
    btn(page, "浏览目录").click()
    page.get_by_role("dialog").get_by_text("batch", exact=True).click()
    btn(page, "用此目录批处理").click()
    page.get_by_label("ICA 去眼电").select_option("none")
    btn(page, "预检批次").click()
    confirmation = page.get_by_test_id("confirmation")
    expect(confirmation).to_contain_text("可处理 4 条 · 跳过 22 条")
    snapshot(page, "batch-preview")
    btn(page, "确认运行").click()
    expect(page.get_by_text("已完成 2 · 失败 1 · 需复核 1")).to_be_visible(timeout=30000)
    expect(page.get_by_test_id("batch-records")).to_contain_text("平直或低方差信号")
    snapshot(page, "batch")
    table = page.get_by_test_id("batch-records")
    expect(table.locator("tbody tr")).to_have_count(25)
    expect(table.get_by_text("a.npz", exact=True)).to_have_attribute("title", str(data / "a.npz"))
    assert page.get_by_label("搜索输入或原因").bounding_box()["width"] >= 200
    btn(page, "下一页").click()
    expect(table.locator("tbody tr")).to_have_count(1)
    btn(page, "需复核 1").click()
    expect(table).to_contain_text("flat.npz")
    expect(table.locator("tbody tr")).to_have_count(1)
    search = page.get_by_label("搜索输入或原因")
    search.fill("no_match")
    expect(page.get_by_text("没有匹配的记录")).to_be_visible()
    search.fill("低方差")
    expect(table).to_contain_text("flat.npz")
    # Intercept writes so the test never alters the user's clipboard.
    page.evaluate("""Object.defineProperty(navigator, 'clipboard', {configurable: true,
        value: {writeText: async text => {window.batchText = text}}})""")
    btn(page, "复制交接摘要").click()
    expect(page.get_by_text("已复制全批次摘要")).to_be_visible()
    summary = page.evaluate("window.batchText")
    assert "已完成 2" in summary and "跳过 22" in summary and "平直或低方差" in summary
    assert ".npz" not in summary and ".npy" not in summary and str(data) not in summary
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
    btn(page, "复制交接摘要").click()
    expect(page.get_by_label("交接摘要", exact=True)).to_have_value(summary)
    page.set_viewport_size({"width": 390, "height": 844})
    expect(search).to_be_visible()
    assert table.evaluate("el => el.getBoundingClientRect().right") <= 390
    assert search.bounding_box()["height"] <= 44
    search.scroll_into_view_if_needed()
    snapshot(page, "batch-mobile")
    page.set_viewport_size({"width": 1440, "height": 960})
    btn(page, "复核并重试未完成项").click()
    expect(confirmation).to_contain_text("仅重试")
    btn(page, "确认运行").click()
    idle(page)
    expect(page.get_by_text("已完成 2 · 失败 1 · 需复核 1")).to_be_visible(timeout=30000)
    expect(page.get_by_test_id("batch-records")).to_contain_text("平直或低方差信号")
    expect(page.get_by_text("沿用已完成结果 2 条", exact=False)).to_be_visible()
    btn(page, "打开输出").first.click()
    expect(page.get_by_test_id("active-source")).to_contain_text("_preprocessed.npz")
    btn(page, "返回原始").click()
    expect(page.get_by_test_id("active-source")).to_have_text("a.npz")


def test_counts_preview_then_explicit_calibration(page, tmp_path):
    import numpy as np
    from playwright.sync_api import expect

    path = tmp_path / "demo_still.txt"
    data = np.random.default_rng(20).integers(65500, 65570, (2250, 3))
    np.savetxt(path, data, fmt="%d")
    idle(page)
    with page.expect_file_chooser() as chooser:
        btn(page, "上传 EEG").click()
    chooser.value.set_files(path)
    chart = page.get_by_test_id("count-chart")
    expect(chart.locator("polyline")).to_have_count(3)
    expect(chart).not_to_contain_text("µV")
    submit = btn(page, "确认标定并另存 NPZ")
    expect(submit).to_be_disabled()
    btn(page, "下一段").click()
    expect(page.locator("main.e-content")).to_contain_text("1001 – 2000")
    for label, value in [("采样率（Hz）", "250"), ("零点（计数）", "65536"), ("换算系数（µV/计数）", "0.5")]:
        page.get_by_label(label, exact=True).fill(value)
    submit.click()
    expect(page.get_by_test_id("active-source")).to_have_text("calibrated.npz")
    expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
    btn(page, "返回原始").click()
    expect(chart).to_be_visible()


def test_mat_upload_overview_and_qc(page, tmp_path):
    import numpy as np
    from playwright.sync_api import expect
    from scipy.io import savemat

    path = tmp_path / "synthetic-matrix.mat"
    data = np.random.default_rng(22).normal(size=(129, 2651))
    savemat(path, {"EEG": data, "samplingRate": 250, "Impedances_0": np.zeros((129, 1))})
    idle(page)
    with page.expect_file_chooser() as chooser:
        btn(page, "上传 EEG").click()
    chooser.value.set_files(path)
    expect(page.get_by_test_id("active-source")).to_have_text(path.name)
    expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
    btn(page, "记录信息").click()
    overview = page.locator("main.e-content")
    for value in ("129 × 2651", "250 Hz", "自动编号", "EEG129", "假定，请核对"):
        expect(overview).to_contain_text(value)
    btn(page, "检查记录").click()
    idle(page)
    btn(page, "信号分析").click()
    btn(page, "记录信息").click()
    expect(overview).to_contain_text("129 × 2651")
    expect(overview).not_to_contain_text("请检查记录")
    btn(page, "通道质控").click()
    expect(page.get_by_test_id("qc-table")).to_be_visible()


def test_new_project_upload_configure_and_reload(page, tmp_path):
    import numpy as np
    from playwright.sync_api import expect

    idle(page)
    btn(page, "新建项目").click()
    page.get_by_label("名称", exact=True).fill("测试长名称项目 — 人工模拟记录")
    btn(page, "创建").click()
    expect(page.get_by_role("heading", name="选择一条 EEG 记录")).to_be_visible()
    filename = "EEG-一个很长的文件名用于验证布局-" + "0123456789" * 6 + ".npy"
    np.save(tmp_path / filename, np.random.default_rng(44).normal(size=(4, 2500)))
    with page.expect_file_chooser() as chooser:
        btn(page, "上传记录").click()
    chooser.value.set_files(tmp_path / filename)
    expect(page.get_by_test_id("active-source")).to_have_text(filename)
    page.get_by_label("输入采样率 (Hz)").fill("250")
    page.get_by_label("通道名（按数据顺序）").fill("F3,F4,C3,C4")
    btn(page, "应用输入设置").click()
    expect(page.get_by_test_id("wave-chart")).to_be_visible()
    page.reload()
    expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
    expect(page.get_by_test_id("active-source")).to_have_text(filename)
    for width in [1440, 1024, 768, 390]:
        page.set_viewport_size({"width": width, "height": 880})
        idle(page)
        if width < 940:
            expect(btn(page, "切换资源栏")).to_have_attribute("aria-expanded", "false")
        expect(page.get_by_test_id("wave-chart")).to_be_visible()
        snapshot(page, "wave-" + str(width))
        for selector in [".eeg-app", ".e-content", ".e-stage"]:
            assert page.locator(selector).evaluate("el => el.scrollWidth <= el.clientWidth + 1"), (
                width,
                selector,
            )
    if not btn(page, "新建项目").is_visible():
        btn(page, "切换资源栏").click()
    page.get_by_label("切换项目").select_option(label="未分组")
    expect(page.get_by_test_id("active-source")).not_to_have_text(filename)
    expect(page.get_by_test_id("workbench")).not_to_contain_text(filename)


def test_knowledge_drawer(page):
    from playwright.sync_api import expect

    idle(page)
    btn(page, "知识库").click()
    pane = page.get_by_role("dialog")
    if os.getenv("EEG_TEST_LOCAL_RAG") != "1":
        if os.getenv("EEG_TEST_RAG"):
            btn(page, "检查连接").click()
            if os.getenv("EEG_TEST_RAG") == "http://127.0.0.1:1":
                expect(pane.get_by_text("服务不可达", exact=True)).to_be_visible()
                page.keyboard.press("Escape")
                demo(page)
        else:
            expect(pane.get_by_text("知识库未配置", exact=True)).to_be_visible()
        return
    btn(page, "检查连接").click()
    expect(pane.get_by_text("服务可达", exact=True)).to_be_visible()
    btn(page, "Vinck 的 wPLI 文章").click()
    btn(page, "检索证据").click()
    doi = "10.1016/j.neuroimage.2011.01.055"
    expect(pane.get_by_role("link", name=doi).first).to_have_attribute("href", "https://doi.org/" + doi)
    pane.get_by_text("定位原始片段").first.click()
    expect(pane.get_by_text("片段编号", exact=False).first).to_be_visible()
    snapshot(page, "citations")
    pane.get_by_text("检索选项").click()
    page.get_by_label("来源", exact=True).fill("no-source")
    btn(page, "检索证据").click()
    expect(pane).to_contain_text("未找到相关片段")
    page.get_by_label("来源", exact=True).fill("eeg-workbench")
    btn(page, "预处理默认窗长和步长是多少秒？").click()
    btn(page, "检索证据").click()
    expect(pane).to_contain_text("预处理窗长与步长")
    btn(page, "查看已保存的引用").click()
    expect(page.locator("main.e-content")).to_contain_text("预处理窗长与步长")
    demo(page)
    btn(page, "功率谱").click()
    btn(page, "跨窗频谱统计").click()
    btn(page, "查方法依据").click()
    expect(pane.get_by_label("检索问题")).not_to_have_value("")
    btn(page, "检索证据").click()
    btn(page, "查看已保存的引用").click()
    btn(page, "返回关联结果").click()
    expect(page.locator("main.e-content")).to_contain_text("已关联的证据")


@pytest.fixture(scope="module")
def model_url():
    """OpenAI protocol double. No model weights, prompts or recordings leave loopback."""
    import json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path != "/v1/models":
                return self.send_error(404)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[{"id":"stub"},{"id":"alternate"},{"id":"stub"}]}')

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                return self.send_error(404)
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            end = "stop"
            reply = {"role": "assistant", "content": "模拟回复 · 已收到消息。"}
            if body["messages"][-1].get("content") == "Markdown 示例":
                reply["content"] = """### 实际主峰

* **50 Hz** · `EEG2`

> 需复核

| 采样率 |
| --- |
| 250 |

```text
**raw**
```

[资料](https://example.org/) [危险](javascript:alert(1))
<img src=x onerror=alert(1)> ![图片](https://example.org/pixel)
"""
            if body.get("tools"):
                transform = any(
                    m["role"] == "user" and "调用 transform_eeg" in m["content"]
                    for m in body["messages"]
                )
                if transform:
                    results = [m for m in body["messages"] if m["role"] == "tool"]
                    if len(results) == 3:
                        reply["content"] = "模拟回复 · 两次变换和对照已完成。"
                    else:
                        end = "tool_calls"
                        step = len(results)
                        name = "transform_eeg" if step < 2 else "compare_transforms"
                        args = (
                            {"source": "$input", "method": "fft", "channel": ["C4", "F3"][step]}
                            if step < 2 else {"left": "$E1.transform_ref", "right": "$E2.transform_ref"}
                        )
                        reply = {"role": "assistant", "content": "", "tool_calls": [{
                            "id": "spectral-" + str(step),
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)}
                        }]}
                elif body["messages"][-1]["role"] == "tool":
                    reply["content"] = "模拟回复 · 预处理工具已返回。"
                else:
                    end = "tool_calls"
                    reply = {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "synthetic-prep",
                                "type": "function",
                                "function": {
                                    "name": "preprocess_eeg",
                                    "arguments": json.dumps({"source": "$input", "use_ica": False}),
                                },
                            }
                        ],
                    }
            data = {
                "id": "offline",
                "model": "stub",
                "object": "chat.completion",
                "created": 1,
                "choices": [{"index": 0, "message": reply, "finish_reason": end}],
            }
            self.send_response(200)
            if body.get("stream"):
                self.send_header("Content-Type", "text/event-stream")
                if reply.get("tool_calls"):
                    reply["tool_calls"][0]["index"] = 0
                data["object"] = "chat.completion.chunk"
                data["choices"] = [{"index": 0, "delta": reply, "finish_reason": None}]
                msg = "data: " + json.dumps(data) + "\n\n"
                data["choices"] = [{"index": 0, "delta": {}, "finish_reason": end}]
                msg += "data: " + json.dumps(data) + "\n\ndata: [DONE]\n\n"
            else:
                self.send_header("Content-Type", "application/json")
                msg = json.dumps(data)
            self.end_headers()
            self.wfile.write(msg.encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Stub) as srv:
        worker = Thread(target=srv.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{srv.server_port}/v1"
        finally:
            srv.shutdown()
            worker.join(timeout=5)


def test_studio_brand(page, server):
    from playwright.sync_api import expect

    expect(page).to_have_title("BrainVela Studio")
    expect(page.locator(".e-brand")).to_contain_text("BrainVela Studio")
    expect(page.locator(".e-logo img")).to_have_attribute("src", "/public/brainvela.svg")
    assert page.locator(".e-logo img").evaluate("img => img.complete && img.naturalWidth > 0")
    response = page.request.get(server[0] + "/favicon")
    assert response.ok and b"BrainVela Studio" in response.body()


def test_assistant_markdown_survives_reload(page):
    from playwright.sync_api import expect

    btn(page, "助手").click()
    pane = page.get_by_role("dialog")
    pane.get_by_label("提问内容").fill("Markdown 示例")
    pane.get_by_role("button", name="发送", exact=True).click()
    reply = pane.locator(".e-turn.assistant").last
    expect(reply).to_contain_text("实际主峰", timeout=20000)
    for reload in (False, True):
        if reload:
            page.reload()
            btn(page, "助手").click(timeout=25000)
        expect(reply.locator("h3")).to_have_text("实际主峰")
        expect(reply.locator("li strong")).to_have_text("50 Hz")
        expect(reply.locator("li code")).to_have_text("EEG2")
        expect(reply.locator("table td")).to_have_text("250")
        expect(reply.locator("pre code")).to_have_text("**raw**")
        expect(reply.locator("blockquote")).to_contain_text("需复核")
        expect(reply.locator("a")).to_have_attribute("href", "https://example.org/")
        expect(reply.locator("img, script, iframe")).to_have_count(0)
        expect(reply).to_contain_text("<img")
        assert reply.evaluate("el => el.scrollWidth <= el.clientWidth + 1")


def test_agent_approval_survives_reload_and_restores_output(page):
    from playwright.sync_api import expect

    demo(page, "continuous")
    btn(page, "助手").click()
    pane = page.get_by_role("dialog")
    pane.get_by_label("提问内容").fill("测试对话")
    pane.get_by_label("提问内容").press("Control+Enter")
    expect(pane).to_contain_text("已收到消息", timeout=20000)
    pane.get_by_label("模式", exact=True).select_option("agent")
    expect(pane).to_contain_text("预处理需审批")
    pane.get_by_label("提问内容").fill("执行预处理")
    pane.get_by_role("button", name="发送", exact=True).click()
    confirmation = page.get_by_test_id("confirmation")
    expect(confirmation).to_contain_text("2 s / 2 s", timeout=30000)
    btn(page, "修改参数").click()
    pane.get_by_label("窗长 (s)", exact=True).fill("1.25")
    btn(page, "修改并重新审批").click()
    expect(confirmation).to_contain_text("1.25 s / 1.25 s")
    expect(confirmation).to_contain_text("1.248 s / 1.248 s")
    expect(confirmation).to_contain_text("修改前")
    snapshot(page, "edit-approval")
    btn(page, "稍后处理").click()
    idle(page)
    page.reload()
    expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
    btn(page, "任务与审批").click()
    btn(page, "审批参数").click()
    expect(confirmation).to_contain_text("1.25 s / 1.25 s")
    btn(page, "批准运行").click()
    expect(pane).to_contain_text("预处理工具已返回", timeout=45000)
    page.keyboard.press("Escape")
    expect(page.get_by_test_id("active-source")).to_contain_text("_preprocessed.npz")
    expect(page.locator(".e-metadata")).to_contain_text("1.248 s / 窗")
    btn(page, "结果").click()
    row = page.locator(".e-open-result").filter(has_text="Agent").filter(has_text="预处理").first
    expect(row).to_contain_text("Agent")
    row.click()
    btn(page, "返回原始").click()
    expect(page.get_by_test_id("active-source")).to_have_text("synthetic_continuous.npz")


def test_saved_signal_shared_scale_and_parameters_layout(page):
    from playwright.sync_api import expect

    demo(page)
    btn(page, "功率谱").click()
    page.get_by_label("分贝").check()
    btn(page, "固定视图").click()
    idle(page)
    btn(page, "下一窗").click()
    expect(page.get_by_test_id("window-count")).to_have_text("2 / 5")
    btn(page, "固定视图").click()
    idle(page)
    btn(page, "结果").click()
    saved = page.locator(".e-result").filter(has=page.get_by_test_id("saved-view"))
    saved.nth(0).get_by_role("checkbox").check()
    saved.nth(1).get_by_role("checkbox").check()
    btn(page, "并排查看").click()
    expect(page.get_by_test_id("psd-chart")).to_have_count(2)
    expect(page.get_by_text("统一刻度", exact=True)).to_be_visible()
    expect(page.locator(".e-twins")).to_contain_text("dB re")
    snapshot(page, "pinned-spectrum")
    btn(page, "文件").click()
    demo(page, "continuous")
    btn(page, "预处理").click()
    expect(page.get_by_test_id("input-preview")).to_be_visible()
    btn(page, "建议参数").click()
    btn(page, "填入建议，暂不执行").click()
    snapshot(page, "parameters")
    page.get_by_label("带通下限 (Hz)", exact=True).fill("55")
    expect(btn(page, "预览参数")).to_be_disabled()
    expect(page.get_by_label("带通上限 (Hz)", exact=True)).to_have_attribute("aria-invalid", "true")
    expect(page.get_by_text("带通上限必须大于下限。")).to_be_visible()
    btn(page, "恢复默认").click()
    expect(page.get_by_label("带通下限 (Hz)", exact=True)).to_have_value("0.5")


def test_missing_coordinates_single_channel_and_keyboard(page, server):
    import numpy as np
    from playwright.sync_api import expect

    demo(page, "continuous")
    btn(page, "脑地形图").click()
    expect(page.locator(".e-content")).to_contain_text("坐标")
    btn(page, "波形").click()
    expect(page.get_by_test_id("wave-chart")).to_be_visible()
    x = np.linspace(0, 8, 1000)
    np.savez(server[1] / "data" / "single.npz", data=np.sin(x).reshape(2, 1, 500), sfreq=250)
    btn(page, "浏览目录").focus()
    page.keyboard.press("Enter")
    page.get_by_role("dialog").get_by_text("single.npz", exact=True).click()
    expect(page.get_by_test_id("active-source")).to_have_text("single.npz")
    expect(page.get_by_test_id("wave-chart")).to_be_visible()
    btn(page, "连接矩阵").click()
    expect(page.locator(".e-content")).to_contain_text("至少需要两个通道")
    expect(btn(page, "固定视图")).to_be_disabled()
    btn(page, "功率谱").click()
    expect(page.get_by_test_id("psd-chart")).to_be_visible()
    btn(page, "切换大图").click()
    page.keyboard.press("Escape")
    expect(btn(page, "助手")).to_be_visible()
    btn(page, "特征").click()
    expect(btn(page, "计算连接矩阵")).to_be_disabled()
    expect(btn(page, "计算频谱")).to_be_enabled()
    expect(page.locator(".e-content")).to_contain_text("至少需要两个通道才能计算连接")


def test_connection_threshold_persists_and_mean_uses_core(page):
    from playwright.sync_api import expect

    demo(page)
    btn(page, "连接矩阵").click()
    threshold = page.get_by_label("最小绝对连接值", exact=True)
    threshold.focus()
    threshold.press("Home")
    threshold.press("ArrowRight")
    expect(threshold).to_have_value("0.05")
    btn(page, "固定视图").click()
    idle(page)
    btn(page, "跨窗 Pearson 均值").click()
    expect(page.get_by_test_id("fc-chart")).to_be_visible()
    expect(page.get_by_text("pearson ·", exact=False).first).to_be_visible()
    btn(page, "结果").click()
    page.get_by_test_id("saved-view").filter(has_text="连接矩阵").first.click()
    expect(threshold).to_have_value("0.05")
    btn(page, "联动双通道波形").click()
    expect(page.get_by_test_id("wave-chart")).to_be_visible()


def test_qc_settings_and_native_status(page):
    from playwright.sync_api import expect

    demo(page)
    btn(page, "通道质控").click()
    expect(page.get_by_test_id("qc-table")).to_be_visible()
    idle(page)
    btn(page, "设置阈值").click()
    pane = page.get_by_role("dialog")
    pane.get_by_label("最大窗口数").fill("2")
    pane.get_by_label("高幅阈值 (µV)").fill("70")
    btn(page, "按此设置筛查").click()
    expect(page.get_by_text("取开头至多 2 窗", exact=False)).to_be_visible()
    btn(page, "原生聊天").click()
    editor = page.locator("#chat-input")
    editor.fill("/status")
    editor.press("Enter")
    expect(
        page.get_by_text("Session", exact=False).filter(has_text="synthetic_TDBRAIN.npz").last
    ).to_be_visible()
    btn(page, "返回 BrainVela 工作台").click()
    expect(page.get_by_test_id("active-source")).to_have_text("synthetic_TDBRAIN.npz")
    idle(page)


def test_zoom_reloads_visible_samples_and_restores_panned_view(page):
    from playwright.sync_api import expect

    demo(page, "continuous")
    chart = page.get_by_test_id("wave-chart")
    expect(chart).to_contain_text("1000 点 / 通道")
    btn(page, "时间放大").click()
    expect(chart).to_contain_text("0 – 5 s")
    btn(page, "时间放大").click()
    expect(chart).to_contain_text("626 点 / 通道")
    position = page.get_by_label("波形平移", exact=True)
    position.press("End")
    expect(chart).to_contain_text("7.5 – 10 s")
    expect(chart).to_contain_text("625 点 / 通道")
    btn(page, "固定视图").click()
    idle(page)
    btn(page, "时间缩小").click()
    expect(chart).to_contain_text("5 – 10 s")
    btn(page, "结果").click()
    page.get_by_test_id("saved-view").filter(has_text="波形").first.click()
    expect(chart).to_contain_text("7.5 – 10 s")
    expect(chart).to_contain_text("625 点 / 通道")
    expect(position).to_have_value("1")
    chart.locator("svg[role=img]").hover()
    expect(chart).to_contain_text("s ·")
    snapshot(page, "zoom")


def test_pan_clips_only_at_boundary_and_show_short_tail(page, server):
    import numpy as np
    from playwright.sync_api import expect

    def open_record(filename, x):
        np.savez(
            server[1] / "data" / filename,
            data=x[None, :],
            sfreq=200,
            channel_names=["Fz"],
            data_unit="uV",
        )
        btn(page, "浏览目录").click()
        page.get_by_role("dialog").get_by_text(filename, exact=True).click()
        expect(page.get_by_test_id("active-source")).to_have_text(filename)
        expect(page.get_by_test_id("wave-chart")).to_be_visible()
        for factor in (2, 4, 8):
            btn(page, "时间放大").click()
            expect(page.get_by_test_id("time-zoom")).to_have_text(f"{factor}×")
            idle(page)

    idle(page)
    open_record("tiny-view.npz", np.sin(np.arange(16)))
    slider = page.get_by_label("波形平移", exact=True)
    slider.press("ArrowRight")
    idle(page)
    expect(slider).to_have_value("0.001")
    wave = page.get_by_test_id("wave-chart")
    # 16 samples, 8x, shift 0.014 sample. Keep 0 and 3 for proper clipping.
    points = wave.locator("svg polyline").first.get_attribute("points").split()
    assert len(points) == 4
    assert (
        float(points[0].split(",")[0]) < 48
        and float(points[-1].split(",")[0]) > wave.bounding_box()["width"]
    )
    open_record("two-point-tail.npz", np.sin(np.arange(2002)))
    btn(page, "下一窗").click()
    expect(wave).to_contain_text("2 点 / 通道")
    expect(btn(page, "时间放大")).to_be_disabled()
    expect(page.get_by_label("波形平移", exact=True)).to_have_count(0)
    assert len(wave.locator("svg polyline").first.get_attribute("points").split()) == 2


def test_wave_scales_keep_offsets_spikes_and_flat_channels_distinct(page, server):
    import hashlib

    import numpy as np
    from playwright.sync_api import expect

    # Entire cycles with a known median. A single extreme peak in the second
    # half must not hide the oscillation on that channel or on its neighbours.
    phase = np.arange(800) % 40
    wave = np.sin(2 * np.pi * phase / 40)
    window = np.stack([10000 + 8 * wave, 0.03 * wave, np.full_like(wave, 500000), 4 * wave])
    window[3, 600] = 40000
    path = server[1] / "data" / "offsets.npz"
    np.savez(
        path,
        data=np.stack([window, window / 2]),
        channel_names=["F3", "F4", "C3", "C4"],
        sfreq=400,
        data_unit="uV",
    )
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    idle(page)
    btn(page, "浏览目录").click()
    page.get_by_role("dialog").get_by_text(path.name, exact=True).click()
    expect(page.get_by_test_id("active-source")).to_have_text(path.name)
    chart = page.get_by_test_id("wave-chart")
    expect(chart).to_be_visible(timeout=30000)
    idle(page)

    def height(i):
        points = chart.locator("svg polyline").nth(i).get_attribute("points").split()
        # Ignore the inserted peak. Measure the visible oscillation in pixels.
        ys = [float(p.split(",")[1]) for p in points[:400]]
        return max(ys) - min(ys)

    assert height(0) > 40 and height(1) > 40 and height(3) > 40
    assert height(2) == 0
    scale = page.get_by_label("波形比例", exact=True)
    expect(scale).to_have_value("channel")
    expect(chart).to_contain_text("全窗峰峰值 16 µV")
    expect(chart).to_contain_text("中线 10000 µV")
    expect(chart).to_contain_text("平坦通道 · C3")
    expect(chart).to_contain_text("显示超限 · C4")
    expect(chart.get_by_test_id("wave-range")).to_have_text("量程 ±9.6 µV")
    snapshot(page, "wave-offsets")
    btn(page, "C4").click()
    svg = chart.locator("svg[role=img]")
    x = float(chart.locator("svg polyline").last.get_attribute("points").split()[600].split(",")[0])
    svg.hover(position={"x": x, "y": 130})
    expect(chart).to_contain_text("1.5 s · 40000 µV")
    btn(page, "时间放大").click()
    expect(chart).to_contain_text("0 – 1 s")
    expect(chart).not_to_contain_text("显示超限")
    assert height(3) > 40
    page.get_by_label("波形平移", exact=True).press("End")
    expect(chart).to_contain_text("1 – 2 s")
    expect(chart).to_contain_text("显示超限 · C4")
    scale.select_option("raw")
    assert height(0) < 0.1
    expect(chart).to_contain_text("中线 0 µV")
    scale.select_option("common")
    assert height(1) < 1
    expect(chart.get_by_test_id("wave-range")).to_have_text("量程 ±4.8 µV")
    btn(page, "固定视图").click()
    idle(page)
    expect(page.locator(".e-error")).to_have_count(0)
    btn(page, "下一窗").click()
    expect(page.get_by_test_id("window-count")).to_have_text("2 / 2")
    scale.select_option("channel")
    btn(page, "固定视图").click()
    idle(page)
    btn(page, "结果").click()
    saved = (
        page.locator(".e-result")
        .filter(has_text="offsets.npz")
        .filter(has=page.get_by_test_id("saved-view"))
    )
    expect(saved).to_have_count(2)
    for i in range(2):
        saved.nth(i).get_by_role("checkbox").check()
    btn(page, "并排查看").click()
    expect(chart).to_have_count(2)
    ranges = chart.get_by_test_id("wave-range")
    expect(ranges).to_have_count(2)
    assert ranges.nth(0).inner_text() == ranges.nth(1).inner_text()
    snapshot(page, "wave-common")
    page.get_by_label("统一刻度").uncheck()
    assert ranges.nth(0).inner_text() != ranges.nth(1).inner_text()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_zero_wave_and_gain_use_finite_coordinates_at_phone_width(page, server):
    import numpy as np
    from playwright.sync_api import expect

    path = server[1] / "data" / "zero-uv.npz"
    np.savez(path, data=np.zeros((1, 1, 500)), channel_names=["Fz"], sfreq=250, data_unit="uV")
    idle(page)
    btn(page, "浏览目录").click()
    page.get_by_role("dialog").get_by_text(path.name, exact=True).click()
    expect(page.get_by_test_id("active-source")).to_have_text(path.name)
    chart = page.get_by_test_id("wave-chart")
    expect(chart).to_be_visible(timeout=30000)
    page.set_viewport_size({"width": 390, "height": 844})
    expect(chart).to_contain_text("平坦通道 · Fz")
    expect(chart).to_contain_text("中线 0 µV")
    expect(chart).to_contain_text("全窗峰峰值 0 µV")
    expect(chart.get_by_test_id("wave-range")).to_have_text("量程 ±0.5 µV")
    page.get_by_label("增益", exact=True).select_option("4")
    for mode in ("channel", "common", "raw"):
        page.get_by_label("波形比例", exact=True).select_option(mode)
        expect(chart.get_by_test_id("wave-range")).to_have_text("量程 ±0.125 µV")
        expect(chart).not_to_contain_text("显示超限")
        points = chart.locator("svg polyline").get_attribute("points").split()
        y = {float(p.split(",")[1]) for p in points}
        assert len(y) == 1 and np.isfinite(next(iter(y)))
    assert chart.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
    snapshot(page, "wave-zero-mobile")


def test_continuous_overview_separates_eeg_preview_from_full_inspection(page, server):
    import hashlib

    import numpy as np
    from playwright.sync_api import expect
    from scipy.io import savemat

    folder = server[1] / "data"
    header = folder / "overview.set"
    binary = folder / "overview.fdt"
    mat = folder / "struct.mat"
    sine = np.sin(2 * np.pi * np.arange(3008) / 32)
    records = np.stack([10000 + 8 * sine, 50000 + sine, -6 * sine])
    records.T.astype("<f4").tofile(binary)
    labels = np.array(
        [("F3", "EEG"), ("VEOG", "EOG"), ("Cz", "EEG")],
        dtype=[("labels", "O"), ("type", "O")],
    )
    eeg = {
        "data": binary.name,
        "srate": 128,
        "pnts": 3008,
        "nbchan": 3,
        "trials": 1,
        "chanlocs": labels,
    }
    savemat(header, {"EEG": eeg}, appendmat=False)
    savemat(mat, {"EEG": {"data": records[:1, :1000], "srate": 250, "chanlocs": [{"labels": "Pz"}]}})
    original = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (header, binary, mat)}

    def overview(p):
        idle(page)
        btn(page, "浏览目录").click()
        page.get_by_role("dialog").get_by_text(p.name, exact=True).click()
        expect(page.get_by_test_id("active-source")).to_have_text(p.name)
        expect(page.get_by_test_id("wave-chart")).to_be_visible(timeout=30000)
        idle(page)
        btn(page, "记录信息").click()
        table = page.get_by_test_id("record-overview")
        expect(table).not_to_contain_text("请检查记录")
        return table

    table = overview(header)
    expect(table).to_contain_text("EEG 预览通道")
    expect(table).to_contain_text("2 × 3008")
    expect(table).to_contain_text("128 Hz")
    expect(table).to_contain_text("23.5 s")
    expect(table).to_contain_text("F3 · Cz")
    expect(table).not_to_contain_text("VEOG")
    snapshot(page, "wave-set-overview")
    btn(page, "检查记录").click()
    expect(btn(page, "全部结果")).to_be_visible()
    btn(page, "记录信息").click()
    expect(table).to_contain_text("完整记录通道")
    expect(table).to_contain_text("3 × 3008")
    expect(table).to_contain_text("F3 · VEOG · Cz")
    btn(page, "通道质控").click()
    qc = page.get_by_test_id("qc-table")
    expect(qc).to_be_visible(timeout=30000)
    expect(qc).to_contain_text("中位数 (µV)")
    expect(qc).to_contain_text("去中位峰值 (µV)")
    row = qc.get_by_role("row").filter(has_text="F3")
    expect(row.get_by_role("cell", name="10000", exact=True)).to_be_visible()
    expect(row.get_by_role("cell", name="8", exact=True)).to_be_visible()
    expect(qc).not_to_contain_text("VEOG")
    expect(page.get_by_text("已排除辅助通道 · VEOG")).to_be_visible()
    snapshot(page, "wave-set-qc")
    table = overview(mat)
    expect(table).to_contain_text("1 × 1000")
    expect(table).to_contain_text("250 Hz")
    expect(table).to_contain_text("4 s")
    expect(table).to_contain_text("Pz")
    expect(table).not_to_contain_text("F3")
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in original} == original


def test_upload_lemon_raw_archive_and_open_brainvision_preview(page, server, tmp_path):
    import hashlib
    import io
    import tarfile

    import numpy as np
    from playwright.sync_api import expect

    name = "sub-123456"
    path = tmp_path / f"{name}.tar.gz"
    header = (
        "Brain Vision Data Exchange Header File Version 1.0\n"
        "[Common Infos]\nCodepage=UTF-8\n"
        f"DataFile={name}.eeg\nMarkerFile={name}.vmrk\n"
        "DataFormat=BINARY\nDataOrientation=MULTIPLEXED\n"
        "NumberOfChannels=2\nSamplingInterval=4000\n"
        "[Binary Infos]\nBinaryFormat=INT_16\n[Channel Infos]\n"
        "Ch1=Fz,,1,uV\nCh2=Pz,,1,uV\n"
    )
    markers = (
        "Brain Vision Data Exchange Marker File, Version 1.0\n"
        f"[Common Infos]\nCodepage=UTF-8\nDataFile={name}.eeg\n"
        "[Marker Infos]\nMk1=Stimulus,S  1,101,1,0\n"
    )
    wave = np.rint(np.sin(np.arange(1250) * np.pi / 10) * 8)
    data = np.column_stack([wave + 3000, -wave]).astype("<i2").tobytes()
    members = {"vhdr": header.encode(), "vmrk": markers.encode(), "eeg": data}
    with tarfile.open(path, "w:gz") as bundle:
        for ext, content in members.items():
            part = tarfile.TarInfo(f"{name}/RSEEG/{name}.{ext}")
            part.size = len(content)
            bundle.addfile(part, io.BytesIO(content))
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    idle(page)
    with page.expect_file_chooser() as chooser:
        btn(page, "上传 EEG").click()
    chooser.value.set_files(path)
    expect(page.get_by_test_id("active-source")).to_have_text(f"{name}.vhdr", timeout=30000)
    chart = page.get_by_test_id("wave-chart")
    expect(chart).to_be_visible(timeout=30000)
    expect(chart).to_contain_text("全窗峰峰值 16 µV")
    expect(chart).to_contain_text("中线 3000 µV")
    btn(page, "记录信息").click()
    overview = page.get_by_test_id("record-overview")
    expect(overview).to_contain_text("Fz · Pz")
    expect(overview).to_contain_text("250 Hz")
    expect(overview).to_contain_text("5 s")
    unpacked = server[1] / "analysis" / "uploads"
    assert all(list(unpacked.rglob(f"{name}.{ext}")) for ext in members)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_egi_missing_calibration_keeps_trigger_out_of_waveform(page, server):
    import hashlib
    import struct

    import numpy as np
    from playwright.sync_api import expect

    path = server[1] / "data" / "uncalibrated.raw"
    counts = np.arange(1024) % 32 - 16
    frames = np.column_stack([counts, -counts, np.arange(1024) == 256]).astype(">f4")
    header = struct.pack(">i6hi5hih", 4, 2026, 1, 1, 1, 0, 0, 0, 128, 2, 1, 0, 0, 1024, 1)
    path.write_bytes(header + b"stim" + frames.tobytes())
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    idle(page)
    btn(page, "浏览目录").click()
    page.get_by_role("dialog").get_by_text(path.name, exact=True).click()
    expect(page.get_by_test_id("active-source")).to_have_text(path.name)
    chart = page.get_by_test_id("wave-chart")
    expect(chart).to_be_visible(timeout=30000)
    expect(chart.locator("svg polyline")).to_have_count(2)
    expect(chart).to_contain_text("全窗峰峰值 31 µV")
    expect(page.locator(".e-metadata")).to_contain_text("校准待核对")
    btn(page, "记录信息").click()
    overview = page.get_by_test_id("record-overview")
    expect(overview).to_contain_text("E1 · E2")
    expect(overview).to_contain_text("1 µV")
    expect(overview).to_contain_text("默认不按事件自动分段")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_local_model_selection(page):
    from playwright.sync_api import expect
    idle(page)
    btn(page, "助手").click()
    models = page.get_by_label("本地模型", exact=True)
    expect(models.locator("option")).to_have_count(2)
    cloud = page.get_by_label("DeepSeek API", exact=True)
    cloud.select_option("deepseek-flash")
    expect(page.get_by_role("dialog")).to_contain_text("云端 · deepseek-flash")
    expect(models).to_have_value("")
    models.select_option("alternate")
    idle(page)
    page.reload()
    idle(page)
    btn(page, "助手").click()
    expect(models).to_have_value("alternate")
    btn(page, "刷新模型").click()
    expect(models.locator("option")).to_have_count(2)
    models.select_option("stub")
    idle(page)


@pytest.mark.parametrize("width", [1440, 390, 320])
def test_workbench_control_and_dialog_alignment(page, width):
    """Measure actual controls, not their taller labels, at desktop and phone sizes."""
    from playwright.sync_api import expect

    def aligned(left, right):
        a, b = left.bounding_box(), right.bounding_box()
        assert a and b
        assert abs(a["y"] - b["y"]) <= 1 and abs(a["height"] - b["height"]) <= 1
        assert a["x"] + a["width"] <= b["x"] < width
        assert b["x"] + b["width"] <= width

    def dialog_edges():
        head, body = page.locator(".e-dialog-head h2"), page.locator(".e-dialog-body > :first-child")
        expect(body).to_be_visible()
        assert abs(head.bounding_box()["x"] - body.bounding_box()["x"]) <= 1
        assert page.locator(".e-dialog-body").evaluate("el => el.scrollWidth <= el.clientWidth")
        page.keyboard.press("Escape")

    idle(page)
    btn(page, "浏览目录").click()
    search = page.get_by_label("搜索目录", exact=True)
    expect(search).to_be_visible()
    page.set_viewport_size({"width": width, "height": 780})
    aligned(search, btn(page, "搜索"))
    dialog_edges()
    btn(page, "助手").click()
    models = page.get_by_label("本地模型", exact=True)
    expect(models).to_be_visible()
    aligned(models, btn(page, "刷新模型"))
    dialog_edges()
    btn(page, "知识库").click()
    dialog_edges()
    btn(page, "记录对比").click()
    field = page.get_by_label("每份抽窗上限", exact=True)
    action = page.locator(".e-limited-action button")
    expect(field).to_be_visible()
    if width > 405:
        aligned(field, action)
    else:
        a, b = field.bounding_box(), action.bounding_box()
        assert abs(a["width"] - b["width"]) <= 1 and a["y"] + a["height"] <= b["y"]
