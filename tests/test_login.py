"""muse-mcp-login starts a real Chrome and gives up cleanly when nobody logs in."""
import pytest

from musemcp import login

pytestmark = pytest.mark.live


def test_login_times_out_without_saving(tmp_path, monkeypatch):
    pytest.importorskip("playwright")
    target = tmp_path / "cookies.json"
    monkeypatch.setattr(login, "COOKIE_FILE", target)
    assert login.main(["--timeout", "8", "--headless"]) == 1
    assert not target.exists()
