"""Common input to the catalog importer. Only staged copies may be changed."""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Track:
    path: Path
    disc: int
    position: int
    tags: dict
    digest: str = ""
    recording: dict | None = None
    tidal: str | None = None


@dataclass
class Album:
    provider: str
    title: str
    artist: str
    tracks: list[Track]
    url: str | None = None
    purchased_on: str | None = None
    cover: Path | None = None
    archive: Path | None = None
    release: dict | None = None
    streaming: dict | None = None
    offer: dict | None = None
    warnings: list[str] = field(default_factory=list)
    loose: bool = False

    @property
    def total_tracks(self):
        if self.loose and not self.release:
            return None  # A selection of files can be an arbitrary part of an album.
        return len(self.tracks)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
