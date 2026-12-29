"""Check the three exported pages from check_explorer_reorg.py using Chromium."""
from pathlib import Path
from playwright.sync_api import sync_playwright

if not __debug__:
    raise RuntimeError("Assertions required")
line, = [s for s in Path("check.log").read_text().splitlines() if "PASS height 104" in s]
old, new = line.split()[-2:]
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for width in (360, 1366):
        page = browser.new_page(viewport=dict(width=width, height=900), offline=True)
        for height in (102, 103, 104):
            page.goto(Path(f"block-{height}.html").resolve().as_uri())
            for query, expected in [(old, int(height == 102)), (new.upper(), int(height > 102)),
                                    ("102", 1), ("", height+1)]:
                page.fill("input", query)
                rows = page.locator("details:visible")
                assert rows.count() == expected
                if expected == 1:
                    assert rows.first.get_attribute("data-height") == "102"
                    assert rows.first.get_attribute("open") is not None
                    assert f"{height-101} confirmation" in rows.first.inner_text()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print(width, height, "PASS")
        page.close()
    browser.close()
