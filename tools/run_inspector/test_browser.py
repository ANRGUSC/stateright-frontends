"""Exercise actual click paths after playwright install chromium."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(Path(__file__).with_name("index.html").resolve().as_uri())
    page.get_by_role("button", name="Example run").click()
    assert "4" in page.locator("#metrics").inner_text()
    page.locator("#nav").get_by_role("button", name="Requirements", exact=False).click()
    page.get_by_role("button", name="Requirement 5", exact=True).click()
    assert "recognized CTL fragment" in page.locator("#property-detail").inner_text()
    assert "Strong:" in page.locator("#property-detail").inner_text()
    page.locator("#nav").get_by_role("button", name="State space", exact=False).click()
    page.get_by_role("button", name="[1] drop S2").click()
    assert "State S2" in page.locator("#content").inner_text()
    page.locator("#nav").get_by_role("button", name="Findings & evidence", exact=False).click()
    page.get_by_role("button", name="Inspect evidence", exact=True).first.click()
    page.get_by_role("button", name="Next", exact=True).click()
    assert "accept stale ack" in page.locator(".tracepoint").inner_text()
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#nav").get_by_role("button", name="Overview", exact=False).click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    # A live server serves events appended after the browser loads.
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / "live.jsonl"
        server = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("serve.py")), str(log), "--port", "0"],
            stdout=subprocess.PIPE, text=True)
        try:
            url = server.stdout.readline().split("Run inspector: ", 1)[1].strip()
            page.goto(url)
            def event(stage, status, data, backend="stateright-tl"):
                with log.open("a") as f:
                    f.write(json.dumps({"format":"modelcheck-run/1","time_ms":0,
                        "backend":backend,"process":1,"stage":stage,"status":status,
                        "data":data}) + "\n")
            event("repository","done",{"repository":"Live fixture"},"orchestrator")
            event("properties","done",{"request":{"mode":"Terminal","initial":[0],
                "limits":{},"nodes":[{"op":"state","name":"healthy"}],
                "queries":[{"kind":"invariant","root":0,"fair":[]}]}})
            event("explore","running",{"received_rows":1,"discovered_ids":1,
                "preview_limit":128,"preview":[{"id":0,"truth":[0],"actions":[],"omitted_actions":0}]})
            page.wait_for_function("document.querySelector('#runTitle').textContent==='Live fixture'")
            page.locator("#nav").get_by_role("button",name="State space",exact=False).click()
            assert "Bounded preview" in page.locator("#content").inner_text()
            event("explore","done",{"stats":{"states":1,"edges":1,"depth":0}})
            event("check","running",{"query_index":0})
            page.locator("#nav").get_by_role("button",name="Checking",exact=False).click()
            page.wait_for_function("document.querySelector('#content').textContent.includes('Checking now')")
            event("check","result",{"query_index":0,"result":{"verdict":"Verified"}})
            event("complete","done",{"report":{"backend":"stateright-tl",
                 "complete":{"states":1,"edges":1,"depth":0},"results":[{"verdict":"Verified"}]}})
            page.wait_for_function("document.querySelector('#nav .stage:last-child').classList.contains('done')")
            assert "Verified" in page.locator("#content").inner_text()
        finally:
            server.terminate()
            server.wait(timeout=5)
    assert not errors, errors
    browser.close()
