---
titel: Musik-Inspiration und freie Musik per MCP
format: kompakt
dokument: Marktrecherche
marke: muse-mcp
frage: Lohnt sich ein Musikteil in muse (Referenzen, freie Musik, Soundeffekte, Noten), und welche Quellen tragen ohne offizielle API-Keys?
datum: 04.12.2026
autor: Tom Stieh
methode: Websuche am 04.12.2026, 6 Suchen, 12 Live-Tests der Quellen (eigenes SearXNG, FlareSolverr lokal)
---

# Kurzurteil
## Gleiches Bild wie bei Bildern: viele Einzelteile, kein Ganzes.
> Es gibt Freesound-MCPs, einen IMSLP-MCP und mehrere Analyse-MCPs (BPM, Tonart), aber keinen, der Referenzsuche, lizenzgeprüfte freie Musik, Soundeffekte und Noten verbindet. Die wichtigste Lücke ist das „Hören“: Claude nimmt Audio nicht wahr, eine Analyse mit Spektrogramm-Bild ersetzt das. Fast alle Quellen gehen ohne Key, Cloudflare-Seiten über das lokale FlareSolverr. {mittel}

<div class="kpis">
  <div><b>8</b><span>Quellen live erreichbar ohne eigenen Key (Openverse Audio, Internet Archive, ccMixter, FMA, IMSLP, Mutopia, SearXNG YouTube/SoundCloud, LoC)</span></div>
  <div><b>1925</b><span>US-Aufnahmen bis einschließlich 1925 sind seit 01.01.2026 gemeinfrei (US-Recht)</span></div>
  <div><b>0</b><span>gefundene MCPs, die Referenzen, freie Musik und Noten kombinieren</span></div>
</div>

# Was es schon gibt {weiter}
| Projekt | Kann | Fehlt |
|---|---|---|
| [Freesound-MCPs](https://mcpservers.org/de/servers/johnkimdw/freesound-mcp-server) | Soundsuche mit CC-Filter | Brauchen Key, nur Freesound |
| [Tunetank MCP](https://mcpservers.org/servers/tunetank/tunetank-mcp) | Katalog ohne Key | Nur privat/nicht-kommerziell, nur Vorschau |
| [mcp-imslp](https://socket.dev/npm/package/mcp-imslp) | Werke und Noten von IMSLP | Nur IMSLP, EU-Rechte ungeklärt |
| [audio-analyzer-rs](https://github.com/JuzzyDee/audio-analyzer-rs), [mcp-music-analysis](https://pypi.org/project/mcp-music-analysis) | Tonart, Tempo, Beats, Abschnitte | Keine Suche, keine Lizenzen |

# Quellen und Zugang {weiter}
- **Ohne Key, offiziell:** [Openverse Audio](https://api.openverse.org/v1/audio/) bündelt Freesound, Jamendo und Commons-Audio mit Lizenzfilter. Internet Archive (`advancedsearch` mit `licenseurl`), ccMixter (`/api/query`), IMSLP (MediaWiki-API, Lizenz pro Datei im Wikitext), Mutopia. {sicher}
- **Inoffiziell:** Die [FMA-API ist abgeschaltet](https://freemusicarchive.org/app-developers), die Suchseite liefert aber Track-JSON in `data-track-info`, die Lizenz steht auf der Trackseite. FMA bittet, Suchen nicht ohne Absprache durchzureichen. Wir greifen nur lesend und sparsam zu. {mittel}
- **Gesperrt:** Musopen und Pixabay Music antworten mit 403. Pixabay hat [keine Musik-API](https://pixabay.com/api/docs/) und untersagt Scraping. Mit FlareSolverr technisch erreichbar, aber vorerst nicht eingebaut. {mittel}
- **Referenzen:** Das eigene SearXNG liefert in der Kategorie „music“ YouTube- und SoundCloud-Treffer mit Länge und Kanal. yt-dlp holt Audio für die Analyse. {sicher}

# Recht {weiter}
- Aufnahme und Komposition sind getrennt geschützt. In der EU laufen Tonträgerrechte 70 Jahre ab Veröffentlichung, Kompositionen 70 Jahre nach dem Tod. US-Regeln (Aufnahmen bis 1925 frei, [Mubert](https://mubert.com/blog/?p=6311)) gelten hier nicht automatisch. {mittel}
- „Gemeinfrei“-Marken von Uploadern (Internet Archive, IMSLP „Public Domain“ nach kanadischem Recht) sind Selbstauskünfte. IMSLP kennzeichnet EU-Probleme einzeln, die übernehmen wir als „nicht frei“. {einschätzung}

# Was muse heißt {weiter}
## Hören statt nur Suchen.
- **Bauen:** Referenzsuche, freie Musik und Soundeffekte mit Lizenz-Gate, Noten mit Vorschauseiten auf dem Kontaktbogen, `listen` mit Tempo, Tonart, Lautheit, Helligkeit, Energieverlauf und Spektrogramm-Bild.
- **Das hat noch keiner:** zu einer Referenz (YouTube-Link) freie Stücke mit ähnlichem Tempo, ähnlicher Tonart und Energie finden. Das ist das Gegenstück zu `free_alternatives` bei Bildern.

# Offen {weiter}
Jamendo direkt (eigene API braucht eine kostenlose client_id), Freesound in voller Qualität (Key), Musopen und Pixabay über FlareSolverr, Bandcamp als SearXNG-Engine auf umaroth.
