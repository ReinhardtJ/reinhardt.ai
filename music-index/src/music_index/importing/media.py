"""Verify audio and complete tags on private working copies only."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

from mutagen.flac import FLAC, Picture
from mutagen.mp4 import MP4, Atoms, MP4Cover, MP4FreeForm
from PIL import Image

from ..metadata import read_metadata
from . import sha256


def _mp4_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        atoms = [a for a in Atoms(f).atoms if a.name == b"mdat"]
        if not atoms:
            raise ValueError("Missing MP4 media data")
        for atom in atoms:
            f.seek(atom.offset + atom.length - atom.datalength)
            left = atom.datalength
            while left > 0:
                chunk = f.read(min(left, 1024**2))
                if not chunk:
                    raise ValueError("Truncated MP4 media data")
                digest.update(chunk)
                left -= len(chunk)
    return digest.hexdigest()


def _remux(path, audio, ffmpeg):
    # Store files may also carry the owner in the audio sample description.
    # Rebuild the container, retaining the exact AAC packets and public tags.
    if not ffmpeg:
        raise ValueError("Set MUSIC_FFMPEG to import audio containing Apple account tags")
    output = path.with_suffix(".clean.m4a")
    proc = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            "mov",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-map_metadata",
            "-1",
            "-c:a",
            "copy",
            str(output),
        ],
        capture_output=True,
        timeout=600,
        check=False,
    )
    if proc.returncode:
        raise ValueError("Cannot copy the original audio into a clean container")
    output.replace(path)
    clean = MP4(path)
    if clean.tags is None:
        clean.add_tags()
    clean.tags.clear()
    clean.tags.update(audio.tags)
    return clean


def _prepare_mp4(album, track, ffmpeg):
    audio = MP4(track.path)
    if audio.info.codec in {"drms", "enca"}:
        raise ValueError("Expected unprotected audio")
    private = {"apID", "ownr", "purd", "xid ", "akID", "atvs"}
    if not (
        private.intersection(audio.keys())
        or track.recording
        or (album.cover and not audio.get("covr"))
    ):
        return
    before = _mp4_digest(track.path)
    if {"apID", "ownr"}.intersection(audio.keys()):
        audio = _remux(track.path, audio, ffmpeg)
    for name in private:
        audio.tags.pop(name, None)
    if track.recording:
        row = track.recording
        identifiers = {
            "MusicBrainz Track Id": row["recording"]["id"],
            "MusicBrainz Release Track Id": row["id"],
            "MusicBrainz Album Id": album.release["id"],
            "MusicBrainz Release Group Id": album.release["release-group"]["id"],
        }
        codes = row["recording"].get("isrcs", [])
        if len(codes) == 1:
            identifiers["ISRC"] = codes[0]
        for name, value in identifiers.items():
            key = "----:com.apple.iTunes:" + name
            if key in audio and audio[key] != [value.encode()]:
                raise ValueError("Embedded identifier conflicts with MusicBrainz")
            audio[key] = [MP4FreeForm(value.encode())]
    if album.cover and not audio.get("covr"):
        fmt = MP4Cover.FORMAT_PNG if album.cover.suffix == ".png" else MP4Cover.FORMAT_JPEG
        audio["covr"] = [MP4Cover(album.cover.read_bytes(), imageformat=fmt)]
    audio.save()
    if _mp4_digest(track.path) != before or private.intersection(MP4(track.path).keys()):
        raise ValueError("Could not verify MP4 media and tags")
    track.tags, _ = read_metadata(track.path)


def audio_digest(path: Path):
    """SHA-256 of audio payload independent of FLAC or MPEG-4 tags."""
    if path.suffix.lower() in {".mp4", ".m4a"}:
        return _mp4_digest(path)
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
        if album.loose and t.path.suffix in {".m4a", ".mp4"}:
            _prepare_mp4(album, t, ffmpeg)
        if t.path.suffix == ".flac":
            if not _complete(album, t, genre, published, ffmpeg):
                warning = "FLAC frames checked. Full PCM verification requires FFmpeg and a supported MD5 signature."
                if warning not in album.warnings:
                    album.warnings.append(warning)
            t.tags, _ = read_metadata(t.path)
        t.digest = sha256(t.path)
    if len({t.digest for t in album.tracks}) != len(album.tracks):
        raise ValueError("Duplicate files in the same import")
