"""Local catalog browser. Serve thumbnails and indexed media for playback.

Shopping-list and original-status edits are accepted from the app's own origin."""

import base64
import sqlite3
import stat
from contextlib import closing, contextmanager
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

import mutagen
from mutagen.flac import Picture
from PIL import Image, ImageOps
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import catalog, enrichment, procurement
from .exchange import ExchangeRates
from .metadata import MEDIA_TYPES

# Built by the Svelte project in /frontend (npm run build). Hashed bundles live in ui/assets.
UI = Path(__file__).with_name("ui")
MAX_DECODERS = BoundedSemaphore(3)
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


def reader(path: Path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    return db


@contextmanager
def writer(path: Path):
    """Write access to an existing, migrated index. Each edit starts its own transaction."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if db.execute("PRAGMA user_version").fetchone()[0] < 6:
            raise HTTPException(503)
        yield db


async def json_body(request):
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(415)
    try:
        return await request.json()
    except ValueError as exc:
        raise HTTPException(400) from exc


def same_origin(request):
    """Refuse writes another site could trigger from the owner's browser."""
    origin = request.headers.get("origin")
    if not origin or urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403)


def embedded_image(path):
    audio = mutagen.File(path)
    tags = getattr(audio, "tags", None) or {}
    pictures = getattr(audio, "pictures", None)
    if not pictures and hasattr(tags, "getall"):
        pictures = tags.getall("APIC")
    if pictures:
        return next((p for p in pictures if p.type == 3), pictures[0]).data
    if tags.get("covr"):
        return bytes(tags["covr"][0])
    if tags.get("metadata_block_picture"):
        return Picture(base64.b64decode(tags["metadata_block_picture"][0])).data
    if tags.get("coverart"):
        return base64.b64decode(tags["coverart"][0])
    raise ValueError("No embedded cover")


@lru_cache(maxsize=256)
def thumbnail(path, digest):
    # The digest invalidates the cache when a file is replaced at the same path.
    with MAX_DECODERS:
        data = embedded_image(path)
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP", "GIF", "BMP")) as im:
            if im.width * im.height > 32_000_000:
                raise ValueError("Image too large")
            im.thumbnail((448, 448), Image.Resampling.LANCZOS)
            out = BytesIO()
            ImageOps.exif_transpose(im).convert("RGB").save(out, "JPEG", quality=86)
            return out.getvalue()


def list_change(method, body):
    """Validate a POST (add one target) or PUT (complete order) body before opening the database."""
    is_id = lambda v: type(v) is int
    if method == "POST" and isinstance(body, dict) and len(body) == 1:
        ((target, value),) = body.items()
        if target in procurement.TARGETS and is_id(value):
            return lambda db: procurement.add(db, target, value)
    if method == "PUT" and isinstance(body, dict) and body.keys() == {"ids"}:
        ids = body["ids"]
        if isinstance(ids, list) and all(map(is_id, ids)):
            return lambda db: procurement.reorder(db, ids)
    raise HTTPException(400)


def create_app(database: Path, music: Path, tailnet_host: str = "", ui: Path = UI):
    music = music.resolve()
    hosts = ["127.0.0.1", "localhost"]
    if tailnet_host:
        hosts.append(tailnet_host)

    rates = ExchangeRates()

    def exchange_rates(request):
        return JSONResponse(rates.get(), headers=HEADERS)

    def health(request):
        try:
            with closing(reader(database)) as db:
                db.execute("SELECT id FROM library LIMIT 1").fetchone()
            if not music.is_dir():
                raise HTTPException(503)
        except sqlite3.Error as exc:
            raise HTTPException(503) from exc
        return Response(status_code=204, headers=HEADERS)

    def asset(request):
        # Path parameters cannot contain "/", so only files directly in ui or ui/assets match.
        name = request.path_params.get("name", "index.html")
        folder = ui / "assets" if request.url.path.startswith("/assets/") else ui
        path = folder / name
        if name.startswith(".") or not path.is_file() or path.is_symlink():
            raise HTTPException(404)
        headers = HEADERS
        if folder != ui:
            headers = {**HEADERS, "Cache-Control": "private, max-age=31536000, immutable"}
        return FileResponse(path, headers=headers)

    def library(request):
        with closing(reader(database)) as db:
            rows = list(catalog.library(db))
            multiple = {
                row[0]
                for row in db.execute(
                    """SELECT track_id FROM files JOIN paths USING(sha256) WHERE present
                       GROUP BY track_id HAVING count(DISTINCT sha256)>1"""
                )
            }
            for track in rows:
                track["multiple_versions"] = track["id"] in multiple
            return JSONResponse(
                {
                    "tracks": rows,
                    "modified": database.stat().st_mtime,
                    "procurement": procurement.items(db),
                    **enrichment.collection(db),
                },
                headers=HEADERS,
            )

    def edit_original(track_id, body):
        with writer(database) as db:
            catalog.mark_original(
                db, track_id, body["original"], expected=(body["sha256"], body["previous"])
            )
        return JSONResponse(
            {"original": body["original"], "modified": database.stat().st_mtime}, headers=HEADERS
        )

    async def change_original(request):
        same_origin(request)
        body = await json_body(request)
        if (
            not isinstance(body, dict)
            or body.keys() != {"sha256", "previous", "original"}
            or not isinstance(body["sha256"], str)
            or len(body["sha256"]) != 64
            or body["previous"] not in catalog.ORIGINAL_STATUSES
            or body["original"] not in catalog.ORIGINAL_STATUSES
        ):
            raise HTTPException(400)
        try:
            return await run_in_threadpool(edit_original, request.path_params["id"], body)
        except ValueError as exc:
            raise HTTPException(409) from exc

    def edit_list(change):
        with writer(database) as db, db:
            db.execute("BEGIN IMMEDIATE")
            change(db)
            result = procurement.items(db)
        return JSONResponse({"items": result}, headers=HEADERS)

    async def change_list(request):
        same_origin(request)
        if request.method == "DELETE":
            entry = request.path_params["id"]
            change = lambda db: procurement.remove(db, entry)
        else:
            change = list_change(request.method, await json_body(request))
        try:
            return await run_in_threadpool(edit_list, change)
        except LookupError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(409) from exc

    def detail(request):
        with closing(reader(database)) as db:
            row = db.execute(
                "SELECT id,sha256 FROM library WHERE id=?", (request.path_params["id"],)
            ).fetchone()
            if not row:
                raise HTTPException(404)
            return JSONResponse(catalog.details(db, row), headers=HEADERS)

    def album_cover(request):
        group = str(request.path_params["group"])
        folder = database.parent / "covers"
        path = folder / (group + ".jpg")
        if not path.is_file() or path.is_symlink() or folder.is_symlink():
            raise HTTPException(404)
        return FileResponse(
            path,
            media_type="image/jpeg",
            headers={**HEADERS, "Cache-Control": "private, max-age=3600"},
        )

    def indexed_file(digest, *, require_cover=False):
        with closing(reader(database)) as db:
            row = db.execute(
                """SELECT path, size_bytes, mtime_ns, is_video FROM paths JOIN files USING(sha256)
                   WHERE sha256=? AND present=1 AND error IS NULL AND (NOT ? OR has_cover=1)
                   ORDER BY path LIMIT 1""",
                (digest, require_cover),
            ).fetchone()
        if not row:
            raise HTTPException(404)
        try:
            path = music / row["path"]
            if not path.is_relative_to(music) or path.resolve(strict=True) != path:
                raise HTTPException(404)
            st = path.stat()
        except (OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(404) from exc
        if not stat.S_ISREG(st.st_mode) or (st.st_size, st.st_mtime_ns) != (
            row["size_bytes"],
            row["mtime_ns"],
        ):
            raise HTTPException(404)
        return path, st, row["is_video"]

    def audio(request):
        path, st, video = indexed_file(request.path_params["digest"])
        media_type = MEDIA_TYPES.get(path.suffix.lower())
        if not media_type:
            raise HTTPException(404)
        # FileResponse handles byte ranges, including the initial probe from Safari.
        return FileResponse(
            path, media_type="video/mp4" if video else media_type, stat_result=st, headers=HEADERS
        )

    def cover(request):
        digest = request.path_params["digest"]
        path, _, _ = indexed_file(digest, require_cover=True)
        try:
            data = thumbnail(path, digest)
        except (OSError, ValueError, mutagen.MutagenError, Image.DecompressionBombError) as exc:
            raise HTTPException(404) from exc
        return Response(
            data,
            media_type="image/jpeg",
            headers={**HEADERS, "Cache-Control": "private, max-age=3600"},
        )

    return Starlette(
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=hosts)],
        routes=[
            Route("/", asset),
            Route("/health", health),
            Route("/api/library", library),
            Route("/api/exchange-rates", exchange_rates),
            Route("/api/tracks/{id:int}", detail),
            Route("/api/tracks/{id:int}/original", change_original, methods=["PUT"]),
            Route("/api/procurement", change_list, methods=["POST", "PUT"]),
            Route("/api/procurement/{id:int}", change_list, methods=["DELETE"]),
            Route("/api/album-covers/{group:uuid}", album_cover),
            Route("/api/covers/{digest}", cover),
            Route("/api/audio/{digest}", audio),
            Route("/assets/{name}", asset),
            Route("/{name}", asset),
        ],
    )
