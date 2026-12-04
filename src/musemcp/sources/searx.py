"""Web image search through the own SearXNG (Google, Bing, Brave, Pinterest, Commons engines)."""
import os
import re

from ..models import Hit
from ..net import get_json, NetError

SEARXNG_URL = os.environ.get("SEARXNG_URL", "https://search.tstieh.de")


def _res(s: str | None) -> tuple[int | None, int | None]:
    m = re.match(r"\s*(\d+)\s*[x×]\s*(\d+)", s or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def parse(results: list[dict]) -> list[Hit]:
    hits, seen = [], set()
    for r in results:
        img = r.get("img_src")
        if not img or img in seen:
            continue
        seen.add(img)
        if img.startswith("//"):
            img = "https:" + img
        engine = r.get("engine") or "web"
        w, h = _res(r.get("resolution"))
        is_pin = engine == "pinterest" or "pinimg.com" in img
        hits.append(Hit(source=engine, title=(r.get("title") or "").strip(), media_url=img,
                        thumb_url=r.get("thumbnail_src") or None, page_url=r.get("url"), width=w, height=h,
                        kind="pinterest" if is_pin else "web"))
    return hits


async def search(query: str, category: str, pages: int = 1, safesearch: int = 1) -> list[dict]:
    key = os.environ.get("SEARXNG_API_KEY")
    if not key:
        raise NetError("SEARXNG_API_KEY missing (set via vault-mcp launch.js)")
    raw = []
    for page in range(1, pages + 1):
        d = await get_json(f"{SEARXNG_URL}/search", headers={"X-Api-Key": key},
                           params={"q": query, "categories": category, "format": "json", "pageno": page,
                                   "safesearch": safesearch})
        raw += d.get("results", [])
    return raw


async def search_images(query: str, pages: int = 1, safesearch: int = 1) -> list[Hit]:
    return parse(await search(query, "images", pages, safesearch))
