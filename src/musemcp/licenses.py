"""Normalises the many ways sources spell a license, and gates hits by a reuse policy.

Unknown or ambiguous rights are never treated as free (deny on ambiguity)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from .models import Hit

Policy = Literal["pd", "commercial", "open"]
POLICIES = ("pd", "commercial", "open")


@dataclass(frozen=True)
class License:
    code: str
    label: str
    url: str | None = None

    @property
    def public_domain(self) -> bool:
        return self.code in ("cc0", "pdm", "pd")

    @property
    def free(self) -> bool:
        return self.code != "unknown"

    @property
    def commercial(self) -> bool:
        return self.free and "nc" not in self.code.split("-")

    @property
    def modify(self) -> bool:
        return self.free and "nd" not in self.code.split("-")

    @property
    def attribution(self) -> bool:
        return self.code.startswith("by")

    @property
    def sharealike(self) -> bool:
        return "sa" in self.code.split("-")


_CC_PARTS = {"by", "sa", "nc", "nd"}
_PD_WORDS = ("public domain", "publicdomain", "no restrictions", "no known copyright", "pd-", "pd ")


def _cc_url(code: str, version: str | None) -> str | None:
    if code == "cc0":
        return "https://creativecommons.org/publicdomain/zero/1.0/"
    if code == "pdm":
        return "https://creativecommons.org/publicdomain/mark/1.0/"
    if code.startswith("by"):
        return f"https://creativecommons.org/licenses/{code}/{version or '4.0'}/"
    return None


def _label(code: str, version: str | None) -> str:
    if code == "cc0":
        return "CC0 1.0"
    if code == "pdm":
        return "Public Domain Mark 1.0"
    if code == "pd":
        return "Public domain"
    if code.startswith("by"):
        return f"CC {code.upper()}" + (f" {version}" if version else "")
    return "unknown"


_LONG_FORM = [("creative commons zero", "cc0"), ("creative commons ", "cc "), ("attribution", "by"),
              ("noncommercial", "nc"), ("non-commercial", "nc"), ("sharealike", "sa"), ("share-alike", "sa"),
              ("noderivatives", "nd"), ("noderivs", "nd")]


def classify(raw: str | None, url: str | None = None, label: str | None = None) -> License:
    s = (raw or "").strip().lower()
    if s.startswith("creative commons"):
        for long, short in _LONG_FORM:
            s = s.replace(long, short)
    version = None
    if m := re.search(r"(\d+\.\d+)", s):
        version = m.group(1)

    code = "unknown"
    if "rightsstatements.org" in s:
        pass  # NoC-US/-NC/-CR/-OKLR all carry territorial or contractual limits: not free for us
    elif "publicdomain/zero" in s or re.fullmatch(r"cc[- ]?0( \d\.\d)?|cc[- ]?zero", s):
        code = "cc0"
    elif "licenses/publicdomain" in s:  # retired CC public domain dedication, still common on archive.org
        code = "pd"
    elif "publicdomain/mark" in s or re.fullmatch(r"pdm( \d\.\d)?", s):
        code = "pdm"
    elif m := re.search(r"licenses/([a-z-]+)/", s):
        code = m.group(1) if set(m.group(1).split("-")) <= _CC_PARTS else "unknown"
    elif m := re.fullmatch(r"(?:cc[- ])?((?:by|sa|nc|nd)(?:-(?:by|sa|nc|nd))*)(?: \d\.\d)?(?: [a-z]{2,})?", s):
        code = m.group(1)
    elif s.startswith("pd-us") or "in the united states" in s:
        pass  # US-only public domain is not public domain in the EU
    elif s and (any(w in s for w in _PD_WORDS) or s == "pd"):
        code = "pd"

    if code != "unknown" and code.startswith("by") is False and code not in ("cc0", "pdm", "pd"):
        code = "unknown"  # e.g. bare "sa"
    return License(code=code, label=label or _label(code, version), url=url or _cc_url(code, version))


def allowed(lic: License | None, policy: str) -> bool:
    if policy not in POLICIES:
        raise ValueError(f"unknown license policy {policy!r}, use one of {POLICIES}")
    if lic is None or not lic.free:
        return False
    if policy == "pd":
        return lic.public_domain
    if policy == "commercial":
        return lic.commercial and lic.modify
    return True


def attribution_text(h: Hit) -> str:
    lic = h.license
    title = f'"{h.title}"' if h.title else "Untitled"
    by = f" by {h.creator}" if h.creator else ""
    where = f" ({h.page_url})" if h.page_url else ""
    if lic is None or not lic.free:
        return f"{title}{by}{where}. License unknown: reference/inspiration only, do not publish."
    if lic.public_domain:
        return f"{title}{by}{where}, {lic.label}, via {h.source}."
    terms = f", {lic.url}" if lic.url else ""
    return f"{title}{by}{where}, licensed under {lic.label}{terms}, via {h.source}."
