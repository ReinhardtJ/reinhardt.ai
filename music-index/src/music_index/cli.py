"""Terminal interface. Native paths are configured outside of the catalog."""

import json
import os
import signal
import sqlite3
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text
from sqlalchemy.exc import SQLAlchemyError

from . import catalog
from .database import copy, database_path, open_engine, reason, upgrade
from .scanner import scan as scan_library

app = typer.Typer(
    no_args_is_help=True, help="Local music catalog. Existing audio files are never modified."
)
console = Console()
JsonFlag = Annotated[
    bool, typer.Option("--json", help="Include paths and all embedded tags as JSON.")
]


def music_path():
    return Path(os.getenv("MUSIC_PATH") or Path.home() / "Navidrome/music").expanduser().resolve()


@contextmanager
def database(*, write=False, create=False):
    """One transaction on the upgraded catalog, committed on success if it may write."""
    path = database_path()
    try:
        if path.is_relative_to(music_path()):
            raise ValueError("DATABASE_PATH must be outside MUSIC_PATH")
        if create and not music_path().is_dir():
            raise ValueError(f"Missing music folder: {music_path()}")
        upgrade(path, create=create)
        with open_engine(path, "rw" if write else "ro").begin() as db:
            yield db
    except (OSError, SQLAlchemyError, ValueError) as exc:
        typer.echo(f"Error: {reason(exc)}", err=True)
        raise typer.Exit(1) from exc


def emit(data):
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2))


@app.command()
def scan(
    full: bool = typer.Option(False, "--full", help="Rehash and reread even unchanged files."),
    allow_empty: bool = typer.Option(
        False, "--allow-empty", help="Mark all tracks missing if the folder is empty."
    ),
):
    """Scan MUSIC_PATH into DATABASE_PATH. Commit only a complete inventory."""
    with database(write=True, create=True) as db:
        result = scan_library(db, music_path(), full=full, allow_empty=allow_empty)
    emit(result)
    if result["errors"]:
        typer.echo("Metadata failures. See 'music list --errors'.", err=True)
        raise typer.Exit(2)


@app.command()
def ui(port: int = typer.Option(8765, min=1, max=65535)):
    """Serve the dashboard with shopping-list and original-status editing."""
    import uvicorn

    from .web import create_app

    if not database_path().is_file():
        raise typer.BadParameter("No index. Run 'music scan' first.")
    bind = os.getenv("MUSIC_UI_BIND", "127.0.0.1")
    host = os.getenv("MUSIC_UI_HOST", "").strip()
    if bind != "127.0.0.1" and not host:
        raise typer.BadParameter("MUSIC_UI_HOST is required for container deployments.")
    if host and (not host.endswith(".ts.net") or not all(c.isalnum() or c in ".-" for c in host)):
        raise typer.BadParameter("Set MUSIC_UI_HOST to the exact tailnet DNS name without a port.")
    typer.echo(f"Musikindex  http://{bind}:{port}")
    uvicorn.run(
        create_app(database_path(), music_path(), host), host=bind, port=port, access_log=False
    )


@app.command()
def report():
    """Write a standalone, offline HTML snapshot to standard output."""
    with database() as db:
        rows = [catalog.details(db, t) for t in catalog.library(db)]
        template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
        # A tag can contain anything, including a closing </script> element.
        data = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
        page = template.replace("__DATE__", datetime.now().strftime("%d.%m.%Y %H:%M"))
        typer.echo(page.replace("__TRACKS__", data))


@app.command()
def stats():
    """Summarize availability, quality and missing tags as JSON."""
    with database() as db:
        emit(catalog.stats(db))


def display(db, rows, as_json):
    if as_json:
        emit([catalog.details(db, row) for row in rows])
        return
    table = Table(
        "ID",
        "Artist",
        "Title",
        "Local",
        "Original",
        "Codec",
        "Missing / review",
        show_edge=False,
        pad_edge=False,
        header_style="bold cyan",
    )
    for t in rows:
        issues = t["missing_tags"] + ["? " + key for key in t["placeholders"]]
        table.add_row(
            str(t["id"]),
            Text(t["artist"] or "—"),
            Text(t["display_title"]),
            "yes" if t["present"] else "no",
            t["original"] or "—",
            (t["codec"] or "—") + (" (video)" if t["is_video"] else ""),
            Text(
                t["error"] or ", ".join(issues) or "—",
                style="yellow" if catalog.needs_review(t) else "",
            ),
        )
    console.print(table)
    console.print(f"{table.row_count} tracks")


@app.command("list")
def list_tracks(
    missing: bool = False,
    incomplete_tags: bool = False,
    review: Annotated[
        bool, typer.Option("--review", help="Missing core tags, placeholders or read errors.")
    ] = False,
    non_original: bool = False,
    unknown_original: bool = False,
    videos: bool = False,
    errors: bool = False,
    as_json: JsonFlag = False,
):
    """List tracks, optionally filtered. --non-original only includes an explicit 'no'."""
    with database() as db:
        rows = catalog.matches(
            db,
            missing=missing,
            incomplete_tags=incomplete_tags,
            review=review,
            non_original=non_original,
            unknown_original=unknown_original,
            videos=videos,
            errors=errors,
        )
        display(db, rows, as_json)


@app.command()
def search(query: str, as_json: JsonFlag = False):
    """Search artist, title, album, path or MusicBrainz recording ID."""
    with database() as db:
        display(db, catalog.matches(db, query), as_json)


@app.command()
def show(track_id: int):
    """Show one track with its tags and paths as JSON."""
    with database() as db:
        track = next((t for t in catalog.library(db) if t["id"] == track_id), None)
        if not track:
            raise ValueError(f"No track with ID {track_id}")
        emit(catalog.details(db, track))


@app.command()
def duplicates():
    """Show exact copies and possible matches. Never merge by name or recording ID."""
    with database() as db:
        emit(catalog.duplicates(db))


@app.command()
def mark_original(
    track_id: int, source: str | None = None, status: str = "yes", purchased_on: str | None = None
):
    """Set provenance on a local version. Use --status yes/no/unknown and ISO dates."""
    with database(write=True) as db:
        catalog.mark_original(db, track_id, status, source, purchased_on)
    typer.echo(f"Track {track_id} original={status}")


@app.command()
def import_playlist(snapshot: Path):
    """Import one complete JSON playlist, replacing its previous order."""
    from .playlists import import_playlist as ingest

    with database(write=True) as db:
        result = ingest(db, json.loads(snapshot.read_text(encoding="utf-8")))
    emit(result)


@app.command()
def sync(
    apply: bool = typer.Option(False, "--apply", help="Commit the changes."),
    every: int | None = typer.Option(
        None, "--every", min=1, metavar="MINUTES", help="Keep running and commit each time."
    ),
    accept_removals: bool = typer.Option(
        False, "--accept-removals", help="Confirm that many files or playlists were deleted."
    ),
):
    """Follow the music folder and your Navidrome playlists and plays. Preview by default."""
    from .sync.service import SYNC_ERRORS

    if every and accept_removals:
        raise typer.BadParameter("--accept-removals confirms a single sync, not all to come.")
    if every:
        # As the first process in a container, Python would ignore the signal.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        try:
            result = {
                "applied": apply or bool(every),
                **_sync_once(apply or every, accept_removals),
            }
            typer.echo(json.dumps(result, ensure_ascii=False, indent=None if every else 2))
        except SYNC_ERRORS as exc:
            typer.echo(f"Nothing synced: {reason(exc)}", err=True)
            if not every:
                raise typer.Exit(1) from exc
        if not every:
            return
        time.sleep(every * 60)


def _sync_once(apply, accept_removals):
    from .sync.navidrome import read_server as read_navidrome
    from .sync.service import sync as run_sync

    def read_server():
        return read_navidrome(
            Path(required_setting("NAVIDROME_DATABASE")),
            os.getenv("NAVIDROME_USER") or "admin",
            required_setting("NAVIDROME_URL").rstrip("/"),
        )

    with _target(apply) as path:
        return run_sync(
            path, music_path(), read_server, datetime.now(UTC), accept_removals=accept_removals
        )


@app.command("sync-health")
def sync_health():
    """Fail if no complete sync succeeded within the last hour."""
    from .sync.state import status

    try:
        with open_engine(database_path()).begin() as db:
            result = status(db, datetime.now(UTC))
    except SQLAlchemyError as exc:
        typer.echo(f"Error: {reason(exc)}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Last success: {result['succeeded_at']}, error: {result['error']}")
    if result["stale"]:
        raise typer.Exit(1)


def required_setting(name):
    if not (value := os.getenv(name, "").strip()):
        raise ValueError(f"{name} is not set")
    return value


@app.command()
def merge(keep: int, drop: Annotated[list[int], typer.Argument()]):
    """Merge tracks into KEEP: files, platform entries and notes move, DROP is removed."""
    with database(write=True) as db:
        for track_id in drop:
            catalog.merge(db, keep, track_id)
    typer.echo(f"Merged {', '.join(map(str, drop))} into {keep}")


@app.command()
def separate(
    a: int,
    b: int,
    undo: bool = typer.Option(False, "--undo", help="Allow the pair as candidates again."),
):
    """Mark two tracks as different recordings, so they are no duplicate candidates."""
    with database(write=True) as db:
        catalog.separate(db, a, b, undo)
    typer.echo(f"Tracks {a} and {b} {'may match again' if undo else 'stay separate'}")


@app.command()
def enrich(snapshot: Path | None = None, apply: bool = typer.Option(False, "--apply")):
    """Classify tracks, collect IDs and optionally import reviewed research. Preview by default."""
    from .enrichment import apply_research, prepare, report

    def run(db):
        if snapshot:
            apply_research(db, json.loads(snapshot.read_text(encoding="utf-8")))
        else:
            prepare(db)
        return report(db)

    _preview_or_apply(run, apply)


@app.command()
def offers(snapshot: Path, apply: bool = typer.Option(False, "--apply")):
    """Preview a reviewed purchase/download snapshot. Use --apply to commit."""
    from .offers import apply_offers

    def run(db):
        return apply_offers(db, json.loads(snapshot.read_text(encoding="utf-8")))

    _preview_or_apply(run, apply)


def _preview_or_apply(run, apply):
    try:
        with _target(apply) as path, open_engine(path, "rw").begin() as db:
            result = run(db)
    except (ValueError, KeyError, TypeError, sqlite3.Error, SQLAlchemyError, OSError) as exc:
        typer.echo(f"Invalid research import: {reason(exc)}", err=True)
        raise typer.Exit(1) from exc
    emit({"applied": apply, **result})


@contextmanager
def _target(apply):
    """The upgraded catalog itself, or a temporary copy of it for a preview."""
    if apply:
        upgrade(database_path())
        yield database_path()
        return
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "preview.db"
        copy(database_path(), path)
        upgrade(path)
        yield path


@app.command("import")
def import_music(
    paths: Annotated[
        list[Path] | None, typer.Argument(help="Audio files or one Bandcamp ZIP.")
    ] = None,
    source: Annotated[
        str, typer.Option("--from", "--source", help="Input type: files or bandcamp.")
    ] = ...,
    apply: Annotated[
        bool, typer.Option("--apply", help="Publish files and commit the catalog changes.")
    ] = False,
    purchased_on: Annotated[
        str | None,
        typer.Option("--purchased-on", help="Confirm the input as a purchase (YYYY-MM-DD)."),
    ] = None,
    album_url: Annotated[
        str | None,
        typer.Option("--album-url", help="Public album page for optional release matching."),
    ] = None,
    genre: Annotated[
        str | None, typer.Option("--genre", help="Fill missing FLAC genre tags.")
    ] = None,
    cover: Annotated[
        Path | None, typer.Option("--cover", help="JPEG or PNG for one album of files.")
    ] = None,
    release_mbid: Annotated[
        str | None,
        typer.Option(
            "--release-mbid", help="Verify a complete file import against this MusicBrainz release."
        ),
    ] = None,
):
    """Preview a music import. Add --apply to publish and update the catalog.

    music import --from files track.m4a another.mp3

    Files are grouped by their tags. Apple account tags require FFmpeg to
    remux without transcoding. Supply --cover for a single album and
    --release-mbid for optional online matching of a complete digital edition.

    music import --from bandcamp album.zip

    A local ZIP is processed offline unless you supply --album-url. To confirm
    ownership, pass --purchased-on YYYY-MM-DD. Existing files are never replaced.

    music import --from bandcamp --apply

    With no path, enter a private receipt at the hidden prompt or via stdin.
    Receipt mode downloads one FLAC album, also during preview. Only --apply
    keeps the downloaded ZIP under purchases/ beside the catalog.

    Public album URLs enable Bandcamp and MusicBrainz lookups. Set TIDAL_CLIENT_ID
    and TIDAL_CLIENT_SECRET for optional TIDAL matching in Germany. Use MUSIC_FFMPEG
    for an explicit decoder path. Set MUSIC_IMPORT_TMP to a private directory on
    the music filesystem when music and catalog are on different volumes.
    """
    import subprocess
    import sys
    import tempfile
    import zlib

    from mutagen import MutagenError

    from .importing import bandcamp, files, lookup, media, publish

    paths = paths or []
    if source not in ("bandcamp", "files", "file"):
        raise typer.BadParameter("Supported input: files or bandcamp", param_hint="--from")
    if source == "bandcamp" and (len(paths) > 1 or cover or release_mbid):
        raise typer.BadParameter("Bandcamp accepts one ZIP or a receipt, without file options")
    if source != "bandcamp" and album_url:
        raise typer.BadParameter("--album-url is for Bandcamp only")
    root, db_path = music_path(), database_path()
    if not db_path.is_file() or db_path.is_relative_to(root) or not root.is_dir():
        raise typer.BadParameter("Check MUSIC_PATH and DATABASE_PATH and run music scan first")
    if any(
        str(path).startswith(("https:/", "http:/")) or bandcamp.PRIVATE.search(str(path))
        for path in paths
    ):
        raise typer.BadParameter("Use the hidden prompt for receipts")
    try:
        folder = Path(
            os.getenv("MUSIC_IMPORT_TMP") or (db_path.parent if apply else tempfile.gettempdir())
        ).resolve()
        if folder.is_relative_to(root):
            raise ValueError("Keep the staging directory outside MUSIC_PATH")
        with tempfile.TemporaryDirectory(prefix="music-import-", dir=folder) as temp:
            if source != "bandcamp":
                albums = files.load(paths, Path(temp), purchased_on=purchased_on, cover=cover)
                if release_mbid:
                    if len(albums) != 1:
                        raise ValueError("--release-mbid requires exactly one album")
                    lookup.exact_release(albums[0], release_mbid)
                for album in albums:
                    media.prepare(album, genre)
                emit(publish.execute_many(db_path, root, albums, apply=apply))
                return
            path = paths[0] if paths else None
            receipt = None
            if path is None:
                if purchased_on or album_url:
                    raise ValueError("A receipt provides its own purchase date and URL")
                receipt = (
                    typer.prompt("Bandcamp receipt URL", hide_input=True)
                    if sys.stdin.isatty()
                    else sys.stdin.readline().strip()
                )
                if not receipt:
                    raise ValueError("Expected a Bandcamp ZIP path or a receipt on stdin")
            album = bandcamp.load(
                path, Path(temp), receipt=receipt, url=album_url, purchased_on=purchased_on
            )
            found, published = lookup.enrich(album) if album.url else (None, None)
            media.prepare(album, genre or found, published)
            emit(publish.execute(db_path, root, album, apply=apply))
    except (
        OSError,
        ValueError,
        sqlite3.Error,
        SQLAlchemyError,
        MutagenError,
        subprocess.TimeoutExpired,
        EOFError,
        zlib.error,
    ) as exc:
        typer.echo(f"Import failed: {reason(exc)}", err=True)
        raise typer.Exit(1) from None
