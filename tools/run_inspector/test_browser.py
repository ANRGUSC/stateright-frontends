"""Exercise actual click paths after playwright install chromium."""
from pathlib import Path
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
    browser.close()
