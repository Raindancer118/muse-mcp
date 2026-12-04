import asyncio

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


async def get_json(url: str, params: dict | None = None, headers: dict | None = None):
    try:
        r = await client().get(url, params=params, headers={"User-Agent": TOOL_UA, **_host_headers(url), **(headers or {})})
    except httpx.HTTPError as e:
        raise NetError(f"{type(e).__name__}: {e}") from e
    if r.status_code != 200:
        raise NetError(f"HTTP {r.status_code} from {httpx.URL(url).host}")
    try:
        return r.json()
    except ValueError as e:
        raise NetError(f"no JSON from {httpx.URL(url).host}") from e


async def fetch_image(url: str, referer: str | None = None, timeout: float = 20) -> bytes:
    try:
        return await _fetch_image(url, referer, timeout)
    except NetError as e:
        if "429" not in str(e):
            raise
        await asyncio.sleep(2)
        return await _fetch_image(url, referer, timeout)


async def _fetch_image(url: str, referer: str | None, timeout: float) -> bytes:
    headers = {"User-Agent": BROWSER_UA, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8", **_host_headers(url)}
    if referer:
        headers["Referer"] = referer
    try:
        async with client().stream("GET", url, headers=headers, timeout=timeout) as r:
            if r.status_code != 200:
                raise NetError(f"HTTP {r.status_code}")
            ctype = r.headers.get("content-type", "")
            if ctype and not ctype.startswith(("image/", "application/octet-stream", "binary/")):
                raise NetError(f"not an image ({ctype.split(';')[0]})")
            if int(r.headers.get("content-length") or 0) > MAX_IMAGE_BYTES:
                raise NetError("image too large")
            buf = bytearray()
            async for chunk in r.aiter_bytes():
                buf += chunk
                if len(buf) > MAX_IMAGE_BYTES:
                    raise NetError("image too large")
            return bytes(buf)
    except httpx.HTTPError as e:
        raise NetError(f"{type(e).__name__}") from e
