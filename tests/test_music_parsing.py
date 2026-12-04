"""Music/score parsers against response shapes observed live on 04.12.2026."""
from musemcp.sources import music, scores


def test_music_refs_from_searx():
    hits = music.parse_refs([
        {"title": "Dark Synthwave Music - Devour", "url": "https://www.youtube.com/watch?v=nUtAWeSK28g",
         "author": "Secession Studios", "length": "4:46", "engine": "youtube", "thumbnail": "https://i.ytimg.com/a.jpg"},
        {"title": "Night drive", "url": "https://soundcloud.com/x/night", "author": "X", "length": "1:02:03",
         "engine": "soundcloud"},
        {"title": "no url", "engine": "youtube"},
    ])
    assert len(hits) == 2
    assert hits[0].kind == "music-ref" and hits[0].duration == 286 and hits[0].creator == "Secession Studios"
    assert hits[0].media_url == hits[0].page_url == "https://www.youtube.com/watch?v=nUtAWeSK28g"
    assert hits[1].duration == 3723 and hits[0].license is None


def test_openverse_audio():
    hits = music.parse_openverse({"results": [{
        "id": "1", "title": "Emotional Piano Riff", "url": "https://cdn.freesound.org/previews/235/a-hq.mp3",
        "foreign_landing_url": "https://freesound.org/s/235972", "creator": "someone", "license": "cc0",
        "license_version": "1.0", "license_url": None, "source": "freesound", "duration": 24000,
        "thumbnail": None}]})
    h = hits[0]
    assert h.kind == "audio" and h.duration == 24 and h.license.code == "cc0" and h.source == "openverse/freesound"


def test_archive_item_prefers_mp3_and_reads_license():
    h = music.parse_archive_item({
        "metadata": {"identifier": "thesturmclown", "title": "The Sturm Clown", "creator": "Dupodcast",
                     "licenseurl": "http://creativecommons.org/publicdomain/zero/1.0/"},
        "files": [{"name": "The Sturm Clown.flac", "format": "Flac", "length": "158.11"},
                  {"name": "The Sturm Clown.mp3", "format": "VBR MP3", "length": "158.17"},
                  {"name": "cover.jpg", "format": "JPEG"}]})
    assert h.media_url == "https://archive.org/download/thesturmclown/The%20Sturm%20Clown.mp3"
    assert h.license.code == "cc0" and h.duration == 158.17 and h.creator == "Dupodcast"
    assert h.page_url == "https://archive.org/details/thesturmclown" and h.thumb_url.endswith("cover.jpg")
    assert music.parse_archive_item({"metadata": {"identifier": "x", "licenseurl": "cc0"}, "files": []}) is None


def test_archive_length_formats():
    assert music.parse_archive_item({"metadata": {"identifier": "y", "title": "t"},
                                     "files": [{"name": "a.mp3", "format": "VBR MP3", "length": "03:05"}]}).duration == 185


def test_ccmixter():
    hits = music.parse_ccmixter([{"upload_name": 'Calming Piano - "October Sky"', "user_name": "matthew_c_wright",
                                  "license_url": "https://creativecommons.org/licenses/by/4.0/",
                                  "file_page_url": "https://ccmixter.org/files/matthew_c_wright/71539",
                                  "files": [{"download_url": "https://ccmixter.org/content/m/a.mp3",
                                             "file_format_info": {"ps": "3:03"}}]}])
    h = hits[0]
    assert h.license.code == "by" and h.duration == 183 and h.media_url.endswith("a.mp3")


FMA_SEARCH = """<div class="play-item" data-track-info='{"id":"114849","handle":"Auto_Ran_Star_Tropic",
"url":"https:\\/\\/freemusicarchive.org\\/music\\/Piano__Elektron\\/2015\\/Auto_Ran_Star_Tropic\\/","title":"Auto Ran Star Tropic",
"artistName":"Piano \\u0026 Elektron","playbackUrl":"https:\\/\\/freemusicarchive.org\\/track\\/Auto_Ran_Star_Tropic\\/stream\\/",
"downloadUrl":"https:\\/\\/freemusicarchive.org\\/track\\/Auto_Ran_Star_Tropic\\/download\\/"}'></div>"""


def test_fma_search_and_license():
    tracks = music.parse_fma_search(FMA_SEARCH)
    assert tracks[0]["title"] == "Auto Ran Star Tropic" and tracks[0]["artistName"] == "Piano & Elektron"
    page = '<a rel="license" class="mb-2" href="https://creativecommons.org/publicdomain/zero/1.0/"><img></a>'
    assert music.parse_fma_license(page) == "https://creativecommons.org/publicdomain/zero/1.0/"
    assert music.parse_fma_license("<html>no license</html>") is None
    h = music.fma_hit(tracks[0], music.parse_fma_license(page))
    assert h.license.code == "cc0" and h.media_url.endswith("/stream/") and h.creator == "Piano & Elektron"


WIKITEXT = """==Sheet Music==
{{#fte:imslpfile
|File Name 1=PMLP02312-Chopin_Nocturnes_Op_9_Kistner.pdf
|File Description 1=Complete Score
|Copyright=Public Domain
|Thumb Filename=TN-Chopin_Nocturnes_Op_9_Kistner.jpg
}}
{{#fte:imslpfile
|File Name 1=PMLP02312-Chopin_Op9_typeset.pdf
|File Description 1=Complete Score (typeset)
|Copyright=Creative Commons Attribution-NonCommercial 4.0
|Thumb Filename=TN-Chopin_Op9_typeset.jpg
}}"""


def test_imslp_files_and_composer():
    files = scores.parse_imslp_files(WIKITEXT)
    assert [f["copyright"] for f in files] == ["Public Domain", "Creative Commons Attribution-NonCommercial 4.0"]
    assert files[0]["file"] == "PMLP02312-Chopin_Nocturnes_Op_9_Kistner.pdf" and files[0]["thumb"].startswith("TN-")
    assert scores.composer_of("Nocturnes, Op.9 (Chopin, Frédéric)") == "Chopin, Frédéric"
    assert scores.died_year("{{#imslpcomposer:\n|Born Year=1810\n|Died Year=1849|Died Month=10") == 1849
    assert scores.died_year("{{#fte:person\n|Born Year=1950") is None


def test_imslp_license_respects_eu_term():
    pd = scores.imslp_license("Public Domain", died=1849, year=2026)
    assert pd.public_domain
    assert not scores.imslp_license("Public Domain", died=1957, year=2026).free  # Sibelius: EU 2028
    assert scores.imslp_license("Public Domain", died=1955, year=2026).public_domain  # free since 01.01.2026
    assert not scores.imslp_license("Public Domain", died=None, year=2026).free
    assert scores.imslp_license("Creative Commons Attribution 4.0", died=1849, year=2026).code == "by"
    assert scores.imslp_license("Creative Commons Zero 1.0", died=1849, year=2026).code == "cc0"


MUTOPIA = """<table class="table-bordered result-table"> <tr><td>Nocturne</td> <td>by F. F. Chopin (1810–1849)</td>
<td>Op. 9, No. 2</td> <td>&nbsp;</td> </tr><tr> <td>for Piano</td> <td>1833</td> <td>Romantic</td> <td></td> </tr><tr>
<td>G. Schirmer, New York, 1881</td> <td><a href="../legal.html#ccasa">Creative Commons Attribution-ShareAlike 3.0</a></td>
<td><a href="piece-info.cgi?id=1590">More Information</a></td> <td>2014/12/18</td> </tr><tr>
<td>Download: <a href="https://www.mutopiaproject.org/ftp/ChopinFF/O9/n2/n2.ly">.ly file</a></td>
<td><a href="https://www.mutopiaproject.org/ftp/ChopinFF/O9/n2/n2.mid">.mid file</a></td>
<td><a href="https://www.mutopiaproject.org/ftp/ChopinFF/O9/n2/n2-preview.png">Preview image</a></td></tr><tr>
<td><a href="https://www.mutopiaproject.org/ftp/ChopinFF/O9/n2/n2-a4.pdf">A4 .pdf file</a></td></tr></table>
<table class="table-bordered result-table"> <tr><td>Etude</td> <td>by X (1900–1990)</td></tr><tr><td></td></tr><tr>
<td>Ed</td><td><a href="../legal.html#pd">Public Domain</a></td></tr></table>"""


def test_mutopia():
    hits = scores.parse_mutopia(MUTOPIA)
    assert len(hits) == 1  # second has no PDF
    h = hits[0]
    assert h.kind == "score" and h.title == "Nocturne Op. 9, No. 2 (for Piano)" and h.creator == "F. F. Chopin"
    assert h.media_url.endswith("n2-a4.pdf") and h.thumb_url.endswith("n2-preview.png")
    assert h.license.code == "by-sa" and h.extra["midi"].endswith(".mid") and h.extra["lilypond"].endswith(".ly")
    assert h.page_url == "https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=1590"


def test_openverse_kind_filter():
    def h(cat, dur, src="openverse/jamendo"):
        return music.Hit(source=src, title="t", media_url=f"u{cat}{dur}", kind="audio", duration=dur, extra={"category": cat})
    assert music._openverse_kind_ok(h("music", 10), "music")
    assert music._openverse_kind_ok(h(None, 120), "music") and not music._openverse_kind_ok(h(None, 5), "music")
    assert not music._openverse_kind_ok(h("podcast", 600), "music")
    assert music._openverse_kind_ok(h(None, 4, "openverse/freesound"), "sfx")
    assert not music._openverse_kind_ok(h("music", 200), "sfx")


def test_freesound_analysis_uses_small_preview():
    from musemcp.music_tools import _analysis_url
    assert _analysis_url("https://cdn.freesound.org/previews/213/213242_1038806-hq.mp3").endswith("-lq.mp3")
    assert _analysis_url("https://archive.org/download/x/a-hq.mp3").endswith("-hq.mp3")
