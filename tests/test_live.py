"""Startup + real-API tests (need network). Offline only: uv run pytest -m "not live"."""
import asyncio
import json
import os

import pytest

from musemcp import server
from musemcp.licenses import allowed
from musemcp.sources import free
from musemcp.sources.pinterest import Pinterest, PinterestError

pytestmark = pytest.mark.live
TOOLS = {"inspire", "free_images", "pinterest_boards", "pinterest_board", "pinterest_related", "view", "palette",
         "free_alternatives", "save"}


def call(name, **args):
    res = asyncio.run(server.mcp.call_tool(name, args))
    assert not getattr(res, "is_error", False), res
    texts = [c.text for c in res.content if c.type == "text"]
    images = [c for c in res.content if c.type == "image"]
    return "\n".join(texts), images


def test_server_starts_and_lists_tools():
    assert TOOLS <= {t.name for t in asyncio.run(server.mcp.list_tools())}


@pytest.mark.parametrize("name", list(free.SOURCES))
def test_each_free_source_delivers_licensed_hits(name):
    q = "saturn" if name == "nasa" else "lighthouse"
    try:
        hits = asyncio.run(free.SOURCES[name](q, 6, "pd"))
    except free.NetError as e:
        if "429" in str(e):
            pytest.skip(f"{name} rate limited (demo key)")
        raise
    ok = [h for h in hits if allowed(h.license, "pd")]
    assert ok, f"{name}: no public-domain hit among {len(hits)}"
    assert all(h.image_url.startswith("http") for h in ok)


def test_free_images_tool_returns_sheet_and_ids():
    text, images = call("free_images", query="lighthouse", limit=10)
    assert "f" in text.split("\n")[1][:3] and len(images) == 1 and images[0].mime_type == "image/jpeg"


def test_pinterest_anonymous_search_and_board():
    p = Pinterest()

    async def go():
        hits = await p.search("brutalist architecture", 30)
        assert len(hits) >= 20 and all("pinimg.com" in h.image_url for h in hits)
        board = hits[0].extra["board"]
        if not board:
            pytest.skip("first pin has no board")
        info, pins = await p.board_pins(board, 10)
        assert info["name"] and pins
        boards = await p.boards(board.strip("/").split("/")[0], 5)
        assert boards and boards[0]["url"].startswith("/")
    try:
        asyncio.run(go())
    except PinterestError as e:
        pytest.skip(f"Pinterest unavailable: {e}")


@pytest.mark.skipif(not os.environ.get("SEARXNG_API_KEY"), reason="SEARXNG_API_KEY not set")
def test_inspire_mixes_web_and_pinterest():
    text, images = call("inspire", query="brutalist library interior", limit=20)
    ids = [ln.split(" · ")[0] for ln in text.splitlines()[1:] if " · " in ln]
    assert any(i.startswith("p") for i in ids) and any(i.startswith("w") for i in ids)
    assert len(images) == 1


def test_view_palette_alternatives_and_save(tmp_path):
    text, _ = call("free_images", query="lighthouse", limit=4, sources=["cleveland", "aic"], sheet=False)
    ids = [ln.split(" · ")[0] for ln in text.splitlines()[1:] if " · " in ln]
    assert len(ids) >= 2

    vtext, vimgs = call("view", ids=ids[:2], max_side=512)
    assert len(vimgs) == 2 and "CC0" in vtext

    ptext, pimgs = call("palette", ids=ids, colors=5)
    assert 2 <= ptext.count("#") <= 5 and len(pimgs) == 1

    atext, aimgs = call("free_alternatives", id=ids[0], limit=4)
    assert "closest colours first" in atext and len(aimgs) == 1

    stext, _ = call("save", ids=ids[:2], folder=str(tmp_path))
    assert "Saved 2" in stext
    meta = json.loads((tmp_path / "muse.json").read_text())
    assert len(meta) == 2 and all(m["public_domain"] for m in meta)
    assert (tmp_path / "ATTRIBUTION.md").read_text().count("\n") == 2
    assert all((tmp_path / m["file"]).stat().st_size > 10_000 for m in meta)


def test_unknown_ids_are_reported():
    text, _ = call("view", ids=["f999999"])
    assert "Unknown id" in text


def test_cloudflare_site_via_flaresolverr():
    from musemcp import net
    try:
        d = asyncio.run(net.get_json("https://www.loc.gov/photos/", {"q": "harbor", "fo": "json", "c": 2}))
    except net.NetError as e:
        if "FlareSolverr unavailable" in str(e):
            pytest.skip(str(e))
        raise
    assert d["results"]
