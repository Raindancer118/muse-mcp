"""Parsers against the response shapes observed live on 04.12.2026."""
from musemcp.sources import free, searx, pinterest


def test_searx_images():
    hits = searx.parse([
        {"img_src": "https://i.pinimg.com/564x/00/be/90/a.jpg", "thumbnail_src": "https://t/a.jpg",
         "url": "https://www.pinterest.com/pin/1/", "title": "Brutalist library", "engine": "pinterest",
         "resolution": "547x911"},
        {"img_src": "https://x/b.jpg", "url": "https://x/b", "title": "B", "engine": "bing images", "resolution": "800×533"},
        {"url": "https://no-image", "title": "skip me", "engine": "brave.images"},
        {"img_src": "https://x/b.jpg", "url": "https://dup", "title": "dup", "engine": "google cse images"},
    ])
    assert [h.title for h in hits] == ["Brutalist library", "B"]
    assert hits[0].kind == "pinterest" and hits[1].kind == "web"
    assert (hits[0].width, hits[0].height) == (547, 911) and (hits[1].width, hits[1].height) == (800, 533)
    assert hits[0].thumb_url == "https://t/a.jpg" and hits[0].license is None


PIN = {
    "id": "e1_AfqP", "type": "pin", "title": "", "grid_title": "", "description": " ",
    "auto_alt_text": "an photo of bookshelves in a library", "link": None, "domain": "Uploaded by user",
    "dominant_color": "#827a6f",
    "images": {"236x": {"width": 236, "height": 291, "url": "https://i.pinimg.com/236x/92/a.jpg"},
               "orig": {"width": 623, "height": 770, "url": "https://i.pinimg.com/originals/92/a.jpg"}},
    "pinner": {"username": "marieltrotta"}, "board": {"url": "/marieltrotta/interiores/", "name": "Interiores"},
}


def test_pinterest_pins():
    hits = pinterest.parse_pins([PIN, {"type": "story", "id": "x"}, {"type": "pin", "id": "noimg"}])
    assert len(hits) == 1
    h = hits[0]
    assert h.kind == "pinterest" and h.title == "an photo of bookshelves in a library"
    assert h.image_url.endswith("originals/92/a.jpg") and h.thumb_url.endswith("236x/92/a.jpg")
    assert (h.width, h.height) == (623, 770)
    # encrypted ids (anonymous sessions) have no working pin page, so link the board instead
    assert h.page_url == "https://www.pinterest.com/marieltrotta/interiores/"
    assert h.creator == "marieltrotta" and h.extra["board"] == "/marieltrotta/interiores/"
    assert h.extra["pin_id"] == "e1_AfqP" and h.extra["dominant_color"] == "#827a6f"


def test_pinterest_page_url_prefers_real_pin_then_source_link():
    numeric = pinterest.parse_pins([{**PIN, "id": "545991223513817513"}])[0]
    assert numeric.page_url == "https://www.pinterest.com/pin/545991223513817513/"
    linked = pinterest.parse_pins([{**PIN, "link": "https://example.com/post"}])[0]
    assert linked.page_url == "https://example.com/post"
    bare = pinterest.parse_pins([{**PIN, "board": None}])[0]
    assert bare.page_url == bare.image_url


def test_pinterest_board_ref():
    assert pinterest.board_ref("https://www.pinterest.de/marieltrotta/interiores/") == ("marieltrotta", "interiores")
    assert pinterest.board_ref("marieltrotta/interiores") == ("marieltrotta", "interiores")
    assert pinterest.board_ref("/marieltrotta/interiores/") == ("marieltrotta", "interiores")


def test_pinterest_cookie_header():
    cookies = [{"name": "_pinterest_sess", "value": "abc", "domain": ".pinterest.com"},
               {"name": "csrftoken", "value": "tok", "domain": ".pinterest.com"},
               {"name": "other", "value": "z", "domain": ".example.com"}]
    header, csrf = pinterest.cookie_header(cookies)
    assert header == "_pinterest_sess=abc; csrftoken=tok" and csrf == "tok"
    assert pinterest.cookie_header("_pinterest_sess=abc; csrftoken=tok") == ("_pinterest_sess=abc; csrftoken=tok", "tok")


def test_openverse():
    hits = free.parse_openverse({"results": [{
        "id": "5d7d", "title": "Scoglietto Lighthouse", "url": "https://live.staticflickr.com/a_b.jpg",
        "thumbnail": "https://api.openverse.org/v1/images/5d7d/thumb/",
        "foreign_landing_url": "https://www.flickr.com/photos/1", "creator": "Salvatore Gerace",
        "license": "pdm", "license_version": "1.0", "license_url": "https://creativecommons.org/publicdomain/mark/1.0/",
        "source": "flickr", "width": 1024, "height": 683}]})
    h = hits[0]
    assert h.license.code == "pdm" and h.source == "openverse/flickr" and h.creator == "Salvatore Gerace"
    assert h.page_url == "https://www.flickr.com/photos/1" and h.kind == "free"


def test_commons_strips_html_and_tracking():
    hits = free.parse_commons({"query": {"pages": {"1": {"title": "File:Leuchtturm.jpg", "imageinfo": [{
        "url": "https://upload.wikimedia.org/a/Leuchtturm.jpg?utm_source=commons.wikimedia.org",
        "thumburl": "https://thumb/a.jpg?utm_source=x", "width": 4000, "height": 3000,
        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Leuchtturm.jpg",
        "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"},
                        "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"},
                        "Artist": {"value": '<a href="//commons.wikimedia.org/wiki/User:G">Gordon</a>'},
                        "ImageDescription": {"value": "<p>Ein <b>Leuchtturm</b></p>"}}}]}}}})
    h = hits[0]
    assert h.title == "Leuchtturm" and h.creator == "Gordon" and h.license.code == "by-sa"
    assert "utm_" not in h.image_url and "utm_" not in h.thumb_url


def test_met_object():
    h = free.parse_met_object({"objectID": 10154, "title": "The Rocky Mountains", "isPublicDomain": True,
                               "primaryImage": "https://images.metmuseum.org/o/DT82.jpg",
                               "primaryImageSmall": "https://images.metmuseum.org/s/DT82.jpg",
                               "artistDisplayName": "Albert Bierstadt", "objectDate": "1863",
                               "objectURL": "https://www.metmuseum.org/art/collection/search/10154"})
    assert h.license.code == "cc0" and h.creator == "Albert Bierstadt" and "1863" in h.title
    assert free.parse_met_object({"objectID": 1, "title": "x", "isPublicDomain": False, "primaryImage": "u"}) is None
    assert free.parse_met_object({"objectID": 1, "title": "x", "isPublicDomain": True, "primaryImage": ""}) is None


def test_aic():
    hits = free.parse_aic({"config": {"iiif_url": "https://www.artic.edu/iiif/2"}, "data": [
        {"id": 66144, "title": "Rocks at the Lighthouse", "image_id": "0558", "artist_display": "Sorolla\nSpanish",
         "date_display": "1906", "is_public_domain": True, "thumbnail": {"width": 3000, "height": 1781}},
        {"id": 2, "title": "no image", "image_id": None, "is_public_domain": True}]})
    assert len(hits) == 1
    h = hits[0]
    assert h.image_url == "https://www.artic.edu/iiif/2/0558/full/1686,/0/default.jpg"
    assert h.thumb_url == "https://www.artic.edu/iiif/2/0558/full/400,/0/default.jpg"
    assert h.page_url == "https://www.artic.edu/artworks/66144" and h.creator == "Sorolla"


def test_cleveland():
    hits = free.parse_cleveland({"data": [{"id": 173965, "title": "Lighthouse Village", "share_license_status": "CC0",
                                           "images": {"web": {"url": "https://cdn/1930.851_web.jpg", "width": "893", "height": "640"}},
                                           "url": "https://clevelandart.org/art/1930.851",
                                           "creators": [{"description": "Edward Hopper (American, 1882–1967)"}],
                                           "creation_date": "1927"}]})
    h = hits[0]
    assert h.license.code == "cc0" and h.creator == "Edward Hopper" and h.width == 893


def test_nasa():
    hits = free.parse_nasa({"collection": {"items": [{
        "data": [{"title": "Saturn A-Ring", "nasa_id": "PIA01988", "center": "JPL", "secondary_creator": "NASA/JPL"}],
        "links": [{"href": "https://images-assets.nasa.gov/image/PIA01988/PIA01988~small.jpg", "rel": "preview"}]}]}})
    h = hits[0]
    assert h.image_url == "https://images-assets.nasa.gov/image/PIA01988/PIA01988~large.jpg"
    assert h.extra["original"].endswith("~orig.jpg")
    assert h.thumb_url.endswith("~small.jpg") and h.license.public_domain
    assert h.page_url == "https://images.nasa.gov/details/PIA01988" and h.creator == "NASA/JPL"
    assert "NASA" in h.license.label


def test_europeana():
    hits = free.parse_europeana({"items": [
        {"title": ["Flottsund lighthouse"], "edmIsShownBy": ["https://upload.wikimedia.org/b5/F.jpg"],
         "edmPreview": ["https://api.europeana.eu/thumbnail/v2/url.json?uri=x"],
         "rights": ["http://creativecommons.org/licenses/by-sa/3.0/"], "dataProvider": ["Wikimedia Commons Community"],
         "guid": "https://www.europeana.eu/item/2058701/F?utm_source=api&utm_campaign=api2demo", "dcCreator": ["Irishjames"]},
        {"title": ["no image"], "rights": ["http://creativecommons.org/publicdomain/mark/1.0/"]}]})
    assert len(hits) == 1
    h = hits[0]
    assert h.license.code == "by-sa" and h.source == "europeana/Wikimedia Commons Community"
    assert h.page_url == "https://www.europeana.eu/item/2058701/F"


def test_smithsonian():
    hits = free.parse_smithsonian({"response": {"rows": [{"title": "Sankaty Light", "content": {
        "descriptiveNonRepeating": {"record_link": "https://americanart.si.edu/x", "online_media": {"media": [
            {"type": "Images", "usage": {"access": "CC0"}, "content": "https://ids.si.edu/ids/deliveryService?id=S1",
             "thumbnail": "https://ids.si.edu/ids/deliveryService?id=S1", "width": 6400, "height": 4459}]}},
        "freetext": {"name": [{"label": "Artist", "content": "Winslow Homer"}]}}},
        {"title": "no media", "content": {"descriptiveNonRepeating": {}}}]}})
    assert len(hits) == 1
    h = hits[0]
    assert h.license.code == "cc0" and h.creator == "Winslow Homer"
    assert h.image_url.endswith("id=S1&max=1600") and h.thumb_url.endswith("id=S1&max=400")


def test_aic_gets_identifying_header():
    from musemcp.net import _host_headers
    assert "AIC-User-Agent" in _host_headers("https://www.artic.edu/iiif/2/x/full/843,/0/default.jpg")
    assert "AIC-User-Agent" in _host_headers("https://api.artic.edu/api/v1/artworks/search")
    assert _host_headers("https://notartic.edu/x") == {}
    assert _host_headers("https://upload.wikimedia.org/a.jpg")["User-Agent"].startswith("muse-mcp")


def test_smithsonian_only_default_with_own_key(monkeypatch):
    monkeypatch.delenv("SMITHSONIAN_API_KEY", raising=False)
    assert "smithsonian" not in free.default_sources() and "openverse" in free.default_sources()
    monkeypatch.setenv("SMITHSONIAN_API_KEY", "k")
    assert "smithsonian" in free.default_sources()


def test_wellcome():
    hits = free.parse_wellcome({"results": [
        {"id": "etsgswkc", "title": "Lighthouses, docks, diving apparatus.", "contributors": [{"agent": {"label": "Waugh, George"}}],
         "items": [{"locations": [{"locationType": {"id": "closed-stores"}}]},
                   {"locations": [{"locationType": {"id": "iiif-image"},
                                   "url": "https://iiif.wellcomecollection.org/image/V0039820/info.json",
                                   "license": {"id": "pdm"}}]}]},
        {"id": "x", "title": "in copyright", "items": [{"locations": [{"locationType": {"id": "iiif-image"},
                    "url": "https://iiif.wellcomecollection.org/image/V1/info.json", "license": {"id": "inc"}}]}]}]})
    assert len(hits) == 2
    h = hits[0]
    assert h.image_url == "https://iiif.wellcomecollection.org/image/V0039820/full/1600,/0/default.jpg"
    assert h.thumb_url.endswith("/full/400,/0/default.jpg") and h.license.code == "pdm"
    assert h.page_url == "https://wellcomecollection.org/works/etsgswkc" and h.creator == "Waugh, George"
    assert not hits[1].license.free  # the gate drops it later


RIJKS_OBJ = {"id": "https://id.rijksmuseum.nl/200108369", "identified_by": [
    {"type": "Name", "content": "Het melkmeisje", "language": [{"id": "http://vocab.getty.edu/aat/300388256"}]},
    {"type": "Name", "content": "The Milkmaid", "language": [{"id": "http://vocab.getty.edu/aat/300388277"}]},
    {"type": "Identifier", "content": "SK-A-2344"}]}
RIJKS_VI = {"subject_to": [{"classified_as": [{"id": "https://creativecommons.org/publicdomain/mark/1.0/"}]}]}
RIJKS_DIG = {"access_point": [{"id": "https://iiif.micr.io/QkOGy/full/max/0/default.jpg"}]}


def test_rijksmuseum():
    h = free.parse_rijks(RIJKS_OBJ, RIJKS_VI, RIJKS_DIG)
    assert h.title == "The Milkmaid" and h.license.code == "pdm"
    assert h.image_url == "https://iiif.micr.io/QkOGy/full/1600,/0/default.jpg"
    assert h.thumb_url == "https://iiif.micr.io/QkOGy/full/400,/0/default.jpg"
    assert h.page_url == "https://id.rijksmuseum.nl/200108369" and h.source == "rijksmuseum"
    assert free.parse_rijks(RIJKS_OBJ, {"subject_to": []}, RIJKS_DIG).license.code == "unknown"
    assert free.parse_rijks(RIJKS_OBJ, RIJKS_VI, {"access_point": []}) is None
