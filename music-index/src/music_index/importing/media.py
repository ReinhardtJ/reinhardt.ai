"""Verify audio and complete FLAC tags on private working copies only."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

from mutagen.flac import FLAC, Picture
from PIL import Image

from ..metadata import read_metadata
from . import sha256


def audio_digest(path: Path):
    """SHA-256 of FLAC frames, independent of Vorbis tags and embedded pictures."""
    if path.suffix.lower() != ".flac":
        return sha256(path)
    with path.open("rb") as f:
        if f.read(4) != b"fLaC":
            raise ValueError("Expected native FLAC")
        while True:
            block = f.read(4)
            if len(block) != 4:
                raise ValueError("Truncated FLAC header")
            f.seek(int.from_bytes(block[1:], "big"), 1)
            if block[0] & 128:
                break
        if f.tell() >= path.stat().st_size:
            raise ValueError("Missing FLAC frames")
        return hashlib.file_digest(f, "sha256").hexdigest()


def _verify_pcm(path, info, ffmpeg):
    if not ffmpeg or not info.md5_signature or info.bits_per_sample not in (16, 24, 32):
        return False
    proc = subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            "flac",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-c:a",
            f"pcm_s{info.bits_per_sample}le",
            "-f",
            "md5",
            "-",
        ],
        capture_output=True,
        check=False,
        timeout=600,
    )
    if proc.returncode or proc.stdout.strip().lower() != f"md5={info.md5_signature:032x}".encode():
        raise ValueError("FLAC audio checksum failed")
    return True


def _complete(album, t, genre, published, ffmpeg):
    before = audio_digest(t.path)
    audio = FLAC(t.path)
    verified = _verify_pcm(t.path, audio.info, ffmpeg)
    defaults = {"albumartist": album.artist, "discnumber": str(t.disc), "genre": genre}
    if published and (not t.tags["date"] or published.startswith(t.tags["date"])):
        audio["date"] = published
    if t.recording:
        mb = album.release
        row = t.recording
        defaults.update(
            musicbrainz_trackid=row["recording"]["id"],
            musicbrainz_releasetrackid=row["id"],
            musicbrainz_albumid=mb["id"],
            musicbrainz_releasegroupid=mb["release-group"]["id"],
        )
        for key, value in defaults.items():
            if key.startswith("musicbrainz") and key in audio and audio[key] != [value]:
                raise ValueError("Embedded identifier conflicts with MusicBrainz")
        codes = row["recording"].get("isrcs", [])
        if len(codes) == 1:
            defaults["isrc"] = codes[0]
    for name, value in defaults.items():
        if value and not audio.get(name):
            audio[name] = value
    if not audio.pictures and album.cover:
        picture = Picture()
        picture.type = 3
        picture.data = album.cover.read_bytes()
        with Image.open(album.cover) as image:
            picture.width, picture.height = image.size
            picture.mime = Image.MIME[image.format]
        audio.add_picture(picture)
    audio.save()
    if audio_digest(t.path) != before:
        raise ValueError("FLAC audio changed while writing tags")
    return verified


def prepare(album, genre=None, published=None):
    ffmpeg = os.getenv("MUSIC_FFMPEG") or shutil.which("ffmpeg")
    for t in album.tracks:
        if t.path.suffix == ".flac":
            if not _complete(album, t, genre, published, ffmpeg):
                warning = "FLAC frames checked. Full PCM verification requires FFmpeg and a supported MD5 signature."
                if warning not in album.warnings:
                    album.warnings.append(warning)
            t.tags, _ = read_metadata(t.path)
        t.digest = sha256(t.path)
    if len({t.digest for t in album.tracks}) != len(album.tracks):
        raise ValueError("Duplicate files in the same import")
