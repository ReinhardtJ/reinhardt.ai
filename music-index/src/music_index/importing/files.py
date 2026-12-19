"""Stage tagged audio files without changing or moving the supplied originals."""

import json
import shutil
from datetime import date

from PIL import Image

from ..metadata import EXTENSIONS, read_metadata
from . import Album, Track
from .bandcamp import PRIVATE, position


def load(paths, work, *, purchased_on=None, cover=None):
    if not paths:
        raise ValueError("Supply at least one audio file")
    if purchased_on:
        purchased_on = date.fromisoformat(purchased_on).isoformat()
    groups = {}
    seen = set()
    for i, path in enumerate(paths):
        ext = path.suffix.lower()
        if not path.is_file() or ext not in EXTENSIONS - {".m4v", ".m4b"}:
            raise ValueError("Expected a local audio file")
        stat = path.stat()
        key = stat.st_dev, stat.st_ino
        if key in seen:
            raise ValueError("Duplicate input file")
        seen.add(key)
        staged = work / f"audio-{i}{ext}"
        shutil.copyfile(path, staged)
        fields, raw = read_metadata(staged)
        if PRIVATE.search(json.dumps(raw)):
            raise ValueError("Private download data in audio tags")
        if (
            fields["is_video"]
            or not fields["title"]
            or not fields["artist"]
            or not fields["duration_seconds"]
            or fields["duration_seconds"] <= 0
        ):
            raise ValueError("Expected tagged audio with title, artist and duration")
        artist = fields["album_artist"] or fields["artist"]
        title = fields["album"] or ""
        disc = position(fields["disc_number"] or "1")
        number = position(fields["track_number"]) if fields["track_number"] else 0
        # A store ID is public metadata. Never infer ownership from a tag.
        store_id = (raw.get("plID") or [None])[0]
        if not isinstance(store_id, int) or store_id <= 0:
            store_id = None
        url = f"https://music.apple.com/album/{store_id}" if store_id else None
        group = (artist, title)
        if group not in groups:
            groups[group] = Album(
                "iTunes Store" if store_id else "File",
                title,
                artist,
                [],
                url=url,
                purchased_on=purchased_on,
                loose=True,
            )
        album = groups[group]
        if album.url != url:
            raise ValueError("Inconsistent store IDs within an album")
        album.tracks.append(Track(staged, disc, number, fields))
    for album in groups.values():
        album.tracks.sort(key=lambda t: (t.disc, t.position, t.tags["title"]))
        slots = [(t.disc, t.position) for t in album.tracks if t.position and album.title]
        if len(set(slots)) != len(slots):
            raise ValueError("Duplicate disc and track position")
        if not album.title or len(slots) < len(album.tracks):
            album.warnings.append(
                "Files without album or track number have no release association."
            )
    if cover:
        if len(groups) != 1 or not cover.is_file() or cover.stat().st_size > 32 * 1024**2:
            raise ValueError("Supply one album and one cover up to 32 MiB")
        with Image.open(cover) as image:
            if image.format not in ("JPEG", "PNG"):
                raise ValueError("Expected JPEG or PNG cover")
            dest = work / ("art.png" if image.format == "PNG" else "art.jpg")
            image.verify()
        shutil.copyfile(cover, dest)
        next(iter(groups.values())).cover = dest
    return list(groups.values())
