"""Bandcamp album sources. Never pass a receipt URL to the catalog or to a subprocess."""

import json
import re
import shutil
import stat
from datetime import date
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from PIL import Image

from ..metadata import EXTENSIONS, read_metadata
from ..text import folded
from . import Album, Track

AGENT = "MusicIndex/0.1 (https://github.com/ReinhardtJ/reinhardt.ai)"
MAX_SIZE = 8 * 1024**3
PUBLIC = re.compile(r"https://[a-z0-9-]+\.bandcamp\.com/album/[a-zA-Z0-9_-]+/?")
AUDIO = {".flac", ".mp3", ".m4a", ".ogg", ".wav", ".aif", ".aiff"}
PRIVATE = re.compile(r"bandcamp\.com/download|[?&](sig|payment_id|token|signature)=", re.IGNORECASE)


def public_url(url):
    if not PUBLIC.fullmatch(url):
        raise ValueError("Expected a public HTTPS Bandcamp album URL without query parameters")
    return url.rstrip("/")


def _safe(url):
    p = urlsplit(url)
    if not (
        p.scheme == "https"
        and re.fullmatch(r"(?:[a-z0-9-]+\.)*(bandcamp\.com|bcbits\.com)", p.netloc)
    ):
        raise ValueError("Unexpected Bandcamp download host")
    return url


class _Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, _safe(newurl))


class _Receipt(HTMLParser):
    data = None

    def handle_starttag(self, tag, attrs):
        blob = dict(attrs).get("data-blob")
        if blob and "digital_items" in blob:
            self.data = json.loads(blob)


def download(receipt, work):
    """Return only the archive, public metadata and purchase date. Redact network errors."""
    try:
        p = urlsplit(receipt)
        if p.netloc != "bandcamp.com" or p.path != "/download" or not p.query:
            raise ValueError
        opener = build_opener(_Redirects())
        with opener.open(
            Request(_safe(receipt), headers={"User-Agent": AGENT}), timeout=30
        ) as reply:
            parser = _Receipt()
            parser.feed(reply.read(5_000_000).decode())
        data = parser.data
        if data.get("show_eu_withdrawal_checkbox") or not data.get("has_downloads"):
            raise ValueError
        (item,) = data["digital_items"]
        if item["item_type"] != "a" or item.get("is_preorder") or item.get("killed"):
            raise ValueError
        url = public_url(item["page_url"])
        purchased = parsedate_to_datetime(item["sold_date"]).date().isoformat()
        file = work / "download.zip"
        link = _safe(item["downloads"]["flac"]["url"])
        with (
            opener.open(Request(link, headers={"User-Agent": AGENT}), timeout=90) as reply,
            file.open("xb") as out,
        ):
            while chunk := reply.read(1024 * 1024):
                if out.tell() + len(chunk) > MAX_SIZE:
                    raise ValueError
                out.write(chunk)
        return file, url, purchased, (item["title"], int(item["track_count"]))
    except (
        HTTPException,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OverflowError,
    ):
        raise ValueError(
            "Cannot download this purchase. Use a Bandcamp receipt for one released album "
            "or pass the downloaded ZIP instead."
        ) from None


def _members(archive):
    entries = archive.infolist()
    if len(entries) > 1024 or sum(z.file_size for z in entries) > MAX_SIZE:
        raise ValueError("Album archive exceeds the size or file count limit")
    names = set()
    for z in entries:
        name = PurePosixPath(z.filename)
        mode = stat.S_IFMT(z.external_attr >> 16)
        if (
            name.is_absolute()
            or ".." in name.parts
            or "\\" in z.filename
            or ":" in z.filename
            or not name.name
            or z.orig_filename != z.filename
            or mode not in (0, stat.S_IFREG, stat.S_IFDIR)
            or z.flag_bits & 1
            or z.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
            or folded(str(name)) in names
        ):
            raise ValueError("Unsafe, encrypted or duplicate ZIP entry")
        names.add(folded(str(name)))
        if not z.is_dir() and "__MACOSX" not in name.parts:
            yield z, name


def _position(value):
    match = re.fullmatch(r"0*([1-9][0-9]{0,3})(?:/[0-9]+)?", value or "")
    if not match:
        raise ValueError("Missing or invalid track/disc number")
    return int(match[1])


def unpack(path, work):
    if not path.is_file() or path.stat().st_size > MAX_SIZE:
        raise ValueError("Expected one local Bandcamp album ZIP up to 8 GiB")
    tracks = []
    cover = None
    with ZipFile(path) as archive:
        for i, (entry, name) in enumerate(_members(archive)):
            ext = name.suffix.lower()
            art = name.name.lower() in {"cover.jpg", "cover.png", "cover.jpeg"}
            if ext in EXTENSIONS - AUDIO:
                raise ValueError("Unsupported media in album ZIP")
            if ext not in AUDIO and not art:
                # The purchase archive can contain booklets. Check their CRC too.
                with archive.open(entry) as extra:
                    while extra.read(1024**2):
                        pass
                continue
            if art and (cover or entry.file_size > 32 * 1024**2):
                raise ValueError("Ambiguous or oversized album cover")
            # No part of a supplied ZIP path is used as a destination.
            dest = work / f"entry-{i}{ext}"
            with archive.open(entry) as src, dest.open("xb") as out:
                shutil.copyfileobj(src, out, length=1024**2)
            if art:
                with Image.open(dest) as image:
                    if image.format != ("PNG" if ext == ".png" else "JPEG"):
                        raise ValueError("Unexpected album cover type")
                    image.verify()
                cover = dest
                continue
            fields, raw = read_metadata(dest)
            if PRIVATE.search(json.dumps(raw)):
                raise ValueError("Private download data in audio tags")
            if (
                not all(fields[k] for k in ("title", "artist", "album", "duration_seconds"))
                or fields["is_video"]
                or fields["duration_seconds"] <= 0
            ):
                raise ValueError("Expected tagged audio with title, artist, album and duration")
            tracks.append(
                Track(
                    dest,
                    _position(fields["disc_number"] or "1"),
                    _position(fields["track_number"]),
                    fields,
                )
            )
    if not tracks:
        raise ValueError("No supported audio in Bandcamp ZIP")
    if len({(t.disc, t.position) for t in tracks}) != len(tracks):
        raise ValueError("Duplicate disc and track position")
    if len({t.path.suffix for t in tracks}) != 1:
        raise ValueError("Mixed audio formats in Bandcamp ZIP")
    tracks.sort(key=lambda t: (t.disc, t.position))
    titles = {t.tags["album"] for t in tracks}
    artists = {t.tags["album_artist"] or t.tags["artist"] for t in tracks}
    if len(titles) != 1 or len(artists) != 1:
        raise ValueError("Expected exactly one album and one album artist")
    return Album("Bandcamp", titles.pop(), artists.pop(), tracks, cover=cover)


def load(path, work, *, receipt=None, url=None, purchased_on=None):
    if path is None:
        if url or purchased_on:
            raise ValueError("Receipt mode supplies its own album URL and purchase date")
        path, url, purchased_on, expected = download(receipt, work)
    if url:
        url = public_url(url)
    if purchased_on:
        purchased_on = date.fromisoformat(purchased_on).isoformat()
    try:
        album = unpack(path, work)
    except BadZipFile:
        raise ValueError("Invalid Bandcamp ZIP or failed CRC check") from None
    if receipt is not None:
        if (album.title, len(album.tracks)) != expected or any(
            t.path.suffix != ".flac" for t in album.tracks
        ):
            raise ValueError("Download differs from the purchase")
        album.archive = path
    album.url = url
    album.purchased_on = purchased_on
    return album
