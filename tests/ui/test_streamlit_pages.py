"""UI smoke validation tests using Streamlit AppTest across app.py and multipage modules."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

PAGES_DIR = Path(__file__).resolve().parents[2] / "pages"


def test_main_app_renders_without_exception():
    at = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "app.py"), default_timeout=25)
    at.run()
    assert len(at.exception) == 0


@pytest.mark.parametrize("page_file", sorted(PAGES_DIR.glob("*.py")))
def test_every_page_renders_in_offline_mode(page_file: Path):
    at = AppTest.from_file(str(page_file), default_timeout=30)
    at.run()
    assert len(at.exception) == 0, f"{page_file.name} raised: {at.exception}"
