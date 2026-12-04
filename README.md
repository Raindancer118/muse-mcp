# muse-mcp

Image inspiration and license-checked free images for Claude.

- **Inspiration:** web image search (Google, Bing, Brave via own SearXNG) and Pinterest (internal web API,
  anonymous; with login also secret boards and related pins). Licenses unknown: references only.
- **Free images:** Openverse, Wikimedia Commons, NASA, Europeana, Wellcome Collection, The Met, Rijksmuseum,
  Art Institute of Chicago, Cleveland Museum of Art, Smithsonian. Every hit gets a normalised license; unclear
  rights are dropped, US-only public domain counts as not free.
- **Seeing:** results come as one numbered contact sheet (near-duplicates removed), `view` for details,
  `palette` for colours, `free_alternatives` ranks free images by colour closeness to an inspiration hit,
  `save` downloads with `ATTRIBUTION.md` and `muse.json`.

Tools: `inspire`, `free_images`, `pinterest_boards`, `pinterest_board`, `pinterest_related`, `view`, `palette`,
`free_alternatives`, `save`.

```sh
# shared HTTP server for all sessions (systemd user unit mcp-muse, port 8777)
claude mcp add -s user --transport http muse http://127.0.0.1:8777/mcp

# optional Pinterest login (opens Chrome, you log in by hand, cookies -> ~/.config/muse-mcp, mode 600)
uv run --extra login muse-mcp-login

uv run pytest                 # incl. live tests against the real APIs
uv run pytest -m "not live"   # offline
```

Env: `SEARXNG_API_KEY` (required for `inspire`), `PINTEREST_USERNAME`, `PINTEREST_COOKIE_FILE`,
`SMITHSONIAN_API_KEY` (free at api.data.gov; without it Smithsonian is off by default), `EUROPEANA_API_KEY`
(default: public demo key), `MUSE_SAVE_DIR` (default `~/Bilder/muse`).

Pinterest access is unofficial and against Pinterest's terms for automation: read-only, throttled to one
request per 1.5 s. Use a secondary account for the login if losing the account would hurt.

The Wellcome and Rijksmuseum adapters follow the API research in
[open-museum-mcp](https://github.com/cfpramod/open-museum-mcp) (MIT), which also inspired the strict rights gate.
