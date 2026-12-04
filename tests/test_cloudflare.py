import httpx

from musemcp import net


def _resp(status, body="", headers=None):
    return httpx.Response(status, text=body, headers=headers or {}, request=httpx.Request("GET", "https://x.org/"))


def test_challenge_detection():
    assert net.is_cf_challenge(_resp(403, "<title>Just a moment...</title>"))
    assert net.is_cf_challenge(_resp(503, "", {"cf-mitigated": "challenge"}))
    assert not net.is_cf_challenge(_resp(403, '{"error": "forbidden"}'))
    assert not net.is_cf_challenge(_resp(200, "Just a moment"))


def test_clearance_cache_expires(monkeypatch):
    net._clearance.clear()
    t = [1000.0]
    monkeypatch.setattr(net.time, "monotonic", lambda: t[0])
    net._remember_clearance("www.loc.gov", {"userAgent": "UA", "cookies": [{"name": "cf_clearance", "value": "v"}]})
    assert net._cf_headers("www.loc.gov") == {"User-Agent": "UA", "Cookie": "cf_clearance=v"}
    assert net._cf_headers("other.org") == {}
    t[0] += net.CLEARANCE_TTL + 1
    assert net._cf_headers("www.loc.gov") == {}
