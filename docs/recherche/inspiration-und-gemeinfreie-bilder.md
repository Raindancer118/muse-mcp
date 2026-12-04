---
titel: Inspiration und gemeinfreie Bilder per MCP
format: kompakt
dokument: Marktrecherche
marke: muse-mcp
frage: Lohnt sich ein eigener MCP für Pinterest-/Web-Inspiration plus gemeinfreie Bilder, oder gibt es das schon?
datum: 04.12.2026
autor: Tom Stieh
methode: Websuche am 04.12.2026, 11 Suchen, 4 Seitenabrufe, 2 Live-Tests (eigenes SearXNG, Openverse-API)
---

# Kurzurteil
## Teile gibt es zuhauf, das Ganze noch nicht.
> Für jede Einzelquelle gibt es schon einen Open-Source-MCP: Pinterest-Suche, Openverse, Wikimedia, Museen, Stockfotos. Keiner verbindet Inspiration (Pinterest/Web) mit lizenzgeprüften freien Bildern, und keiner zeigt Claude die Bilder token-sparsam als Kontaktbogen. Bauen lohnt sich, Lizenz-Gates und Quellenadapter schauen wir uns von bestehenden Projekten ab. {mittel}

<div class="kpis">
  <div><b>273</b><span>Bildtreffer pro Suche aus dem eigenen SearXNG, davon 18 direkt von der Pinterest-Engine</span></div>
  <div><b>0</b><span>gefundene MCPs, die Inspiration und lizenzgeprüfte freie Bilder kombinieren</span></div>
  <div><b>15+</b><span>Museen und Archive mit offener API, die open-museum-mcp schon abdeckt</span></div>
</div>

# Was es schon gibt (Open Source) {weiter}
| Projekt | Kann | Fehlt |
|---|---|---|
| [terryso/mcp-pinterest](https://glama.ai/mcp/servers/9czyga0hyf) | Pinterest-Suche und Download, MIT, 16 Sterne | Keine Boards, keine Lizenzen, kein Sehen |
| [pinterest-vision-mcp](https://glama.ai/mcp/servers/Kreminskaya/pinterest-vision-mcp) | Pinterest-Suche, Vision-LLM taggt Stil, ChromaDB-Retrieval | Braucht externes Vision-API, nur Pinterest |
| [open-museum-mcp](https://raw.githubusercontent.com/cfpramod/open-museum-mcp/main/README.md) | 15+ Museen, Lizenz-Gate „deny on ambiguity“, Zitate | Nur Kunst und Museen |
| [mcp-openverse](https://www.npmjs.com/package/mcp-openverse), [wikimedia-image-search](https://mcpservers.org/servers/yanexr/wikimedia-image-search-mcp) | Je eine freie Quelle mit Lizenzfilter | Je eine Quelle |
| [Image Search MCP](https://glama.ai/mcp/servers/g4cyyn9j44), [stock-images-mcp](https://lobehub.com/mcp/jeanpfs-stock-images-mcp) | Unsplash, Pexels, Pixabay parallel | Kein PD, kein Openverse |
| [design-inspiration-mcp](https://glama.ai/mcp/servers/YonasValentin/design-inspiration-mcp-server) | Dribbble, Behance, Mobbin, Pinterest über Serper | Kostenpflichtiger Key, nur UI |
| [Lightdrift](https://mcpmarket.com/server/lightdrift-image-search), [Made Good Designs](https://madegooddesigns.com/?p=107901) | Gehostete Indizes (1,85 Mio. freie Bilder bzw. kuratierte Galerie) | Nicht selbst hostbar, fremder Index |

Selbstgehostete Pinterest-Alternativen wie [Pinry oder Bowrd](https://alternativeto.net/software/pinterest/?platform=self-hosted) sind eingeschlafen und haben keine Suche im Web. {mittel}

# Pinterest inoffiziell {weiter}
- **Suche ohne Login geht schon:** Dein SearXNG hat eine eingebaute Pinterest-Engine. Im Live-Test lieferte sie 18 Pins pro Suche, mit `site:pinterest.com` über Brave/Google kamen 238 `pinimg`-Bilder. Der Cookie ist damit nur für eigene Boards, den Home-Feed und „ähnliche Pins“ nötig. {sicher}
- **Interne API:** `/resource/BaseSearchResource/get/` und verwandte Endpunkte brauchen `_pinterest_sess`, `csrftoken` und `x-app-version`. Pinterest erkennt Python-`requests` am TLS-Fingerprint ([Scrapfly 2026](https://scrapfly.io/blog/posts/how-to-scrape-pinterest)). Lösungen gibt es in [pinterest-dl](https://github.com/sean1832/pinterest-dl/blob/main/doc/API.md) (Cookies per Playwright-Login, aktiv gepflegt) und [py3-pinterest](https://github.com/bstoilov/py3-pinterest). {mittel}
- **Risiko:** Laut den ToS ist automatisierter Zugriff ohne Erlaubnis verboten ([Bright Data](https://brightdata.com/blog/web-data/how-to-scrape-pinterest)). Pinterest unterscheidet temporäre [Rate-Limit-Sperren](https://help.pinterest.com/en-gb/article/rate-limit-blocks) von [Bot-Sperren](https://help.pinterest.com/en/article/bot-on-your-network), die bleiben, „bis das Problem gelöst ist“. Massensperren gab es 2025 auch für legitime Konten. Rein lesender Zugriff mit wenigen Anfragen ist weit weniger auffällig als Auto-Pinning, belastbare Zahlen dazu fehlen aber. {unsicher}

# Was die Community will {weiter}
- **Lizenz pro Bild statt Pauschalversprechen:** „Ein Bild im Internet ist nicht gemeinfrei“ ([muddycolors](https://www.muddycolors.com/?p=80946)). Gefragt sind Quelle, Lizenz und Attribution in jedem Treffer ([Agent-Workflow für Illustratoren](https://completeaitraining.com/ai-agents/agent/reference-board-gathering/)). {mittel}
- **Taste für Agenten:** pinterest-vision-mcp ist genau aus dem Frust entstanden, dass Agenten „quiet luxury editorial“ nicht von einem Produktfoto unterscheiden können. Gesucht wird nach Vibe statt nach Keyword. {einschätzung}
- **Eine Schnittstelle statt einem MCP pro Museum:** Das ist das Hauptargument von open-museum-mcp. {mittel}

# Was muse-mcp heißt {weiter}
## Ein Server, eigene Lücke: sehen, prüfen, umschlüsseln.
- **Bauen:** SearXNG-Bildersuche, Pinterest über SearXNG plus Cookie-Client für Boards, freie Quellen (Openverse, Commons, Museen, NASA, Europeana, LoC) mit striktem Lizenz-Gate.
- **Das hat noch keiner:** Kontaktbogen (ein Bild mit nummerierten Kacheln statt 20 Einzelbildern), Farbpaletten aus den Pixeln, Perceptual-Hash gegen Dubletten über Quellen hinweg und „Inspiration → frei“: zu einem Pinterest-Fund das Original oder eine gemeinfreie Alternative suchen.
- **Pinterest-Cookie defensiv:** nur lesen, Drosselung, kein Parallelzugriff, Cookie im Vault. Ein Zweitkonto statt des Hauptkontos ist die sicherere Wahl. {einschätzung}

# Offen {weiter}
Wie lange der Cookie hält und wann Pinterest die Endpunkte ändert, ist nur im Betrieb herauszufinden. Lightdrift und Made Good Designs könnten als zusätzliche Quellen dienen, Nutzungsbedingungen ungeprüft. Reddit-Stimmen zu Bild-MCPs habe ich kaum gefunden.
