"""Pinterest via its internal web resource API (unofficial, against Pinterest's ToS for automation).

Anonymous: search, a user's boards, board pins. With the session cookie (muse-mcp-login) additionally secret
boards and related pins. Strictly read-only and throttled so the account does not look like a bot."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from ..models import Hit
from ..net import BROWSER_UA, client, loop_local

BASE = "https://www.pinterest.com"
COOKIE_FILE = Path(os.environ.get("PINTEREST_COOKIE_FILE", Path.home() / ".config/muse-mcp/pinterest-cookies.json"))
MIN_INTERVAL = 1.5  # seconds between Pinterest requests


class PinterestError(RuntimeError):
    pass


def cookie_header(cookies: list[dict] | str) -> tuple[str, str | None]:
    if isinstance(cookies, str):
        pairs = [p.strip().split("=", 1) for p in cookies.split(";") if "=" in p]
    else:
        pairs = [(c["name"], c["value"]) for c in cookies if "pinterest." in c.get("domain", "pinterest.")]
    header = "; ".join(f"{k}={v}" for k, v in pairs)
    return header, dict(pairs).get("csrftoken")


def load_cookie() -> tuple[str, str | None] | None:
    if raw := os.environ.get("PINTEREST_COOKIE"):
        return cookie_header(raw)
    if COOKIE_FILE.exists():
        return cookie_header(json.loads(COOKIE_FILE.read_text()))
    return None


def board_ref(ref: str) -> tuple[str, str]:
    path = urlparse(ref).path if "://" in ref else ref
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        raise ValueError(f"not a board reference: {ref!r} (use a board URL or 'user/board')")
    return parts[0], parts[1]


def _title(p: dict) -> str:
    for k in ("title", "grid_title", "auto_alt_text", "seo_alt_text", "description"):
        if (v := (p.get(k) or "").strip()):
            return v[:200]
    return "Pin"


def parse_pins(items: list[dict]) -> list[Hit]:
    hits = []
    for p in items:
        if p.get("type") != "pin":
            continue
        imgs = p.get("images") or {}
        orig = imgs.get("orig") or imgs.get("736x")
        if not orig:
            continue
        thumb = imgs.get("236x") or imgs.get("474x") or orig
        board = (p.get("board") or {}).get("url")
        if str(p["id"]).isdigit():
            page = f"{BASE}/pin/{p['id']}/"
        else:  # encrypted id (anonymous session): its pin page redirects to /ideas/
            page = p.get("link") or (BASE + board if board else orig["url"])
        hits.append(Hit(
            source="pinterest", kind="pinterest", title=_title(p), media_url=orig["url"], thumb_url=thumb["url"],
            page_url=page, width=orig.get("width"), height=orig.get("height"),
            creator=(p.get("pinner") or {}).get("username"),
            extra={"pin_id": p["id"], "board": board, "link": p.get("link"),
                   "dominant_color": p.get("dominant_color")}))
    return hits


class Pinterest:
    def __init__(self):
        self._last = 0.0

    @property
    def logged_in(self) -> bool:
        return load_cookie() is not None

    async def resource(self, name: str, options: dict, source_url: str = "/") -> dict:
        headers = {"User-Agent": BROWSER_UA, "Accept": "application/json, text/javascript, */*; q=0.01",
                   "X-Requested-With": "XMLHttpRequest", "X-Pinterest-PWS-Handler": "www/[username].js",
                   "Referer": BASE + source_url}
        if ck := load_cookie():
            headers["Cookie"] = ck[0]
            if ck[1]:
                headers["X-CSRFToken"] = ck[1]
        params = {"source_url": source_url, "data": json.dumps({"options": options, "context": {}})}
        async with loop_local("pinterest", asyncio.Lock):
            wait = self._last + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                r = await client().get(f"{BASE}/resource/{name}/get/", params=params, headers=headers)
            except httpx.HTTPError as e:
                raise PinterestError(f"{type(e).__name__}") from e
            finally:
                self._last = time.monotonic()
        if r.status_code in (401, 403):
            raise PinterestError(f"Pinterest refused ({r.status_code}); cookie expired or account blocked, "
                                 "run muse-mcp-login again")
        if r.status_code == 429:
            raise PinterestError("Pinterest rate limit (429), wait a few minutes")
        if r.status_code == 404:
            raise PinterestError("not found (Pinterest answers 404 for pins/boards it hides from this session)")
        if r.status_code != 200:
            raise PinterestError(f"HTTP {r.status_code}")
        return r.json().get("resource_response") or {}

    async def _paged(self, name: str, options: dict, source_url: str, limit: int, unwrap=lambda d: d) -> list[dict]:
        items, bookmark = [], ""
        while len(items) < limit:
            rr = await self.resource(name, {**options, "bookmarks": [bookmark]}, source_url)
            page = unwrap(rr.get("data") or [])
            if not page:
                break
            items += page
            bookmark = rr.get("bookmark") or ""
            if not bookmark or bookmark == "-end-":
                break
        return items

    async def search(self, query: str, limit: int = 25) -> list[Hit]:
        items = await self._paged("BaseSearchResource", {"query": query, "scope": "pins", "page_size": 25},
                                  f"/search/pins/?q={quote(query)}", limit,
                                  unwrap=lambda d: d.get("results", []) if isinstance(d, dict) else d)
        return parse_pins(items)[:limit]

    async def boards(self, username: str, limit: int = 50) -> list[dict]:
        items = await self._paged("BoardsResource", {"username": username, "page_size": 25, "privacy_filter": "all",
                                                     "sort": "last_pinned_to", "field_set_key": "profile_grid_item"},
                                  f"/{username}/", limit)
        return [{"name": b.get("name"), "url": b.get("url"), "pins": b.get("pin_count"),
                 "secret": b.get("privacy") == "secret", "description": (b.get("description") or "")[:120]}
                for b in items if b.get("type") == "board"][:limit]

    async def board_pins(self, ref: str, limit: int = 30) -> tuple[dict, list[Hit]]:
        user, slug = board_ref(ref)
        url = f"/{user}/{slug}/"
        b = (await self.resource("BoardResource", {"username": user, "slug": slug, "field_set_key": "detailed"},
                                 url)).get("data") or {}
        if not b.get("id"):
            raise PinterestError(f"board {user}/{slug} not found")
        items = await self._paged("BoardFeedResource", {"board_id": b["id"], "board_url": b["url"], "page_size": 25},
                                  b["url"], limit)
        info = {"name": b.get("name"), "pins": b.get("pin_count"), "owner": (b.get("owner") or {}).get("username"),
                "description": (b.get("description") or "")[:300]}
        return info, parse_pins(items)[:limit]

    async def related(self, pin_id: str, limit: int = 25) -> list[Hit]:
        if not self.logged_in:
            raise PinterestError("related pins need a Pinterest login: run muse-mcp-login once")
        rr = await self.resource("RelatedModulesResource",
                                 {"pin_id": pin_id, "context_pin_ids": [], "search_query": "", "source": "deep_linking",
                                  "top_level_source": "deep_linking", "top_level_source_depth": 1, "is_pdp": False},
                                 f"/pin/{pin_id}/")
        return parse_pins(rr.get("data") or [])[:limit]

