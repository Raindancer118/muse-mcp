from __future__ import annotations

import asyncio
import io
import re
import subprocess
import tempfile
from collections import OrderedDict
from pathlib import Path
from typing import Literal

import httpx
from mcp.server.mcpserver import Image as McpImage
from PIL import Image

from . import audio
from .imaging import encode_within_budget
from .app import mcp, store, LicensePolicy, _clamp, _line, _missing_note, _present
from .licenses import attribution_text
from .models import Hit
from .net import BROWSER_UA, NetError, _host_headers, fetch_media, loop_local
from .sources import music, scores

STREAMING_HOSTS = ("youtube.com", "youtu.be", "soundcloud.com", "bandcamp.com", "vimeo.com", "mixcloud.com")
MAX_AUDIO = 80 * 1024 * 1024
CANDIDATE_TIMEOUT = 40  # seconds per candidate in similar_free_music; slow hosts are skipped
_cache: OrderedDict[tuple[str, float, float], tuple[dict, bytes]] = OrderedDict()

AudioKind = Literal["music", "sfx", "any"]


def _is_streaming(url: str) -> bool:
    host = httpx.URL(url).host
    return any(host == h or host.endswith("." + h) for h in STREAMING_HOSTS)


def _yt_dlp(url: str, start: float, seconds: float):
    with tempfile.TemporaryDirectory(prefix="muse-") as tmp:
        try:
            subprocess.run(["yt-dlp", "-f", "bestaudio/best", "--no-playlist", "--quiet", "--no-warnings",
                            "--max-filesize", "80M", "-o", f"{tmp}/a.%(ext)s", url],
                           check=True, timeout=180, capture_output=True)
        except subprocess.CalledProcessError as e:
            raise audio.AudioError(f"yt-dlp failed: {e.stderr.decode(errors='replace')[-200:]}") from e
        except subprocess.TimeoutExpired as e:
            raise audio.AudioError("yt-dlp timed out") from e
        files = list(Path(tmp).iterdir())
        if not files:
            raise audio.AudioError("yt-dlp produced no file")
        return _decode_window(str(files[0]), start, seconds)


def _decode_window(data, start: float, seconds: float, user_agent: str | None = None):
    try:
        return audio.decode(data, start, seconds, user_agent)
    except audio.AudioError:
        if not start:
            raise
        return audio.decode(data, 0, seconds, user_agent)  # start was past the end (short track)


def _default_start(h: Hit, seconds: float) -> float:
    # skip intros: analyse a window a third into the track
    if not h.duration or h.duration <= seconds + 10:
        return 0
    return round((h.duration - seconds) * 0.35, 1)


def _analysis_url(url: str) -> str:
    # Freesound's CDN delivers ~80 KB/s here; the 64 kbit preview is plenty for tempo/key and half the bytes
    return re.sub(r"-hq\.mp3$", "-lq.mp3", url) if "cdn.freesound.org/previews/" in url else url


async def _signal(h: Hit, start: float | None, seconds: float):
    start = _default_start(h, seconds) if start is None else start
    if h.kind == "music-ref" or _is_streaming(h.media_url):
        async with loop_local("yt-dlp", lambda: asyncio.Semaphore(2)):
            return await asyncio.to_thread(_yt_dlp, h.media_url, start, seconds), start
    ua = _host_headers(h.media_url).get("User-Agent", BROWSER_UA)
    try:  # streaming decode: only the window travels (some CDNs, e.g. Freesound's, are slow)
        return await asyncio.to_thread(_decode_window, _analysis_url(h.media_url), start, seconds, ua), start
    except audio.AudioError:
        pass  # host needs cookies/headers ffmpeg cannot send: download the whole file instead
    data, _ = await fetch_media(h.media_url, "audio", timeout=120, max_bytes=MAX_AUDIO)
    return await asyncio.to_thread(_decode_window, data, start, seconds), start


async def _analysis(h: Hit, start: float | None, seconds: float) -> tuple[dict, bytes]:
    key = (h.media_url, -1.0 if start is None else start, seconds)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    y, used_start = await _signal(h, start, seconds)

    def work():
        a = audio.analyze(y)
        a["window_start"] = used_start
        if bpm := audio.declared_bpm(h.title):
            a["tempo_estimated"], a["tempo"], a["tempo_source"] = a["tempo"], bpm, "title"
        return a, audio.render(y, a, title=h.title)
    result = await asyncio.to_thread(work)  # librosa is CPU-bound; keep the event loop free for other sessions
    _cache[key] = result
    while len(_cache) > 200:
        _cache.popitem(last=False)
    return result


def _target(target: str) -> Hit | None:
    if h := store.get(target):
        return h
    if not re.match(r"https?://", target.strip()):
        return None
    url = target.strip()
    h = Hit(source=httpx.URL(url).host, title=url.rsplit("/", 1)[-1] or url, media_url=url, page_url=url,
            kind="music-ref" if _is_streaming(url) else "audio")
    store.add(h)
    return store.get(h.id)


def _stack(pictures: list[bytes]) -> bytes:
    ims = [Image.open(io.BytesIO(p)) for p in pictures]
    out = Image.new("RGB", (max(i.width for i in ims), sum(i.height for i in ims) + 6 * (len(ims) - 1)), (0, 0, 0))
    y = 0
    for im in ims:
        out.paste(im, (0, y))
        y += im.height + 6
    return encode_within_budget([out], max_side=max(out.size))[0]


# --- tools ------------------------------------------------------------------------------------------------------

@mcp.tool()
async def music_inspire(query: str, limit: int = 15) -> str:
    """Reference tracks for a mood, genre or scene (YouTube, SoundCloud via own SearXNG), with length and channel.
    These are copyrighted references: use listen on an id to get tempo/key/energy, then similar_free_music to find
    something usable."""
    try:
        hits = await music.refs(query, _clamp(limit, 1, 40))
    except NetError as e:
        return f"Music search failed: {e}"
    for h in hits:
        store.add(h)
    lines = [_line(h) for h in hits]
    return f"Music references for “{query}”: {len(hits)}\n" + "\n".join(lines) if hits else f"Nothing found for “{query}”."


@mcp.tool()
async def free_music(query: str, limit: int = 15, license: LicensePolicy = "pd", kind: AudioKind = "music",
                     sources: list[str] | None = None) -> str:
    """Free music or sound effects: Openverse Audio (Freesound, Jamendo, Commons), Internet Archive, ccMixter and
    Free Music Archive. kind: music, sfx (sound effects/ambience) or any. license: "pd" (default) = public domain/CC0,
    "commercial" = also CC BY/BY-SA, "open" = any CC. Unclear rights are dropped. Internet Archive licenses are
    declared by uploaders: be suspicious of famous songs marked CC0. Use listen to hear a hit."""
    try:
        hits, notes = await music.search_all(query, _clamp(limit, 1, 40), license, kind, sources)
    except ValueError as e:
        return str(e)
    for h in hits:
        store.add(h)
        if h.source == "internet-archive":
            h.extra["note"] = "License declared by the uploader; check plausibility (covers of modern songs are not free)."
    text = f"Free {kind} ({license}) for “{query}”: {len(hits)}\n" + "\n".join(_line(h) for h in hits)
    if notes:
        text += "\n\nNotes: " + "; ".join(notes)
    return text


@mcp.tool()
async def sheet_music(query: str, limit: int = 10, license: LicensePolicy = "pd", sources: list[str] | None = None,
                      sheet: bool = True) -> list:
    """Public-domain or openly licensed sheet music from IMSLP and the Mutopia Project, with first-page previews on a
    contact sheet. IMSLP files count as free only if the composer died 70+ years ago (EU term), regardless of IMSLP's
    Canadian "Public Domain" label. Mutopia scores come with MIDI and LilyPond source (saved alongside by save).
    IMSLP PDFs cannot be downloaded by script: the result links the file page."""
    try:
        hits, notes = await scores.search_all(query, _clamp(limit, 1, 30), license, sources)
    except ValueError as e:
        return [str(e)]
    return await _present(f"Sheet music ({license}) for “{query}”", hits, sheet, notes, dedupe=False)


@mcp.tool()
async def listen(target: str, start: float | None = None, seconds: float = 90) -> list:
    """'Hear' a track: tempo, key (with confidence), loudness, dynamics, brightness, busyness and energy curve, plus
    a picture (waveform, mel spectrogram, energy line). target: an id (m/a) or any audio/YouTube/SoundCloud URL.
    Analyses `seconds` (max 300) from `start`; by default a window a third into the track to skip the intro."""
    h = _target(target)
    if not h:
        return [_missing_note([target]) + " Pass an id or an http(s) URL."]
    seconds = max(10.0, min(float(seconds), 300.0))
    try:
        a, png = await _analysis(h, start, seconds)
    except (audio.AudioError, NetError) as e:
        return [f"{h.id}: could not analyse ({e})"]
    text = (f"{_line(h)}\nWindow {a['window_start']:g}s + {seconds:g}s: {audio.describe(a)}\n"
            f"Energy curve (10 steps, 0–1): {a['energy_curve']}")
    if h.kind != "music-ref":
        text += f"\n{attribution_text(h)}"
    if h.extra.get("note"):
        text += f"\n{h.extra['note']}"
    return [text, McpImage(data=png, format="jpeg")]


@mcp.tool()
async def similar_free_music(target: str, limit: int = 8, license: LicensePolicy = "pd", query: str | None = None,
                             kind: AudioKind = "music") -> list:
    """Find free tracks that match a reference (id or URL, e.g. a YouTube link) in tempo (half/double time counts),
    key (circle of fifths, relative keys match), loudness and brightness. query: what to search for (default: words
    from the reference title, which works poorly for YouTube titles, so pass a genre/mood). Returns a ranked list
    and the spectrograms of the reference and the best matches."""
    ref = _target(target)
    if not ref:
        return [_missing_note([target]) + " Pass an id or an http(s) URL."]
    q = query or " ".join(re.findall(r"[^\W\d_]{3,}", ref.title)[:5])
    if not q:
        return ["Pass query=... (genre, mood or instrument) to search for candidates."]
    try:
        ref_a, ref_png = await _analysis(ref, None, 60)
    except (audio.AudioError, NetError) as e:
        return [f"Could not analyse the reference ({e})"]
    try:
        cands, notes = await music.search_all(q, min(_clamp(limit, 1, 20) * 2, 16), license, kind)
    except ValueError as e:
        return [str(e)]

    sem = asyncio.Semaphore(3)

    async def score(h: Hit):
        async with sem:
            try:
                a, png = await asyncio.wait_for(_analysis(h, None, 30), CANDIDATE_TIMEOUT)
                return audio.similarity(ref_a, a), h, a, png
            except (audio.AudioError, NetError, asyncio.TimeoutError):
                return None
    scored = sorted((r for r in await asyncio.gather(*(score(h) for h in cands)) if r), key=lambda r: -r[0])
    for _, h, _, _ in scored:
        store.add(h)
    best = scored[:_clamp(limit, 1, 20)]
    lines = [f"{s:.2f} · {_line(h)} · ≈{a['tempo']:g} BPM · {a['key']}" for s, h, a, _ in best]
    text = (f"Reference {ref.id}: {audio.describe(ref_a)}\nFree {kind} ({license}) via “{q}”, best match first "
            f"(score 0–1):\n" + "\n".join(lines))
    skipped = len(cands) - len(scored)
    if skipped:
        notes.append(f"{skipped} candidate(s) could not be analysed")
    if notes:
        text += "\n\nNotes: " + "; ".join(notes)
    pics = [ref_png] + [png for _, _, _, png in best[:3]]
    return [text, McpImage(data=_stack(pics), format="jpeg")]
