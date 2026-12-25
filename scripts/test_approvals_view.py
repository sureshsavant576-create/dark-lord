#!/usr/bin/env python3
"""
Manual browser smoke check for the approvals view (NOT part of the pytest
suite - the name is historical; it lives in scripts/, not tests/).

Requires Playwright, which is intentionally not in requirements.txt:
    pip install playwright && playwright install chromium

Usage (backend must already be running):
    python scripts/test_approvals_view.py [base_url]   # default http://127.0.0.1:8000

Note: the DOM selectors below (#btn-topbar-auth, #modal-auth,
#approvals-tbody) target the legacy static dashboard in
backend/app/static/; update them if that UI changes.
"""
import sys


def main() -> None:
    base_url = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright is not installed. Run: pip install playwright && playwright install chromium")
        raise SystemExit(2)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(f"{base_url}/dashboard", wait_until="domcontentloaded")
        page.click("#btn-topbar-auth")
        page.wait_for_selector("#modal-auth", state="visible")
        page.click("button:has-text('1-Click Instant Judge Login')")
        page.wait_for_timeout(1000)
        page.evaluate("navigateToPage('approvals')")
        page.wait_for_timeout(2500)
        html = page.inner_html("#approvals-tbody")
        print("HTML length:", len(html))
        print("HTML content:", html[:200])
        print("Button count:", page.locator("#approvals-tbody button").count())
        browser.close()


if __name__ == "__main__":
    main()
