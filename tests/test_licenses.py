import pytest
from musemcp.licenses import classify, allowed, attribution_text
from musemcp.models import Hit


@pytest.mark.parametrize("raw,code", [
    ("CC0", "cc0"), ("cc0", "cc0"), ("CC0 1.0", "cc0"),
    ("pdm", "pdm"), ("Public domain", "pd"), ("PD-old-70", "pd"), ("PD-US", "unknown"), ("No restrictions", "pd"),
    ("http://creativecommons.org/publicdomain/zero/1.0/", "cc0"),
    ("http://creativecommons.org/publicdomain/mark/1.0/", "pdm"),
    ("CC BY-SA 4.0", "by-sa"), ("by-nc-sa", "by-nc-sa"), ("CC BY 2.0", "by"),
    ("http://creativecommons.org/licenses/by-sa/3.0/", "by-sa"),
    ("https://creativecommons.org/licenses/by-nc-nd/4.0/", "by-nc-nd"),
    ("http://rightsstatements.org/vocab/InC/1.0/", "unknown"),
    ("http://rightsstatements.org/vocab/NoC-US/1.0/", "unknown"),
    ("Creative Commons Attribution-ShareAlike 3.0", "by-sa"), ("Creative Commons Zero 1.0", "cc0"),
    ("Creative Commons Attribution-NonCommercial-NoDerivs 4.0", "by-nc-nd"), ("Creative Commons Attribution 4.0", "by"),
    ("Creative Commons Attribution-NoDerivatives 4.0", "by-nd"),
    ("http://creativecommons.org/licenses/publicdomain/", "pd"),
    ("All rights reserved", "unknown"), (None, "unknown"), ("", "unknown"),
])
def test_classify_codes(raw, code):
    assert classify(raw).code == code


def test_flags():
    pd, by, nc, nd, sa = (classify(x) for x in ("CC0", "CC BY 4.0", "by-nc", "by-nd", "by-sa"))
    assert pd.public_domain and pd.commercial and pd.modify and not pd.attribution
    assert not by.public_domain and by.commercial and by.attribution
    assert not nc.commercial and nc.modify
    assert nd.commercial and not nd.modify
    assert sa.sharealike and sa.commercial
    assert not classify(None).free


def test_version_kept_in_label():
    assert classify("CC BY-SA 4.0").label == "CC BY-SA 4.0"
    assert classify("https://creativecommons.org/licenses/by/2.0/").label == "CC BY 2.0"


@pytest.mark.parametrize("raw,pd,commercial,open_", [
    ("CC0", True, True, True), ("pdm", True, True, True), ("CC BY 4.0", False, True, True),
    ("by-sa", False, True, True), ("by-nc", False, False, True), ("All rights reserved", False, False, False),
])
def test_policy_gate(raw, pd, commercial, open_):
    lic = classify(raw)
    assert allowed(lic, "pd") is pd
    assert allowed(lic, "commercial") is commercial
    assert allowed(lic, "open") is open_


def test_unknown_policy_rejected():
    with pytest.raises(ValueError):
        allowed(classify("CC0"), "whatever")


def test_attribution_text():
    h = Hit(source="flickr", title="Scoglietto Lighthouse", media_url="https://x/i.jpg",
            page_url="https://flickr.com/p/1", creator="Salvatore Gerace", license=classify("CC BY 2.0"))
    t = attribution_text(h)
    assert '"Scoglietto Lighthouse"' in t and "Salvatore Gerace" in t and "CC BY 2.0" in t
    assert "https://flickr.com/p/1" in t and "creativecommons.org/licenses/by/2.0" in t
    pd = Hit(source="met", title="X", media_url="u", license=classify("CC0"))
    assert "public domain" in attribution_text(pd).lower() or "CC0" in attribution_text(pd)
    assert "unknown" in attribution_text(Hit(source="web", title="Y", media_url="u")).lower()
