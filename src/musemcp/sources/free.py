"""Public-domain and openly licensed images from aggregators, archives and museum open-access APIs.

Every hit carries a normalised License; callers gate with licenses.allowed()."""
from __future__ import annotations

import asyncio
import html
import os
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

from ..licenses import classify, allowed, License
from ..models import Hit
from ..net import get_json, NetError

CC0 = classify("CC0")


def _strip_html(s: str | None) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def _drop_tracking(url: str | None) -> str | None:
    if not url:
        return url
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not k.startswith("utm_")]
    return urlunsplit(p._replace(query=urlencode(q)))


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _first(v):
    return v[0] if isinstance(v, list) and v else v


def _creator(s: str | None) -> str | None:
    s = _strip_html(s).split("\n")[0].strip()
    s = re.sub(r"\s*\([^)]*\d{4}[^)]*\)\s*$", "", s)  # "Edward Hopper (American, 1882–1967)"
    return s or None


# --- parsers (pure) ---------------------------------------------------------------------------------------------

def parse_openverse(d: dict) -> list[Hit]:
    hits = []
    for x in d.get("results", []):
        lic = classify(f"{x.get('license')} {x.get('license_version') or ''}".strip(), url=x.get("license_url"))
        hits.append(Hit(source=f"openverse/{x.get('source')}", kind="free", title=x.get("title") or "Untitled",
                        image_url=x["url"], thumb_url=x.get("thumbnail"), page_url=x.get("foreign_landing_url"),
                        width=x.get("width"), height=x.get("height"), creator=x.get("creator"), license=lic))
    return hits


def parse_commons(d: dict) -> list[Hit]:
    pages = sorted((d.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    hits = []
    for p in pages:
        ii = (p.get("imageinfo") or [None])[0]
        if not ii:
            continue
        meta = ii.get("extmetadata") or {}
        val = lambda k: (meta.get(k) or {}).get("value")  # noqa: E731
        title = re.sub(r"^File:|\.\w{3,4}$", "", p.get("title", ""))
        lic = classify(val("LicenseShortName"), url=val("LicenseUrl"))
        if lic.code == "unknown" and str(val("Copyrighted")).lower() == "false":
            lic = classify("Public domain")
        hits.append(Hit(source="wikimedia-commons", kind="free", title=title, image_url=_drop_tracking(ii["url"]),
                        thumb_url=_drop_tracking(ii.get("thumburl")), page_url=ii.get("descriptionurl"),
                        width=ii.get("width"), height=ii.get("height"), creator=_creator(val("Artist")), license=lic,
                        extra={"description": _strip_html(val("ImageDescription"))[:300]}))
    return hits


def parse_met_object(d: dict) -> Hit | None:
    if not d.get("isPublicDomain") or not d.get("primaryImage"):
        return None
    title = d.get("title") or "Untitled"
    if d.get("objectDate"):
        title += f" ({d['objectDate']})"
    return Hit(source="met-museum", kind="free", title=title, image_url=d["primaryImage"],
               thumb_url=d.get("primaryImageSmall"), page_url=d.get("objectURL"),
               creator=d.get("artistDisplayName") or None, license=CC0)


def parse_aic(d: dict) -> list[Hit]:
    iiif = (d.get("config") or {}).get("iiif_url", "https://www.artic.edu/iiif/2")
    hits = []
    for x in d.get("data", []):
        if not x.get("image_id") or not x.get("is_public_domain"):
            continue
        t = x.get("thumbnail") or {}
        title = x.get("title") or "Untitled"
        if x.get("date_display"):
            title += f" ({x['date_display']})"
        hits.append(Hit(source="art-institute-chicago", kind="free", title=title,
                        image_url=f"{iiif}/{x['image_id']}/full/1686,/0/default.jpg",
                        thumb_url=f"{iiif}/{x['image_id']}/full/400,/0/default.jpg",
                        page_url=f"https://www.artic.edu/artworks/{x['id']}", width=t.get("width"),
                        height=t.get("height"), creator=_creator(x.get("artist_display")), license=CC0))
    return hits


def parse_cleveland(d: dict) -> list[Hit]:
    hits = []
    for x in d.get("data", []):
        web = (x.get("images") or {}).get("web") or {}
        if not web.get("url") or x.get("share_license_status") != "CC0":
            continue
        title = x.get("title") or "Untitled"
        if x.get("creation_date"):
            title += f" ({x['creation_date']})"
        cr = [c.get("description") for c in x.get("creators") or [] if c.get("description")]
        hits.append(Hit(source="cleveland-museum", kind="free", title=title, image_url=web["url"],
                        page_url=x.get("url"), width=_int(web.get("width")), height=_int(web.get("height")),
                        creator=_creator(cr[0]) if cr else None, license=CC0))
    return hits


NASA_LICENSE = License(code="pd", label="Public domain (NASA media, US gov work)",
                       url="https://www.nasa.gov/nasa-brand-center/images-and-media/")


def parse_nasa(d: dict) -> list[Hit]:
    hits = []
    for it in (d.get("collection") or {}).get("items", []):
        data = (it.get("data") or [{}])[0]
        links = it.get("links") or []
        if not links or not data.get("nasa_id"):
            continue
        thumb = links[0]["href"]
        base = re.sub(r"~\w+\.jpg$", "", thumb)
        creator = data.get("secondary_creator") or data.get("photographer") or data.get("center")
        hits.append(Hit(source="nasa", kind="free", title=data.get("title") or data["nasa_id"],
                        image_url=f"{base}~large.jpg", thumb_url=thumb,
                        page_url=f"https://images.nasa.gov/details/{data['nasa_id']}", creator=creator,
                        license=NASA_LICENSE, extra={"original": f"{base}~orig.jpg",
                                                     "note": "Check credits: third-party material in NASA's library "
                                                             "can be copyrighted."}))
    return hits


def parse_europeana(d: dict) -> list[Hit]:
    hits = []
    for x in d.get("items", []):
        img = _first(x.get("edmIsShownBy"))
        if not img:
            continue
        guid = x.get("guid") or ""
        hits.append(Hit(source=f"europeana/{_first(x.get('dataProvider')) or '?'}", kind="free",
                        title=_first(x.get("title")) or "Untitled", image_url=img,
                        thumb_url=_first(x.get("edmPreview")), page_url=guid.split("?")[0] or None,
                        creator=_first(x.get("dcCreator")), license=classify(_first(x.get("rights")))))
    return hits


def parse_smithsonian(d: dict) -> list[Hit]:
    hits = []
    for row in (d.get("response") or {}).get("rows", []):
        c = row.get("content") or {}
        dnr = c.get("descriptiveNonRepeating") or {}
        media = [m for m in ((dnr.get("online_media") or {}).get("media") or [])
                 if m.get("type") == "Images" and (m.get("usage") or {}).get("access") == "CC0" and m.get("content")]
        if not media:
            continue
        m = media[0]
        names = (c.get("freetext") or {}).get("name") or []
        hits.append(Hit(source="smithsonian", kind="free", title=row.get("title") or "Untitled",
                        image_url=f"{m['content']}&max=1600", thumb_url=f"{m['content']}&max=400",
                        page_url=dnr.get("record_link"), width=m.get("width"), height=m.get("height"),
                        creator=names[0].get("content") if names else None, license=CC0))
    return hits


def parse_wellcome(d: dict) -> list[Hit]:
    hits = []
    for w in d.get("results", []):
        loc = next((l for it in w.get("items") or [] for l in it.get("locations") or []
                    if (l.get("locationType") or {}).get("id") == "iiif-image" and l.get("url")), None)
        if not loc:
            continue
        base = loc["url"].removesuffix("/info.json")
        agents = [c.get("agent", {}).get("label") for c in w.get("contributors") or []]
        hits.append(Hit(source="wellcome-collection", kind="free", title=w.get("title") or "Untitled",
                        image_url=f"{base}/full/1600,/0/default.jpg", thumb_url=f"{base}/full/400,/0/default.jpg",
                        page_url=f"https://wellcomecollection.org/works/{w['id']}",
                        creator=next((a for a in agents if a), None),
                        license=classify((loc.get("license") or {}).get("id"))))
    return hits


_AAT_ENGLISH = "300388277"


def parse_rijks(obj: dict, visual: dict, digital: dict) -> Hit | None:
    """Linked Art chain: object -> shows (VisualItem, carries the image rights) -> digitally_shown_by -> IIIF URL."""
    access = next((a.get("id") for a in digital.get("access_point") or [] if a.get("id")), None)
    if not access:
        return None
    base = re.sub(r"/full/[^/]+/0/default\.\w+$", "", access)
    names = [n for n in obj.get("identified_by") or [] if n.get("type") == "Name" and n.get("content")]
    en = next((n for n in names if any(_AAT_ENGLISH in (l.get("id") or "") for l in n.get("language") or [])), None)
    rights = next((c.get("id") for r in visual.get("subject_to") or [] for c in r.get("classified_as") or []
                   if "creativecommons.org" in (c.get("id") or "") or "rightsstatements.org" in (c.get("id") or "")),
                  None)
    return Hit(source="rijksmuseum", kind="free", title=(en or (names[0] if names else {})).get("content", "Untitled"),
               image_url=f"{base}/full/1600,/0/default.jpg", thumb_url=f"{base}/full/400,/0/default.jpg",
               page_url=obj.get("id"), license=classify(rights))


# --- fetchers --------------------------------------------------------------------------------------------------

async def openverse(q: str, n: int, policy: str) -> list[Hit]:
    params = {"q": q, "page_size": min(n, 50)}
    if policy == "pd":
        params["license"] = "cc0,pdm"
    elif policy == "commercial":
        params["license_type"] = "commercial,modification"
    return parse_openverse(await get_json("https://api.openverse.org/v1/images/", params))


async def commons(q: str, n: int, policy: str) -> list[Hit]:
    search = f"{q} filetype:bitmap"
    if policy == "pd":  # structured data: license CC0 or copyright status public domain
        search += " haswbstatement:P275=Q6938433|P6216=Q19652"
    d = await get_json("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search", "gsrsearch": search,
        "gsrnamespace": 6, "gsrlimit": min(n * 2, 50), "prop": "imageinfo",
        "iiprop": "url|size|extmetadata", "iiurlwidth": 400,
        "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|ImageDescription|Copyrighted"})
    return parse_commons(d)


async def met(q: str, n: int, policy: str) -> list[Hit]:
    base = "https://collectionapi.metmuseum.org/public/collection"
    d = await get_json(f"{base}/v1.1/search", {"q": q, "hasImages": "true", "isPublicDomain": "true",
                                               "offset": 0, "limit": min(n, 12)})
    ids = (d.get("objectIDs") or [])[:min(n, 12)]

    async def one(i):
        try:
            return parse_met_object(await get_json(f"{base}/v1/objects/{i}"))
        except NetError:
            return None
    return [h for h in await asyncio.gather(*(one(i) for i in ids)) if h]


async def aic(q: str, n: int, policy: str) -> list[Hit]:
    return parse_aic(await get_json("https://api.artic.edu/api/v1/artworks/search", {
        "q": q, "query[term][is_public_domain]": "true", "limit": min(n, 50),
        "fields": "id,title,image_id,artist_display,date_display,is_public_domain,thumbnail"}))


async def cleveland(q: str, n: int, policy: str) -> list[Hit]:
    return parse_cleveland(await get_json("https://openaccess-api.clevelandart.org/api/artworks/",
                                          {"q": q, "cc0": 1, "has_image": 1, "limit": min(n, 50)}))


async def nasa(q: str, n: int, policy: str) -> list[Hit]:
    return parse_nasa(await get_json("https://images-api.nasa.gov/search",
                                     {"q": q, "media_type": "image", "page_size": min(n, 50)}))


async def europeana(q: str, n: int, policy: str) -> list[Hit]:
    return parse_europeana(await get_json("https://api.europeana.eu/record/v2/search.json", {
        "wskey": os.environ.get("EUROPEANA_API_KEY", "api2demo"), "query": q, "reusability": "open",
        "media": "true", "rows": min(n, 50), "profile": "rich"}))


async def smithsonian(q: str, n: int, policy: str) -> list[Hit]:
    return parse_smithsonian(await get_json("https://api.si.edu/openaccess/api/v1.0/search", {
        "q": f"{q} AND online_media_type:Images AND media_usage:CC0", "rows": min(n, 50),
        "api_key": os.environ.get("SMITHSONIAN_API_KEY", "DEMO_KEY")}))


async def wellcome(q: str, n: int, policy: str) -> list[Hit]:
    # workType k = Pictures; license filter server-side, parse re-checks it
    return parse_wellcome(await get_json("https://api.wellcomecollection.org/catalogue/v2/works", {
        "query": q, "workType": "k", "items.locations.license": "cc0,pdm", "pageSize": min(n, 50),
        "include": "items,contributors"}))


async def rijksmuseum(q: str, n: int, policy: str) -> list[Hit]:
    ld = {"Accept": "application/ld+json"}

    async def facet(name):
        d = await get_json("https://data.rijksmuseum.nl/search/collection", {name: q, "imageAvailable": "true"}, ld)
        return [i["id"] for i in d.get("orderedItems") or [] if i.get("id")]

    # faceted search only (no full text): titles are mostly Dutch, so creator + title merged
    by_creator, by_title = await asyncio.gather(facet("creator"), facet("title"))
    ids = list(dict.fromkeys(by_creator + by_title))[:min(n, 8)]

    async def one(oid):
        try:
            obj = await get_json(oid, headers=ld)
            vi = await get_json(obj["shows"][0]["id"], headers=ld)
            dig = await get_json(vi["digitally_shown_by"][0]["id"], headers=ld)
            return parse_rijks(obj, vi, dig)
        except (NetError, KeyError, IndexError, TypeError):
            return None
    return [h for h in await asyncio.gather(*(one(i) for i in ids)) if h]


SOURCES = {"openverse": openverse, "commons": commons, "met": met, "aic": aic, "cleveland": cleveland,
           "nasa": nasa, "europeana": europeana, "smithsonian": smithsonian, "wellcome": wellcome,
           "rijksmuseum": rijksmuseum}


def default_sources() -> list[str]:
    # DEMO_KEY is shared by everyone and exhausted within a few calls: only on by default with an own key
    return [n for n in SOURCES if n != "smithsonian" or os.environ.get("SMITHSONIAN_API_KEY")]


def interleave(groups: list[list[Hit]]) -> list[Hit]:
    out, seen, i = [], set(), 0
    while any(i < len(g) for g in groups):
        for g in groups:
            if i < len(g) and g[i].image_url not in seen:
                seen.add(g[i].image_url)
                out.append(g[i])
        i += 1
    return out


async def search_all(q: str, limit: int, policy: str, sources: list[str] | None = None,
                     timeout: float = 25) -> tuple[list[Hit], list[str]]:
    names = sources or default_sources()
    unknown = [s for s in names if s not in SOURCES]
    if unknown:
        raise ValueError(f"unknown sources {unknown}, available: {list(SOURCES)}")
    per = max(4, -(-limit * 2 // len(names)))

    async def run(name):
        try:
            hits = await asyncio.wait_for(SOURCES[name](q, per, policy), timeout)
            return [h for h in hits if allowed(h.license, policy)], None
        except (NetError, asyncio.TimeoutError, KeyError, TypeError, ValueError) as e:
            return [], f"{name}: {type(e).__name__} {e}".strip()

    results = await asyncio.gather(*(run(n) for n in names))
    notes = [err for _, err in results if err]
    return interleave([hits for hits, _ in results])[:limit], notes
