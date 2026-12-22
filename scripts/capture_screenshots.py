"""Capture real 1440x900 screenshots of all 14 CryptoQuant Streamlit pages."""

from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT_DIR = Path(__file__).resolve().parents[1] / "screenshots"
OUT_DIR.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BASE = "http://127.0.0.1:8501"

PAGES = [
    ("01_executive_overview.png", "/Executive_Overview"),
    ("02_market_intelligence.png", "/Market_Intelligence"),
    ("03_liquidity_intelligence.png", "/Liquidity_Intelligence"),
    ("04_execution_simulator.png", "/Execution_Simulator"),
    ("05_exchange_comparison.png", "/Exchange_Comparison"),
    ("06_smart_order_routing.png", "/Smart_Order_Routing"),
    ("07_transaction_cost_analysis.png", "/Transaction_Cost_Analysis"),
    ("08_portfolio_risk.png", "/Portfolio_Risk"),
    ("09_strategy_backtesting.png", "/Strategy_Backtesting"),
    ("10_market_regimes.png", "/Market_Regimes"),
    ("11_anomaly_detection.png", "/Anomaly_Detection"),
    ("12_reports_exports.png", "/Reports"),
    ("13_system_health.png", "/System_Health"),
    ("14_methodology.png", "/Methodology"),
]


def _wait_ready(page, timeout_s: float = 20.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            running = page.locator('[data-testid="stStatusWidget"]').count()
            has_content = page.locator('[data-testid="stAppViewContainer"]').count() > 0
            if has_content and running == 0:
                break
        except Exception:
            pass
        time.sleep(0.4)
    time.sleep(1.8)


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page = context.new_page()
        for fname, route in PAGES:
            url = f"{BASE}{route}"
            page.goto(url, wait_until="networkidle", timeout=30000)
            _wait_ready(page)
            out_path = OUT_DIR / fname
            page.screenshot(path=str(out_path), full_page=False)
            print(f"Captured {out_path.name} ({out_path.stat().st_size // 1024} KB)")
        browser.close()


if __name__ == "__main__":
    main()
