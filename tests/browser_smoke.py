"""Optional: install playwright and run python -m tests.browser_smoke with Chrome."""

import json
import tempfile
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from raglens import RAGLens
from raglens.report import asset
from raglens.server import Workbench


def check(url, tmp):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        errors = []
        page.on("pageerror", lambda ex: errors.append(str(ex)))
        page.goto(url)
        el = page.locator
        expect(el("#rows tr")).to_have_count(12)
        Path("reports").mkdir(exist_ok=True)
        page.screenshot(path="reports/health.png")
        el("#filter").select_option("signal")
        expect(el("#rows tr")).to_have_count(1)
        el("#rows tr").first.click()
        expect(el("#drawer")).to_contain_text("待复核信号")
        page.keyboard.press("Escape")
        el("#live").click()
        expect(el("#empty")).to_be_visible()
        el("#send").click()
        expect(el("#rows")).to_contain_text("向量检索如何去重")
        expect(el("#rows")).to_contain_text("引用越界")
        r = page.request.post(
            url + "/api/v1/traces", data={"query": "auto-update", "retrieved": ["x"]}
        )
        assert r.status == 201
        expect(el("#rows")).to_contain_text("auto-update", timeout=6000)
        with page.expect_download() as d:
            el("#jsonl").click()
        raw = tmp / "live.jsonl"
        d.value.save_as(raw)
        el("#home").click()
        el("#import").click()
        el("#file").set_input_files(raw)
        el("#submit").click()
        expect(el("#rows tr")).to_have_count(2)
        with page.expect_download() as d:
            el("#save").click()
        frozen = tmp / "health.html"
        d.value.save_as(frozen)
        page.goto(frozen.as_uri())
        expect(el("#rows")).to_contain_text("auto-update")
        expect(el("#nav")).to_be_hidden()
        lens = RAGLens()
        lens.rule("few_hits", title="候选不足", advice="<b>检查上游</b>")(lambda row: True)
        lens.record("How?", ["a"])
        page.goto(lens.save_html(tmp / "plugin.html").as_uri())
        el("#filter").select_option("custom.few_hits")
        el("#rows tr").first.click()
        expect(el("#drawer")).to_contain_text("候选不足")
        expect(el("#drawer")).to_contain_text("<b>检查上游</b>")
        page.keyboard.press("Escape")
        page.goto(url)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth<=390")
        page.set_viewport_size({"width": 1440, "height": 960})
        el("#labeled").click()
        expect(el("#tune")).to_be_visible()
        page.screenshot(path="reports/workbench.png")
        el("#tune").select_option("1")
        expect(el("#cards")).to_contain_text("66.7%")
        expect(el("#cards")).to_contain_text("75%")
        el("#tune").select_option("3")
        expect(el("#cards")).to_contain_text("83.3%")
        el("[data-filter=rerank]").click()
        expect(el("#rows tr")).to_have_count(1)
        el("#rows tr").first.click()
        expect(el("#drawer")).to_contain_text("dedup")
        page.keyboard.press("Escape")
        el("#filter").select_option("regressed")
        expect(el("#rows tr")).to_have_count(3)
        el("#import").click()
        current = tmp / "current.jsonl"
        current.write_text("invalid", encoding="utf8")
        el("#file").set_input_files(current)
        el("#submit").click()
        expect(el("#error")).to_contain_text("line 1")
        row = json.loads(asset("demo.jsonl").splitlines()[0])
        row["query"] = "</script><img src=x onerror=alert(1)>"
        current.write_text(json.dumps(row), encoding="utf8")
        el("#file").set_input_files(current)
        el("#submit").click()
        expect(el("#rows tr")).to_have_count(1)
        expect(el("#rows img")).to_have_count(0)
        expect(el("#rows")).to_contain_text(row["query"])
        with page.expect_download() as d:
            el("#save").click()
        offline = tmp / "report.html"
        d.value.save_as(offline)
        page.goto(offline.as_uri())
        expect(el("#import")).to_be_hidden()
        expect(el("#rows")).to_contain_text(row["query"])
        el("#rows tr").first.click()
        expect(el("#drawer")).to_contain_text("weights")
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth<=390")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        Workbench(("127.0.0.1", 0)) as server,
    ):
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            check(f"http://127.0.0.1:{server.server_port}", Path(tmp))
            print("Browser checks passed")
        finally:
            server.shutdown()
