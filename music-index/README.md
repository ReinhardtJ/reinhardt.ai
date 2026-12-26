# Music Index

A catalog of a personal music collection. It brings local audio files and playlists from
YouTube Music, SoundCloud and Spotify together in one SQLite database, identifies the recordings
(MusicBrainz, Deezer), groups them into albums and editions, and records where an original can be
streamed or bought. The long-term goal is to replace rips with purchased originals, one album at a time;
a prioritized shopping list in the web UI decides what comes next.

## Principles

- **Audio files are never modified.** The scanner reads tags and audio properties only and does not follow symlinks.
- **The web UI edits the shopping list and the original status of local files.**
  It serves the catalog, thumbnails and indexed media for playback. Scans, imports, research and
  merges go through the CLI.
- **Manual decisions are final.** Reviewed research is stored with `manual=1`; later imports refuse to
  overwrite it instead of silently replacing it.
- **No automatic merges.** Tracks are merged only on explicit request (`music merge`).
  Remixes, edits, live recordings and extended mixes stay separate, and `music separate` marks pairs
  that only look alike.
- **Provenance is never guessed.** Codec, bitrate or tags alone never mark a file as a purchased original.
  It follows the encoded audio: tag edits and renames keep the track, original status, source and
  purchase date, while other audio at the same path keeps only the track.

## Layout

```
src/music_index/      Python package
  cli.py              Typer CLI (`music …`)
  scanner.py          inventory of one directory tree
  metadata.py         embedded tags and covers via mutagen
  audio_hash.py       hash of the encoded audio, independent of tags
  playlists.py        import of ordered playlist snapshots
  catalog.py          queries, merge/separate, provenance
  enrichment.py       classification, identifiers, reviewed research imports
  offers.py           reviewed purchase and download snapshots
  sync/               follows the music folder and Navidrome playlists
    rules.py          decisions, pure functions without database access
    navidrome.py      reads Navidrome's database
    index.py          loads and saves playlists in the catalog
    listening.py      loads and saves plays, favorites and ratings in the catalog
    state.py          keeps the last outcome and open issues in the catalog
    service.py        runs one sync
  exchange.py         public ECB exchange rates for price display
  procurement.py      prioritized shopping list of tracks and albums
  web.py              Starlette app: JSON API, media playback, thumbnails, built UI
  models.py           SQLAlchemy models of all tables and views
  database.py         engine, transactions and schema upgrades
  migrations/         Alembic revisions
frontend/             Svelte UI, built into src/music_index/ui
tests/                pytest suite
```

### Data model

| Table | Content |
|---|---|
| `tracks` | one entry per recording, with title, artist, album and free-form `notes` |
| `files`, `paths`, `tags` | local files (by SHA-256, with an `audio_hash` that ignores tags and covers), their paths and raw tags |
| `playlists`, `playlist_entries`, `external_tracks` | imported playlists in order with the date each track was added (`added_at`, if known), and the platform entries behind them |
| `separate_tracks` | pairs confirmed as different recordings |
| `track_metadata` | content kind (song, DJ mix, radio show, …), canonical title, version, genre |
| `track_identifiers` | MusicBrainz recording, ISRC, Deezer ID and `based_on` (the original behind a cover, remix or Nightcore upload) |
| `research` | identification history per track: source, outcome, candidates, reason, manual flag |
| `albums`, `releases`, `release_tracks` | album groups, their editions and the tracks on them |
| `resource_links` | streaming, purchase and free-download links per track or edition, with status, country and check date |
| `offer_*` | details of reviewed purchase offers (formats, prices, covered tracks) |
| `plays` | every single play with its time |
| `track_feedback` | favorites and ratings |
| `sync_state`, `sync_issues` | outcome of the last sync, and what it left for a person to decide |
| `procurement` | shopping list: one track or album per entry, in priority order; follows track merges |

### Database access

Queries use SQLAlchemy Core with the declarative models, without a session. Functions that take a
connection never commit. The CLI and the web app open one transaction per command or request, and
writers take SQLite's write lock at the start.

CLI commands that open the catalog upgrade it to the latest Alembic revision first, in one
transaction. `music import` and the web app never upgrade: the import asks for a `music scan`, and
the web app answers edits with HTTP 503 until the catalog is current. Databases from before Alembic
(`PRAGMA user_version` 1 to 6) are upgraded the same way.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_PATH` | `~/Navidrome/index/music.db` | SQLite database. Album covers are read from `covers/` next to it. |
| `MUSIC_PATH` | `~/Navidrome/music` | music directory, mounted read-only |
| `NAVIDROME_DATABASE` | – | Navidrome's `navidrome.db`, only read. Its directory must hold the `-wal` and `-shm` files as well. |
| `NAVIDROME_URL` | – | web address of Navidrome for links |
| `NAVIDROME_USER` | `admin` | owner of the playlists to follow |
| `MUSIC_UI_BIND` | `127.0.0.1` | bind address of `music ui` |
| `MUSIC_UI_HOST` | – | exact tailnet DNS name (`*.ts.net`); required when binding to anything but localhost |

The defaults point at a local development setup. Always set `DATABASE_PATH` explicitly when working
on a server database.

## CLI

```sh
uv sync
export DATABASE_PATH=/path/to/music.db MUSIC_PATH=/path/to/music

uv run music scan                          # inventory MUSIC_PATH, commits only a complete scan
uv run music sync                          # follow MUSIC_PATH and Navidrome playlists, preview by default
uv run music stats                         # availability, quality and missing tags as JSON
uv run music search "artist or title"
uv run music show 42                       # one track with tags and paths
uv run music duplicates                    # exact copies and possible matches, never merged automatically
uv run music import-playlist snapshot.json # one complete playlist, replaces its previous order
uv run music merge 42 43                   # move files, platform entries and notes from 43 into 42
uv run music separate 42 43                # mark as different recordings
uv run music mark-original 42 --status yes --purchased-on 2026-01-31
uv run music enrich                        # classify and collect identifiers, preview by default
uv run music ui                            # dashboard on http://127.0.0.1:8765
```

Commands that change data preview first where possible; see `music <command> --help`.

Playlist snapshot entries may carry `added_at`, the ISO 8601 time with time zone at which the platform
says the track was added to the playlist. It is stored in UTC. Importing a snapshot without it keeps
known dates, except for tracks that appear more than once in the playlist.

### Sync

`music sync --apply` scans the music folder and mirrors the user's Navidrome playlists, all in one
transaction. It also adds the user's plays, favorites and ratings. All of this is a read-only copy:
changes go from Navidrome to the index, never back. Smart playlists and generated NaviBeat mixes are
left out.

- Songs are matched by file path. A playlist with a file the index does not know stays as it is and is
  reported as `unknown_file`.
- Songs keep their `added_at` when they are moved. New ones get the time of the sync, and songs of a
  playlist first seen more than a day after its creation get none.
- Songs that disappeared because Navidrome lost the file are reported as `lost_on_server`.
- Plays accumulate, one row per track and time, and stay when Navidrome forgets them. Favorites and
  ratings follow Navidrome, but stay when it loses the song itself.
- Playlists deleted in Navidrome are removed. Imported playlists of other platforms are never touched.
- If more than 10 % of the files (and over 20) or 25 % of the playlists (and over 3) are gone, nothing
  is written until `--accept-removals` confirms it.
- Files changed within the last minute postpone the sync. If Navidrome cannot be read, only the
  playlists are skipped.

`music sync --every 15` keeps running and syncs every 15 minutes. After a failure it tries again next
time. `music sync-health` fails if the last complete sync is more than an hour old. The overview
shows failures and open issues. Losses stay open until the track is back in its playlist or
the issue is dismissed.

## Web UI and API

The UI is a Svelte 5 app with TypeScript, Tailwind CSS, axios and Lucide icons. It is organized in layers:

- `lib/api` – typed axios client and the API response types
- `lib/domain` – pure functions: filters, sorting, formatting, vocabulary
- `lib/state` – rune-based state classes (app and routing, library, drawer)
- `lib/components` – small components per page (overview, library, albums, drawer)

Pages: overview, library with filters (research status, identifiers such as TIDAL/MusicBrainz/ISRC,
content kind, playlist, tags, provenance, files, audio quality), albums, and a detail drawer
per track and album, plus the shopping list (*Beschaffung*): tracks and albums are added from their
details and reordered by drag and drop or the arrow buttons. Routing uses the URL hash, so filtered
views can be bookmarked.

Use *Original* in the library or track drawer to mark a file as an original, a non-original or
unknown. Changes save immediately and preserve the source and purchase date. As in the CLI,
editing requires exactly one local file version. Identical copies count as one version.

Click the cover or note icon to play or pause a local track. Click the title to open its details.
The bottom bar keeps playback and volume controls available across pages.
Playback uses the original file and depends on the browser's codec support. Anyone with access to
the app can retrieve these files, including their embedded tags. Keep access private.

| Endpoint | Content |
|---|---|
| `GET /health` | health check used by the container |
| `GET /api/library` | all tracks with research, albums, editions, links, content kinds, ISRCs and the shopping list |
| `GET /api/tracks/{id}` | one track with all paths and raw tags |
| `PUT /api/tracks/{id}/original` | set `original` to `yes`, `no` or `unknown` with the displayed `sha256` and `previous` status |
| `GET /api/audio/{digest}` | indexed local media by SHA-256, with byte-range support |
| `GET /api/covers/{digest}` | embedded cover thumbnail of a file |
| `GET /api/album-covers/{group}` | cached album cover by MusicBrainz release group |
| `GET /api/exchange-rates` | ECB reference rates for price display |
| `GET /api/sync` | last sync, its error and open issues |
| `DELETE /api/sync/issues/{id}` | dismiss a `lost_on_server` issue |
| `POST /api/procurement` | add `{"track_id": n}` or `{"album_id": n}` to the end of the shopping list |
| `PUT /api/procurement` | set the complete order: `{"ids": [...]}` with every entry exactly once |
| `DELETE /api/procurement/{id}` | remove an entry |

Writes require an `Origin` header matching the host and use JSON for request bodies.
Shopping-list edits return the complete list as `{"items": [...]}`. Original status edits return
`original` and `modified`. A stale status, changed file or ambiguous version returns HTTP 409.

## Development

```sh
uv sync                                  # Python environment with dev tools
uv run pytest                            # backend tests
uv run ruff check src tests
uv run alembic revision -m "add a column" # new schema revision, needs no database

cd frontend
npm ci
npm run dev                              # Vite dev server, proxies /api to 127.0.0.1:8765
npm run check                            # svelte-check and TypeScript
npm test                                 # Vitest
npm run build                            # writes the bundle to ../src/music_index/ui
```

Write the revision by hand and change `models.py` to match. `alembic --autogenerate` is not supported,
because SQLite reflection misses expression indexes and foreign key actions. A test compares the
migrated schema with the models instead.

Run `music ui` with a copy of a database next to `npm run dev` to work on the UI.
Frontend tests are added as regression tests for bugs that were found.

## Deployment

The `Dockerfile` builds the frontend in a Node stage and the Python package with uv, then runs
`music ui` as an unprivileged user. `docker-compose.yaml` is deployed as a Coolify *Docker Compose*
resource with base directory `/music-index`. A second container, `sync`, runs `music sync --every 15`
from the same image, without network access and with Navidrome's data directory mounted read-only.

- read-only container, all capabilities dropped, `no-new-privileges`
- music directory mounted read-only; database directory writable for shopping-list and status edits
- bound to `127.0.0.1:8765` and published into the tailnet with `tailscale serve --https=8765`; no public route
- set `MUSIC_UI_HOST` to the host's tailnet DNS name in Coolify

The sync container upgrades the database when it starts and writes files and Navidrome playlists.
The web container writes to `procurement`, updates the original status in `files` and dismisses sync
issues. Imports and research run on the host with the CLI against the database under
`/srv/data/music-index`. Back up the database before deploying a new revision and before bulk imports.
