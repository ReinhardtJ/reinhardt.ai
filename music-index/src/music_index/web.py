"""Local read-only browser. Serve thumbnails, never audio or arbitrary files."""

import base64
import sqlite3
from contextlib import closing
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore

import mutagen
from mutagen.flac import Picture
from PIL import Image, ImageOps
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import catalog, enrichment
from .exchange import ExchangeRates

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
            rows = [dict(t, review=catalog.needs_review(t)) for t in catalog.library(db)]
            return JSONResponse(
                {"tracks": rows, "modified": database.stat().st_mtime, **enrichment.collection(db)},
                headers=HEADERS,
            )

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

    def cover(request):
        digest = request.path_params["digest"]
        with closing(reader(database)) as db:
            row = db.execute(
                """SELECT path, size_bytes, mtime_ns FROM paths JOIN files USING(sha256)
                                WHERE sha256=? AND present=1 AND has_cover=1 ORDER BY path LIMIT 1""",
                (digest,),
            ).fetchone()
        if not row:
            raise HTTPException(404)
        try:
            path = (music / row["path"]).resolve(strict=True)
            if not path.is_relative_to(music) or not path.is_file():
                raise HTTPException(404)
            st = path.stat()
            if (st.st_size, st.st_mtime_ns) != (row["size_bytes"], row["mtime_ns"]):
                raise HTTPException(404)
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
            Route("/api/album-covers/{group:uuid}", album_cover),
            Route("/api/covers/{digest}", cover),
            Route("/assets/{name}", asset),
            Route("/{name}", asset),
        ],
    )
