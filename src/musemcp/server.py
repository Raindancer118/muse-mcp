from __future__ import annotations

import asyncio
import io
import json
import os
import re
from collections import OrderedDict
from datetime import date
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer, Image as McpImage
from PIL import Image

from . import imaging
from .licenses import attribution_text
from .models import Hit
from .net import NetError, fetch_image, loop_local
from .sources import free, searx
from .sources.pinterest import Pinterest, PinterestError
from .store import Store

mcp = MCPServer("muse", instructions=(
    "Image inspiration and license-checked free images. inspire = web + Pinterest image search (inspiration only, "
    "licenses unknown). free_images = public-domain/openly licensed images from Openverse, Wikimedia Commons, NASA, "
    "Europeana, Wellcome and museum open-access APIs (Met, Rijksmuseum, Art Institute of Chicago, Cleveland, "
    "Smithsonian), every hit "
    "license-checked. Search tools return a numbered contact sheet image plus ids (w=web, p=Pinterest, f=free). "
    "Use view to look closer, palette for colours, free_alternatives to find a usable free image in the spirit of an "
    "inspiration hit, save to download with an ATTRIBUTION.md. Never publish w/p images: they are references only."))

store = Store()
pinterest = Pinterest()
SAVE_ROOT = Path(os.environ.get("MUSE_SAVE_DIR", Path.home() / "Bilder" / "muse"))

_thumbs: OrderedDict[str, Image.Image | None] = OrderedDict()
_THUMB_CAP = 600


def _sem() -> asyncio.Semaphore:
    return loop_local("fetch", lambda: asyncio.Semaphore(8))


async def _preview(h: Hit) -> Image.Image | None:
    url = h.preview_url
    if url in _thumbs:
        _thumbs.move_to_end(url)
        return _thumbs[url]
    im = None
    for candidate in dict.fromkeys([url, h.image_url]):
        try:
            async with _sem():
                data = await fetch_image(candidate, timeout=15)
            im = imaging.load(data)
            im.thumbnail((512, 512))
            break
        except (NetError, OSError, Image.DecompressionBombError):
            continue
    _thumbs[url] = im
    while len(_thumbs) > _THUMB_CAP:
        _thumbs.popitem(last=False)
    return im


def _one_line(s: str, n: int) -> str:
    return " ".join(s.split())[:n].rstrip()


def _line(h: Hit) -> str:
    parts = [h.id, _one_line(h.title, 90) or "Untitled"]
    if h.creator:
        parts.append(f"by {_one_line(h.creator, 50)}")
    if h.license:
        parts.append(h.license.label)
    parts += [h.size, h.source]
    if h.page_url:
        parts.append(h.page_url)
    return " · ".join(parts)


async def _present(title: str, hits: list[Hit], sheet: bool, notes: list[str] | None = None, dedupe: bool = True,
                   lead: list[tuple[str, Image.Image | None]] | None = None) -> list:
    for h in hits:
        store.add(h)
    notes = list(notes or [])
    images = None
    if sheet and hits:
        thumbs = await asyncio.gather(*(_preview(h) for h in hits))
        kept, hashes, dropped = [], [], 0
        for h, im in zip(hits, thumbs):
            if dedupe and im is not None:
                hsh = imaging.dhash(im)
                if any(imaging.hamming(hsh, o) <= 5 for o in hashes):
                    dropped += 1
                    continue
                hashes.append(hsh)
            kept.append((h, im))
        hits = [h for h, _ in kept]
        if dropped:
            notes.append(f"{dropped} near-duplicate image(s) removed")
        failed = sum(1 for _, im in kept if im is None)
        if failed:
            notes.append(f"{failed} preview(s) could not be loaded (× on the sheet)")
        images = [McpImage(data=imaging.contact_sheet((lead or []) + [(h.id, im) for h, im in kept]), format="jpeg")]
    text = f"{title}: {len(hits)} image(s)\n" + "\n".join(_line(h) for h in hits)
    if notes:
        text += "\n\nNotes: " + "; ".join(notes)
    if not hits:
        text += "\nNothing found. Try other or English keywords."
    return [text, *(images or [])]


def _resolve(ids: list[str]) -> tuple[list[Hit], list[str]]:
    hits, missing = [], []
    for i in ids:
        h = store.get(i)
        (hits.append(h) if h else missing.append(i))
    return hits, missing


def _missing_note(missing: list[str]) -> str:
    return f"Unknown id(s) {', '.join(missing)} (ids expire after a server restart; search again)." if missing else ""


def _clamp(n: int, lo: int, hi: int) -> int:
    return max(lo, min(n, hi))


# --- tools -----------------------------------------------------------------------------------------------------

InspireSource = Literal["web", "pinterest"]


@mcp.tool()
async def inspire(query: str, limit: int = 24, sources: list[InspireSource] | None = None, sheet: bool = True) -> list:
    """Inspiration search: web image search (Google, Bing, Brave via own SearXNG) and Pinterest. Returns a numbered
    contact sheet and ids. Licenses are unknown: use these as references, never publish them. English keywords
    usually give better results."""
    limit = _clamp(limit, 1, 60)
    sources = list(dict.fromkeys(sources or ["pinterest", "web"]))  # order = interleave priority
    notes = []

    async def web():
        try:
            return [h for h in await searx.search_images(query) if h.kind == "web"]
        except NetError as e:
            notes.append(f"web search failed: {e}")
            return []

    async def pins():
        try:
            return await pinterest.search(query, limit)
        except PinterestError as e:
            notes.append(f"Pinterest direct failed ({e}), using search-engine Pinterest results")
            try:
                return [h for h in await searx.search_images(f"site:pinterest.com {query}") if h.kind == "pinterest"]
            except NetError as e2:
                notes.append(f"fallback failed: {e2}")
                return []

    tasks = {"web": web, "pinterest": pins}
    hits = free.interleave(list(await asyncio.gather(*(tasks[s]() for s in sources))))
    return await _present(f"Inspiration for “{query}”", hits[:limit], sheet, notes)


LicensePolicy = Literal["pd", "commercial", "open"]


@mcp.tool()
async def free_images(query: str, limit: int = 24, license: LicensePolicy = "pd", sources: list[str] | None = None,
                      sheet: bool = True) -> list:
    """Find free images across Openverse (Flickr etc.), Wikimedia Commons, NASA, Europeana and museum open-access
    APIs (met, aic, cleveland, smithsonian). license: "pd" = public domain/CC0 only (default, no attribution
    needed), "commercial" = also CC BY / BY-SA (attribution required), "open" = any Creative Commons incl. NC/ND.
    Unclear rights are always dropped. sources: subset of openverse, commons, met, aic, cleveland, nasa, europeana,
    wellcome, rijksmuseum, smithsonian (smithsonian only by default with SMITHSONIAN_API_KEY). Museum APIs index
    artworks and objects (rijksmuseum matches titles/artists only), Openverse/Commons everything else."""
    limit = _clamp(limit, 1, 60)
    try:
        hits, notes = await free.search_all(query, limit, license, sources)
    except ValueError as e:
        return [str(e)]
    return await _present(f"Free images ({license}) for “{query}”", hits, sheet, notes)


@mcp.tool()
async def pinterest_boards(username: str | None = None, limit: int = 50) -> str:
    """List a Pinterest user's boards (name, url, pin count). Without username: your own (PINTEREST_USERNAME), which
    includes secret boards once logged in via muse-mcp-login."""
    username = (username or os.environ.get("PINTEREST_USERNAME") or "").strip().strip("/@")
    if not username:
        return "No username given and PINTEREST_USERNAME is not set."
    try:
        boards = await pinterest.boards(username, _clamp(limit, 1, 200))
    except PinterestError as e:
        return f"Pinterest: {e}"
    if not boards:
        return f"No boards found for {username}."
    rows = [f"{b['url']} · {b['name']} · {b['pins']} pins" + (" · secret" if b["secret"] else "")
            + (f" · {b['description']}" if b["description"] else "") for b in boards]
    return f"Boards of {username} ({'logged in' if pinterest.logged_in else 'anonymous'}):\n" + "\n".join(rows)


@mcp.tool()
async def pinterest_board(board: str, limit: int = 30, sheet: bool = True) -> list:
    """Pins of a Pinterest board as contact sheet + ids. board: board URL or 'user/board-slug'."""
    try:
        info, hits = await pinterest.board_pins(board, _clamp(limit, 1, 100))
    except (PinterestError, ValueError) as e:
        return [f"Pinterest: {e}"]
    head = f"Board “{info['name']}” by {info['owner']} ({info['pins']} pins)"
    if info["description"]:
        head += f" – {info['description']}"
    return await _present(head, hits, sheet, dedupe=False)


@mcp.tool()
async def pinterest_related(pin: str, limit: int = 24, sheet: bool = True) -> list:
    """Pins Pinterest considers visually/topically related ("more like this"). pin: an id from this server (p12),
    a pin URL or a numeric pin id. Needs a Pinterest login (muse-mcp-login)."""
    h = store.get(pin)
    if h:
        pin_id = h.extra.get("pin_id")
    else:
        m = re.search(r"/pin/([^/?#]+)", pin)
        pin_id = m.group(1) if m else pin.strip()
    if not pin_id:
        return [f"{pin} is not a Pinterest pin."]
    try:
        hits = await pinterest.related(pin_id, _clamp(limit, 1, 60))
    except PinterestError as e:
        return [f"Pinterest: {e}"]
    return await _present(f"Related to pin {pin_id}", hits, sheet)


@mcp.tool()
async def view(ids: list[str], max_side: int = 1024) -> list:
    """Look at up to 6 images in detail (full image, downscaled to max_side px) with their metadata."""
    hits, missing = _resolve(ids[:6])
    out: list = []
    for h in hits:
        try:
            im = imaging.load(await fetch_image(h.image_url, timeout=30))
        except (NetError, OSError, Image.DecompressionBombError) as e:
            im = await _preview(h)
            if im is None:
                out.append(f"{h.id}: could not load ({e})")
                continue
        out.append(_line(h) + f"\n{attribution_text(h)}" + (f"\n{h.extra['note']}" if h.extra.get("note") else ""))
        out.append(McpImage(data=imaging.fit(im, _clamp(max_side, 256, 2048)), format="jpeg"))
    if missing:
        out.append(_missing_note(missing))
    return out or ["Nothing to show."]


@mcp.tool()
async def palette(ids: list[str], colors: int = 6) -> list:
    """Dominant colour palette (hex + share) over the given images, plus a swatch image. Good for turning a
    moodboard into design tokens."""
    hits, missing = _resolve(ids[:40])
    ims = [im for im in await asyncio.gather(*(_preview(h) for h in hits)) if im is not None]
    if not ims:
        return ["No images could be loaded. " + _missing_note(missing)]
    pal = imaging.palette(ims, _clamp(colors, 2, 16))
    text = f"Palette over {len(ims)} image(s):\n" + "\n".join(f"{hx} {share:.0%}" for hx, share in pal)
    if missing:
        text += "\n" + _missing_note(missing)
    return [text, McpImage(data=imaging.swatch(pal), format="png")]


@mcp.tool()
async def free_alternatives(id: str, limit: int = 12, license: LicensePolicy = "pd", query: str | None = None) -> list:
    """For an inspiration hit (w/p id): find free images on the same subject and rank them by how close their
    colours are to the reference. Sheet starts with the reference (REF). query overrides the keywords taken from
    the hit's title."""
    ref = store.get(id)
    if not ref:
        return [_missing_note([id])]
    q = query or " ".join(re.findall(r"[^\W\d_]{3,}", ref.title)[:6])
    if not q:
        return ["The reference has no usable title; pass query=..."]
    hits, notes = await free.search_all(q, _clamp(limit, 1, 40) * 2, license)
    ref_im = await _preview(ref)
    if ref_im is not None and hits:
        ref_pal = imaging.palette([ref_im], 6)
        ims = await asyncio.gather(*(_preview(h) for h in hits))
        scored = [(imaging.palette_distance(ref_pal, imaging.palette([im], 6)) if im else 999.0, i, h)
                  for i, (h, im) in enumerate(zip(hits, ims))]
        hits = [h for _, _, h in sorted(scored)]
    return await _present(f"Free alternatives ({license}) to {id} via “{q}”, closest colours first",
                          hits[:limit], True, notes, lead=[("REF", ref_im)])


def _slug(s: str, n: int = 50) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:n] or "image"


@mcp.tool()
async def save(ids: list[str], folder: str | None = None) -> str:
    """Download originals into a folder (default ~/Bilder/muse/<date>) and append credits to ATTRIBUTION.md there,
    plus machine-readable muse.json. Inspiration images (w/p) are saved as references and marked as such."""
    hits, missing = _resolve(ids[:60])
    target = Path(folder).expanduser() if folder else SAVE_ROOT / date.today().isoformat()
    target.mkdir(parents=True, exist_ok=True)
    meta_file = target / "muse.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else []
    saved, failed, credits = [], [], []

    async def one(h: Hit):
        for url in dict.fromkeys([h.image_url, h.preview_url]):
            try:
                async with _sem():
                    data = await fetch_image(url, timeout=60)
                fmt = Image.open(io.BytesIO(data)).format
                im = imaging.load(data)  # validates it is really an image
                ext = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "TIFF": "tif"}.get(fmt, "jpg")
                path = target / f"{h.id}-{_slug(h.title)}.{ext}"
                path.write_bytes(data)
                return h, path, im.size
            except (NetError, OSError, Image.DecompressionBombError):
                continue
        return h, None, None

    for h, path, size in await asyncio.gather(*(one(h) for h in hits)):
        if not path:
            failed.append(h.id)
            continue
        saved.append(f"{path.name} ({size[0]}×{size[1]})")
        credits.append(f"- `{path.name}`: {attribution_text(h)}")
        meta.append({"file": path.name, "id": h.id, "title": h.title, "source": h.source, "page_url": h.page_url,
                     "image_url": h.image_url, "creator": h.creator,
                     "license": h.license.label if h.license else None,
                     "license_url": h.license.url if h.license else None,
                     "public_domain": bool(h.license and h.license.public_domain),
                     "reference_only": not (h.license and h.license.free)})
    if credits:
        with (target / "ATTRIBUTION.md").open("a") as f:
            f.write("\n".join(credits) + "\n")
        meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    out = f"Saved {len(saved)} file(s) to {target}:\n" + "\n".join(saved)
    if failed:
        out += f"\nFailed: {', '.join(failed)}"
    if missing:
        out += "\n" + _missing_note(missing)
    return out


def main():
    """stdio per session; with MCP_HTTP_PORT one shared streamable-HTTP server (/mcp) for every Claude session."""
    port = os.environ.get("MCP_HTTP_PORT")
    if port:
        mcp.run(transport="streamable-http", host="127.0.0.1", port=int(port))
    else:
        mcp.run()


if __name__ == "__main__":
    main()
