from __future__ import annotations

import asyncio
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
from .net import NetError, extension_for, fetch_image, fetch_media, loop_local
from .store import Store

mcp = MCPServer("muse", instructions=(
    "Inspiration and license-checked free media. IMAGES: inspire = web + Pinterest image search (references only), "
    "free_images = public-domain/openly licensed images from Openverse, Commons, NASA, Europeana, Wellcome and museum "
    "open-access APIs; results come as a numbered contact sheet. view, palette, free_alternatives. MUSIC: "
    "music_inspire = reference tracks (YouTube, SoundCloud), free_music = free music and sound effects (Openverse "
    "Audio, Internet Archive, ccMixter, Free Music Archive), sheet_music = public-domain scores (IMSLP with EU term "
    "check, Mutopia). listen analyses any track (tempo, key, loudness, brightness, energy curve + spectrogram image) "
    "since you cannot hear audio; similar_free_music finds free tracks matching a reference. save downloads with "
    "ATTRIBUTION.md. Ids: w=web, p=Pinterest, f=free image, m=music reference, a=free audio, s=score. Never publish "
    "w/p/m items: they are references only."))

store = Store()
SAVE_ROOT = Path(os.environ.get("MUSE_SAVE_DIR", Path.home() / "Bilder" / "muse"))
MUSIC_SAVE_ROOT = Path(os.environ.get("MUSE_MUSIC_SAVE_DIR", Path.home() / "Musik" / "muse"))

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
    for candidate in dict.fromkeys([url, h.media_url]):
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
    text = f"{title}: {len(hits)} result(s)\n" + "\n".join(_line(h) for h in hits)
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


LicensePolicy = Literal["pd", "commercial", "open"]


def _slug(s: str, n: int = 50) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:n] or "item"


_MEDIA_OF = {"web": "image", "pinterest": "image", "free": "image", "audio": "audio", "score": "pdf"}
MAX_DOWNLOAD = 200 * 1024 * 1024


def _validate(data: bytes, media: str) -> str:
    """Returns a short size description or raises ValueError if the bytes are not what we expect."""
    if media == "image":
        im = imaging.load(data)
        return f"{im.width}×{im.height}"
    if media == "pdf" and not data.startswith(b"%PDF"):
        raise ValueError("not a PDF (the site probably served a web page instead)")
    if media == "audio" and data[:15].lstrip().lower().startswith((b"<!doctype", b"<html")):
        raise ValueError("not audio (got a web page)")
    return f"{len(data) / 1e6:.1f} MB"


async def _download(h: Hit, target: Path) -> tuple[list[str], str | None]:
    """Saves the main file (plus MIDI/LilyPond for scores). Returns (descriptions, error)."""
    media = _MEDIA_OF[h.kind]
    urls = [h.media_url] + ([h.preview_url] if media == "image" and h.preview_url != h.media_url else [])
    error = None
    for url in urls:
        try:
            async with _sem():
                data, ctype = await fetch_media(url, media, timeout=120, max_bytes=MAX_DOWNLOAD)
            info = _validate(data, media)
            path = target / f"{h.id}-{_slug(h.title)}.{extension_for(url, ctype)}"
            path.write_bytes(data)
            out = [f"{path.name} ({info})"]
            for extra in ("midi", "lilypond"):
                if url_x := h.extra.get(extra):
                    try:
                        xdata, xtype = await fetch_media(url_x, "audio" if extra == "midi" else "pdf", timeout=60,
                                                         max_bytes=5_000_000, any_type=True)
                        xpath = target / f"{h.id}-{_slug(h.title)}.{extension_for(url_x, xtype)}"
                        xpath.write_bytes(xdata)
                        out.append(xpath.name)
                    except NetError:
                        pass
            return out, None
        except (NetError, ValueError, OSError, Image.DecompressionBombError) as e:
            error = str(e)
    if h.extra.get("note"):
        error = f"{error}. {h.extra['note']} {h.extra.get('file_page', '')}".strip()
    return [], error


@mcp.tool()
async def save(ids: list[str], folder: str | None = None) -> str:
    """Download originals and append credits to ATTRIBUTION.md plus machine-readable muse.json in the folder.
    Default folders: images ~/Bilder/muse/<date>, audio and scores ~/Musik/muse/<date>. Scores from Mutopia come
    with MIDI and LilyPond source. Inspiration images (w/p) are saved as references and marked as such; music
    references (m) are not downloaded."""
    hits, missing = _resolve(ids[:60])
    refs = [h.id for h in hits if h.kind == "music-ref"]
    groups: dict[Path, list[Hit]] = {}
    for h in hits:
        if h.kind == "music-ref":
            continue
        root = MUSIC_SAVE_ROOT if h.kind in ("audio", "score") else SAVE_ROOT
        groups.setdefault(Path(folder).expanduser() if folder else root / date.today().isoformat(), []).append(h)

    report = []
    for target, group in groups.items():
        target.mkdir(parents=True, exist_ok=True)
        meta_file = target / "muse.json"
        meta = json.loads(meta_file.read_text()) if meta_file.exists() else []
        saved, credits, failed = [], [], []
        for h, (files, err) in zip(group, await asyncio.gather(*(_download(h, target) for h in group))):
            if not files:
                failed.append(f"{h.id} ({err})")
                continue
            saved += files
            credits.append(f"- `{files[0].split(' (')[0]}`: {attribution_text(h)}")
            meta.append({"file": files[0].split(" (")[0], "id": h.id, "title": h.title, "source": h.source,
                         "page_url": h.page_url, "media_url": h.media_url, "creator": h.creator,
                         "license": h.license.label if h.license else None,
                         "license_url": h.license.url if h.license else None,
                         "public_domain": bool(h.license and h.license.public_domain),
                         "reference_only": not (h.license and h.license.free)})
        if credits:
            with (target / "ATTRIBUTION.md").open("a") as f:
                f.write("\n".join(credits) + "\n")
            meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=1))
        report.append(f"Saved {len(credits)} item(s) to {target}:\n" + "\n".join(saved)
                      + (f"\nFailed: {'; '.join(failed)}" if failed else ""))
    if refs:
        report.append(f"Not downloaded (music references, copyrighted): {', '.join(refs)}")
    if missing:
        report.append(_missing_note(missing))
    return "\n\n".join(report) or "Nothing to save."
