import asyncio
import os
import time

import httpx

BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
TOOL_UA = "muse-mcp/0.1 (image search for a personal assistant)"
MAX_IMAGE_BYTES = 25 * 1024 * 1024


# Hosts that want an identifying header (AIC sits behind Cloudflare and lets only these through)
# Wikimedia throttles browser-looking clients hard and wants tools to identify themselves.
_HOST_HEADERS = {"artic.edu": {"AIC-User-Agent": TOOL_UA}, "wikimedia.org": {"User-Agent": TOOL_UA}}


def _host_headers(url: str) -> dict:
    host = httpx.URL(url).host
    return next((h for suffix, h in _HOST_HEADERS.items() if host == suffix or host.endswith("." + suffix)), {})


class NetError(RuntimeError):
    pass


_clients: dict[int, httpx.AsyncClient] = {}
_per_loop: dict[tuple[int, str], object] = {}


def loop_local(name: str, factory):
    """asyncio primitives bind to the loop that first uses them; keep one per loop."""
    key = (id(asyncio.get_running_loop()), name)
    if key not in _per_loop:
        _per_loop[key] = factory()
    return _per_loop[key]


def client() -> httpx.AsyncClient:
    """One pooled client per event loop (the HTTP server and pytest use different loops)."""
    loop = id(asyncio.get_running_loop())
    c = _clients.get(loop)
    if c is None or c.is_closed:
        c = httpx.AsyncClient(timeout=httpx.Timeout(25, connect=10), follow_redirects=True,
                              limits=httpx.Limits(max_connections=32))
        _clients[loop] = c
    return c


# --- Cloudflare: solve the challenge once per host with a local FlareSolverr, then reuse cf_clearance ---------
FLARESOLVERR_URL = os.environ.get("FLARESOLVERR_URL", "http://127.0.0.1:8191")
CLEARANCE_TTL = 20 * 60  # cf_clearance usually lives 30 min; renew a bit earlier
_clearance: dict[str, tuple[dict, float]] = {}


def is_cf_challenge(r: httpx.Response) -> bool:
    if r.status_code not in (403, 503):
        return False
    return r.headers.get("cf-mitigated") == "challenge" or "Just a moment" in r.text[:2000]


def _remember_clearance(host: str, solution: dict) -> None:
    cookie = "; ".join(f"{c['name']}={c['value']}" for c in solution.get("cookies") or [])
    _clearance[host] = ({"User-Agent": solution["userAgent"], "Cookie": cookie}, time.monotonic() + CLEARANCE_TTL)


def _cf_headers(host: str) -> dict:
    entry = _clearance.get(host)
    if not entry or entry[1] < time.monotonic():
        return {}
    return entry[0]


async def _solve(url: str) -> bool:
    host = httpx.URL(url).host
    async with loop_local(f"cf:{host}", asyncio.Lock):
        if _cf_headers(host):
            return True  # another request solved it meanwhile
        try:
            r = await client().post(f"{FLARESOLVERR_URL}/v1", timeout=90,
                                    json={"cmd": "request.get", "url": url, "maxTimeout": 60000})
            data = r.json()
        except (httpx.HTTPError, ValueError):
            return False
        if data.get("status") != "ok" or not data.get("solution", {}).get("cookies"):
            return False
        _remember_clearance(host, data["solution"])
        return True


async def _get(url: str, params: dict | None, headers: dict | None) -> httpx.Response:
    h = {"User-Agent": TOOL_UA, **_host_headers(url), **(headers or {}), **_cf_headers(httpx.URL(url).host)}
    try:
        return await client().get(url, params=params, headers=h)
    except httpx.HTTPError as e:
        raise NetError(f"{type(e).__name__}: {e}") from e


async def get_response(url: str, params: dict | None = None, headers: dict | None = None) -> httpx.Response:
    r = await _get(url, params, headers)
    if is_cf_challenge(r):
        if not await _solve(str(r.request.url)):
            raise NetError(f"Cloudflare challenge at {httpx.URL(url).host} and FlareSolverr unavailable")
        r = await _get(url, params, headers)
    return r


async def get_json(url: str, params: dict | None = None, headers: dict | None = None):
    r = await get_response(url, params, headers)
    if r.status_code != 200:
        raise NetError(f"HTTP {r.status_code} from {httpx.URL(url).host}")
    try:
        return r.json()
    except ValueError as e:
        raise NetError(f"no JSON from {httpx.URL(url).host}") from e


_MEDIA_TYPES = {"image": ("image/",), "audio": ("audio/", "application/ogg", "video/ogg"), "pdf": ("application/pdf",)}
_ACCEPT = {"image": "image/avif,image/webp,image/*,*/*;q=0.8", "audio": "audio/*,*/*;q=0.8",
           "pdf": "application/pdf,*/*;q=0.8"}
_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif", "image/tiff": "tif",
        "audio/mpeg": "mp3", "audio/ogg": "ogg", "application/ogg": "ogg", "audio/flac": "flac", "audio/x-flac": "flac",
        "audio/wav": "wav", "audio/x-wav": "wav", "audio/mp4": "m4a", "application/pdf": "pdf"}
_KNOWN_EXT = set(_EXT.values()) | {"jpeg", "oga", "opus", "aiff", "mid", "midi", "ly", "xml", "mxl"}


def media_ok(content_type: str, kind: str) -> bool:
    ctype = content_type.split(";")[0].strip().lower()
    return not ctype or ctype.startswith(_MEDIA_TYPES[kind] + ("application/octet-stream", "binary/"))


def extension_for(url: str, content_type: str) -> str:
    suffix = httpx.URL(url).path.rsplit("/", 1)[-1].rpartition(".")[2].lower()
    if suffix in _KNOWN_EXT:
        return suffix
    return _EXT.get(content_type.split(";")[0].strip().lower(), "bin")


async def fetch_media(url: str, kind: str = "image", referer: str | None = None, timeout: float = 20,
                      max_bytes: int = MAX_IMAGE_BYTES, any_type: bool = False) -> tuple[bytes, str]:
    """Download an image/audio file/PDF, checking type (unless any_type) and size. Returns (data, content_type)."""
    try:
        return await _fetch(url, kind, referer, timeout, max_bytes, any_type)
    except NetError as e:
        if "429" not in str(e):
            raise
        await asyncio.sleep(2)
        return await _fetch(url, kind, referer, timeout, max_bytes, any_type)


async def fetch_image(url: str, referer: str | None = None, timeout: float = 20) -> bytes:
    return (await fetch_media(url, "image", referer, timeout))[0]


async def _fetch(url: str, kind: str, referer: str | None, timeout: float, max_bytes: int,
                 any_type: bool = False) -> tuple[bytes, str]:
    host = httpx.URL(url).host
    headers = {"User-Agent": BROWSER_UA, "Accept": _ACCEPT[kind], **_host_headers(url), **_cf_headers(host)}
    if referer:
        headers["Referer"] = referer
    try:
        async with client().stream("GET", url, headers=headers, timeout=timeout) as r:
            if r.status_code != 200:
                raise NetError(f"HTTP {r.status_code}")
            ctype = r.headers.get("content-type", "")
            if not any_type and not media_ok(ctype, kind):
                raise NetError(f"not {kind} ({ctype.split(';')[0]})")
            if int(r.headers.get("content-length") or 0) > max_bytes:
                raise NetError(f"{kind} too large")
            buf = bytearray()
            async for chunk in r.aiter_bytes():
                buf += chunk
                if len(buf) > max_bytes:
                    raise NetError(f"{kind} too large")
            return bytes(buf), ctype
    except httpx.HTTPError as e:
        raise NetError(f"{type(e).__name__}") from e
