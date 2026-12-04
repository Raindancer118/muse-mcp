from __future__ import annotations

import asyncio
import os
import re
from typing import Literal

from mcp.server.mcpserver import Image as McpImage
from PIL import Image

from . import imaging
from .app import (mcp, store, LicensePolicy, _clamp, _line, _missing_note, _preview, _present, _resolve)
from .licenses import attribution_text
from .net import NetError, fetch_image
from .sources import free, searx
from .sources.pinterest import Pinterest, PinterestError

pinterest = Pinterest()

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
    shown: list[tuple[str, Image.Image]] = []
    errors = []
    for h in hits:
        try:
            im = imaging.load(await fetch_image(h.media_url, timeout=30))
        except (NetError, OSError, Image.DecompressionBombError) as e:
            im = await _preview(h)
            if im is None:
                errors.append(f"{h.id}: could not load ({e})")
                continue
        shown.append((_line(h) + f"\n{attribution_text(h)}" + (f"\n{h.extra['note']}" if h.extra.get("note") else ""), im))
    out: list = []
    # all images share one result budget, so several big ones come back smaller
    for (text, _), data in zip(shown, imaging.encode_within_budget([im for _, im in shown], max_side=_clamp(max_side, 256, 2048))):
        out += [text, McpImage(data=data, format="jpeg")]
    out += errors + ([_missing_note(missing)] if missing else [])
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
