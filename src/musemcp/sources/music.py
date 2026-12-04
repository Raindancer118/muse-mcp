"""Music references (YouTube/SoundCloud via SearXNG) and free audio: Openverse Audio (Freesound, Jamendo, Commons),
Internet Archive, ccMixter and Free Music Archive (no API since 2019: read-only scraping of search + track pages)."""
from __future__ import annotations

import asyncio
import html as htmlmod
import json
import re
from urllib.parse import quote

from ..licenses import classify
from ..models import Hit
from ..net import get_json, get_response, NetError
from . import searx
from .fanout import fan_out
from .free import OPENVERSE_MAX_PAGE


def _dur(v) -> float | None:
    if v in (None, ""):
        return None
    s = str(v).strip()
    if ":" in s:
        secs = 0.0
        for part in s.split(":"):
            secs = secs * 60 + float(part)
        return secs
    try:
        return float(s)
    except ValueError:
        return None


# --- parsers (pure) ---------------------------------------------------------------------------------------------

def parse_refs(results: list[dict]) -> list[Hit]:
    hits, seen = [], set()
    for r in results:
        url = r.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        hits.append(Hit(source=r.get("engine") or "web", kind="music-ref", title=(r.get("title") or "").strip(),
                        media_url=url, page_url=url, thumb_url=r.get("thumbnail") or r.get("img_src") or None,
                        creator=r.get("author") or None, duration=_dur(r.get("length"))))
    return hits


def parse_openverse(d: dict) -> list[Hit]:
    hits = []
    for x in d.get("results", []):
        lic = classify(f"{x.get('license')} {x.get('license_version') or ''}".strip(), url=x.get("license_url"))
        ms = x.get("duration")
        hits.append(Hit(source=f"openverse/{x.get('source')}", kind="audio", title=x.get("title") or "Untitled",
                        media_url=x["url"], thumb_url=x.get("thumbnail"), page_url=x.get("foreign_landing_url"),
                        creator=x.get("creator"), duration=ms / 1000 if ms else None, license=lic,
                        extra={"genres": x.get("genres") or [], "category": x.get("category")}))
    return hits


_IA_AUDIO = ("VBR MP3", "128Kbps MP3", "64Kbps MP3", "MP3", "Ogg Vorbis", "Flac", "24bit Flac", "WAVE")


def parse_archive_item(d: dict) -> Hit | None:
    meta = d.get("metadata") or {}
    ident = meta.get("identifier")
    files = d.get("files") or []
    audio = sorted((f for f in files if f.get("format") in _IA_AUDIO), key=lambda f: _IA_AUDIO.index(f["format"]))
    if not ident or not audio:
        return None
    f = audio[0]
    cover = next((x["name"] for x in files if x.get("format") in ("JPEG", "PNG", "Item Image")), None)
    base = f"https://archive.org/download/{ident}/"
    creator = meta.get("creator")
    return Hit(source="internet-archive", kind="audio", title=str(meta.get("title") or ident),
               media_url=base + quote(f["name"]), thumb_url=base + quote(cover) if cover else None,
               page_url=f"https://archive.org/details/{ident}", duration=_dur(f.get("length")),
               creator=creator[0] if isinstance(creator, list) else creator,
               license=classify(meta.get("licenseurl")), extra={"tracks": len(audio)})


def parse_ccmixter(items: list[dict]) -> list[Hit]:
    hits = []
    for x in items:
        files = [f for f in x.get("files") or [] if f.get("download_url")]
        if not files:
            continue
        hits.append(Hit(source="ccmixter", kind="audio", title=x.get("upload_name") or "Untitled",
                        media_url=files[0]["download_url"], page_url=x.get("file_page_url"),
                        creator=x.get("user_name"), duration=_dur((files[0].get("file_format_info") or {}).get("ps")),
                        license=classify(x.get("license_url"))))
    return hits


def parse_fma_search(page: str) -> list[dict]:
    tracks = []
    for raw in re.findall(r"data-track-info='([^']*)'", page):
        try:
            tracks.append(json.loads(htmlmod.unescape(raw)))
        except ValueError:
            continue
    return tracks


def parse_fma_license(page: str) -> str | None:
    m = re.search(r'<a[^>]*rel="license"[^>]*href="([^"]+)"', page) or \
        re.search(r'<a[^>]*href="([^"]+)"[^>]*rel="license"', page)
    return m.group(1) if m else None


def fma_hit(track: dict, license_url: str | None) -> Hit:
    # downloadUrl redirects to a login page; the stream URL serves the MP3 directly
    return Hit(source="free-music-archive", kind="audio", title=track.get("title") or "Untitled",
               media_url=track.get("playbackUrl") or track.get("downloadUrl"), page_url=track.get("url"),
               creator=track.get("artistName"), license=classify(license_url),
               extra={"download_page": track.get("downloadUrl")})


# --- fetchers ---------------------------------------------------------------------------------------------------

async def refs(q: str, n: int) -> list[Hit]:
    return parse_refs(await searx.search(q, "music"))[:n]


async def openverse(q: str, n: int, policy: str, kind: str) -> list[Hit]:
    # category + license filters together return nothing on Openverse, so the kind is filtered here
    params = {"q": q, "page_size": min(n * 3, OPENVERSE_MAX_PAGE)}
    if policy == "pd":
        params["license"] = "cc0,pdm"
    elif policy == "commercial":
        params["license_type"] = "commercial,modification"
    hits = parse_openverse(await get_json("https://api.openverse.org/v1/audio/", params))
    return [h for h in hits if _openverse_kind_ok(h, kind)][:n]


_NOT_MUSIC = {"sound_effect", "podcast", "audiobook", "news", "pronunciation"}


def _openverse_kind_ok(h: Hit, kind: str) -> bool:
    cat = h.extra.get("category")
    if kind == "music":
        return cat == "music" or (cat not in _NOT_MUSIC and (h.duration or 0) >= 30)
    if kind == "sfx":
        return cat == "sound_effect" or (cat is None and h.source.endswith("freesound") and (h.duration or 99) < 60)
    return True


# archive.org's search backend times out on OR-ed wildcards: one wildcard server-side, the gate does the rest
_IA_LICENSE = {"pd": "licenseurl:*publicdomain*", "commercial": "licenseurl:*creativecommons*",
               "open": "licenseurl:*creativecommons*"}


async def archive(q: str, n: int, policy: str, kind: str) -> list[Hit]:
    words = f"({q}) AND sound effect" if kind == "sfx" else f"({q})"
    if kind == "music":  # public-domain audio on archive.org is mostly audiobooks and old radio
        words += " AND NOT collection:(librivoxaudio OR audio_bookspoetry OR oldtimeradio OR radioprograms OR podcasts)"
    d = await get_json("https://archive.org/advancedsearch.php", {
        "q": f"{words} AND mediatype:audio AND {_IA_LICENSE[policy]}", "fl[]": "identifier",
        "rows": min(n, 8) if policy == "pd" else min(n * 2, 16), "output": "json", "sort[]": "downloads desc"})
    if "response" not in d:
        raise NetError(f"archive.org search: {d.get('error', 'no response')}")
    ids = [x["identifier"] for x in d["response"]["docs"]]

    async def one(i):
        try:
            return parse_archive_item(await get_json(f"https://archive.org/metadata/{i}"))
        except NetError:
            return None
    return [h for h in await asyncio.gather(*(one(i) for i in ids)) if h]


async def ccmixter(q: str, n: int, policy: str, kind: str) -> list[Hit]:
    if kind == "sfx":
        return []
    d = await get_json("https://ccmixter.org/api/query", {"search": q, "search_type": "all", "f": "json",
                                                          "limit": min(n, 30)})
    return parse_ccmixter(d if isinstance(d, list) else [])


async def fma(q: str, n: int, policy: str, kind: str) -> list[Hit]:
    if kind == "sfx":
        return []
    r = await get_response("https://freemusicarchive.org/search/", {"quicksearch": q})
    if r.status_code != 200:
        raise NetError(f"HTTP {r.status_code} from freemusicarchive.org")
    tracks = parse_fma_search(r.text)[:min(n, 6)]  # one page fetch per track for the license: stay gentle

    async def one(t):
        try:
            page = await get_response(t["url"])
            return fma_hit(t, parse_fma_license(page.text) if page.status_code == 200 else None)
        except (NetError, KeyError):
            return None
    return [h for h in await asyncio.gather(*(one(t) for t in tracks)) if h]


SOURCES = {"openverse": openverse, "archive": archive, "ccmixter": ccmixter, "fma": fma}


async def search_all(q: str, limit: int, policy: str, kind: str = "music", sources: list[str] | None = None,
                     timeout: float = 30) -> tuple[list[Hit], list[str]]:
    return await fan_out(SOURCES, sources or list(SOURCES), limit, policy, timeout, q=q, policy=policy, kind=kind)
