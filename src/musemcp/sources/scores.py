"""Sheet music: IMSLP (MediaWiki API, per-file rights, EU term checked against the composer's death year) and
the Mutopia Project (LilyPond engravings with PDF, MIDI and source)."""
from __future__ import annotations

import html as htmlmod
import re
from datetime import date

from ..licenses import allowed, classify, License
from ..models import Hit
from ..net import get_json, get_response, NetError
from .fanout import fan_out

IMSLP_API = "https://imslp.org/api.php"
IMSLP_NOTE = "IMSLP blocks scripted PDF downloads: open the file page in a browser to download."


def parse_imslp_files(wikitext: str) -> list[dict]:
    files = []
    for block in re.findall(r"\{\{#fte:imslpfile(.*?)\n\}\}", wikitext, flags=re.S):
        field = lambda k: (re.search(rf"\|{k}=([^\n|]*)", block) or [None, None])[1]  # noqa: E731
        name = field("File Name 1")
        if name and name.strip().lower().endswith(".pdf"):
            files.append({"file": name.strip(), "description": (field("File Description 1") or "").strip(),
                          "copyright": (field("Copyright") or "").strip(), "thumb": (field("Thumb Filename") or "").strip()})
    return files


def composer_of(title: str) -> str | None:
    m = re.search(r"\(([^()]+)\)\s*$", title)
    return m.group(1) if m else None


def died_year(wikitext: str) -> int | None:
    m = re.search(r"\|Died Year=(\d{3,4})", wikitext)
    return int(m.group(1)) if m else None


def imslp_license(copyright_field: str, died: int | None, year: int | None = None) -> License:
    """IMSLP's "Public Domain" is Canadian law. In the EU a composition is free from 1 January of the 71st year
    after the composer's death; without that we cannot vouch for any license on the file."""
    year = year or date.today().year
    if died is None or year < died + 71:
        return License(code="unknown", label="not public domain in the EU (composer died < 70 years ago or unknown)")
    return classify(copyright_field)


def parse_mutopia(page: str) -> list[Hit]:
    hits = []
    for table in re.findall(r'<table class="table-bordered result-table">(.*?)</table>', page, flags=re.S):
        cells = [htmlmod.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<td>(.*?)</td>", table, re.S)]
        links = dict((label.strip().lower(), href) for href, label in
                     re.findall(r'<a href="([^"]+)">([^<]+)</a>', table))
        pdf = next((h for label, h in links.items() if label.startswith("a4 .pdf")), None) or \
            next((h for label, h in links.items() if label.endswith(".pdf file")), None)
        if not pdf or len(cells) < 2:
            continue
        opus = cells[2] if len(cells) > 2 and cells[2] else ""
        instrument = cells[4] if len(cells) > 4 else ""
        title = " ".join(x for x in (cells[0], opus) if x) + (f" ({instrument})" if instrument else "")
        creator = re.sub(r"^by\s+|\s*\([^)]*\)\s*$", "", cells[1]).strip() or None
        license_text = next((label for label in links if "creative commons" in label or "public domain" in label), "")
        info = next((h for label, h in links.items() if label == "more information"), None)
        hits.append(Hit(source="mutopia", kind="score", title=title, media_url=pdf,
                        thumb_url=next((h for label, h in links.items() if label == "preview image"), None),
                        page_url=f"https://www.mutopiaproject.org/cgibin/{info}" if info else None, creator=creator,
                        license=classify(license_text),
                        extra={"midi": next((h for label, h in links.items() if label == ".mid file"), None),
                               "lilypond": next((h for label, h in links.items() if label == ".ly file"), None)}))
    return hits


# --- fetchers ---------------------------------------------------------------------------------------------------

async def _wikitexts(titles: list[str]) -> dict[str, str]:
    if not titles:
        return {}
    d = await get_json(IMSLP_API, {"action": "query", "titles": "|".join(titles), "prop": "revisions",
                                   "rvprop": "content", "format": "json"})
    out = {}
    for p in (d.get("query") or {}).get("pages", {}).values():
        revs = p.get("revisions") or []
        if revs:
            out[p["title"]] = revs[0].get("*") or ""
    return out


async def _file_urls(names: list[str]) -> dict[str, str]:
    if not names:
        return {}
    d = await get_json(IMSLP_API, {"action": "query", "titles": "|".join(f"File:{n}" for n in names),
                                   "prop": "imageinfo", "iiprop": "url", "format": "json"})
    out = {}
    for p in (d.get("query") or {}).get("pages", {}).values():
        info = (p.get("imageinfo") or [None])[0]
        if info:
            out[p["title"].removeprefix("File:").replace(" ", "_")] = "https:" + info["url"] \
                if info["url"].startswith("//") else info["url"]
    return out


async def imslp(q: str, n: int, policy: str) -> list[Hit]:
    d = await get_json(IMSLP_API, {"action": "query", "list": "search", "srsearch": q, "srnamespace": 0,
                                   "srlimit": min(n * 2, 20), "format": "json"})
    titles = [x["title"] for x in d["query"]["search"] if composer_of(x["title"])][:min(n, 10)]
    texts = await _wikitexts(titles)
    composers = sorted({c for t in titles if (c := composer_of(t))})
    cats = await _wikitexts([f"Category:{c}" for c in composers])
    died = {c: died_year(cats.get(f"Category:{c}", "")) for c in composers}

    picks = []
    for t in titles:
        comp = composer_of(t)
        for f in parse_imslp_files(texts.get(t, "")):
            lic = imslp_license(f["copyright"], died.get(comp))
            if allowed(lic, policy):
                picks.append((t, comp, f, lic))
                break
    urls = await _file_urls([p[2]["file"] for p in picks] + [p[2]["thumb"] for p in picks if p[2]["thumb"]])
    hits = []
    for t, comp, f, lic in picks:
        file_key = f["file"].replace(" ", "_")
        work = re.sub(r"\s*\([^()]+\)\s*$", "", t)
        hits.append(Hit(source="imslp", kind="score", title=f"{work} – {f['description'] or 'score'}",
                        media_url=urls.get(file_key, f"https://imslp.org/wiki/File:{file_key}"),
                        thumb_url=urls.get(f["thumb"].replace(" ", "_")) if f["thumb"] else None,
                        page_url=f"https://imslp.org/wiki/{t.replace(' ', '_')}", creator=comp, license=lic,
                        extra={"file_page": f"https://imslp.org/wiki/File:{file_key}", "note": IMSLP_NOTE,
                               "composer_died": died.get(comp)}))
    return hits


async def mutopia(q: str, n: int, policy: str) -> list[Hit]:
    r = await get_response("https://www.mutopiaproject.org/cgibin/make-table.cgi", {"searchingfor": q})
    if r.status_code != 200:
        raise NetError(f"HTTP {r.status_code} from mutopiaproject.org")
    return parse_mutopia(r.text)[:n]


SOURCES = {"imslp": imslp, "mutopia": mutopia}


async def search_all(q: str, limit: int, policy: str, sources: list[str] | None = None,
                     timeout: float = 30) -> tuple[list[Hit], list[str]]:
    return await fan_out(SOURCES, sources or list(SOURCES), limit, policy, timeout, q=q, policy=policy)

