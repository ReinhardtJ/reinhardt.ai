"""Local catalog browser. Serve thumbnails and indexed media for playback.

Edits of the shopping list, original status and sync issues are accepted from the app's own origin."""

import base64
import stat
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

import mutagen
from mutagen.flac import Picture
from PIL import Image, ImageOps
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import catalog, enrichment, models, procurement
from .database import is_current, open_engine
from .exchange import ExchangeRates
from .metadata import MEDIA_TYPES
from .models import File, FilePath
from .sync import state as sync_state

# Built by the Svelte project in /frontend (npm run build). Hashed bundles live in ui/assets.
UI = Path(__file__).with_name("ui")
MAX_DECODERS = BoundedSemaphore(3)
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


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
    readonly = open_engine(database)
    writable = open_engine(database, "rw")

    @contextmanager
    def writer():
        """One write transaction on an existing index that the CLI has already upgraded."""
        with writable.begin() as db:
            if not is_current(db):
                raise HTTPException(503)
            yield db

    def exchange_rates(request):
        return JSONResponse(rates.get(), headers=HEADERS)

    def health(request):
        try:
            with readonly.connect() as db:
                db.execute(select(models.library.c.id).limit(1)).first()
            if not music.is_dir():
                raise HTTPException(503)
        except SQLAlchemyError as exc:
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
        with readonly.connect() as db:
            rows = list(catalog.library(db))
            multiple = set(
                db.scalars(
                    select(File.track_id)
                    .join(FilePath)
                    .where(FilePath.present == 1)
                    .group_by(File.track_id)
                    .having(func.count(File.sha256.distinct()) > 1)
                )
            )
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
        with writer() as db:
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
        with writer() as db:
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

    def sync_status(request):
        with readonly.connect() as db:
            if not is_current(db):
                raise HTTPException(503)
            return JSONResponse(sync_state.status(db, datetime.now(UTC)), headers=HEADERS)

    def dismiss_issue(request):
        same_origin(request)
        try:
            with writer() as db:
                sync_state.dismiss(db, request.path_params["id"])
        except LookupError as exc:
            raise HTTPException(404) from exc
        return Response(status_code=204, headers=HEADERS)

    def detail(request):
        with readonly.connect() as db:
            view = models.library.c
            row = (
                db.execute(select(view.id, view.sha256).where(view.id == request.path_params["id"]))
                .mappings()
                .first()
            )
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
        with readonly.connect() as db:
            files = (
                select(FilePath.path, File.size_bytes, FilePath.mtime_ns, File.is_video)
                .join(File)
                .where(FilePath.sha256 == digest, FilePath.present == 1, File.error.is_(None))
                .order_by(FilePath.path)
            )
            if require_cover:
                files = files.where(File.has_cover == 1)
            row = db.execute(files).first()
        if not row:
            raise HTTPException(404)
        try:
            path = music / row.path
            if not path.is_relative_to(music) or path.resolve(strict=True) != path:
                raise HTTPException(404)
            st = path.stat()
        except (OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(404) from exc
        if not stat.S_ISREG(st.st_mode) or (st.st_size, st.st_mtime_ns) != (
            row.size_bytes,
            row.mtime_ns,
        ):
            raise HTTPException(404)
        return path, st, row.is_video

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
            Route("/api/sync", sync_status),
            Route("/api/sync/issues/{id:int}", dismiss_issue, methods=["DELETE"]),
            Route("/api/album-covers/{group:uuid}", album_cover),
            Route("/api/covers/{digest}", cover),
            Route("/api/audio/{digest}", audio),
            Route("/assets/{name}", asset),
            Route("/{name}", asset),
        ],
    )
