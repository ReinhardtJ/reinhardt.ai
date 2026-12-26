"""Tables of the catalog. Schema changes need an Alembic revision, see migrations/."""

from typing import ClassVar

from sqlalchemy import (
    REAL,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    # Flags stay integers and dates ISO strings, as SQLite stores them and the API returns them.
    type_annotation_map: ClassVar = {str: Text, int: Integer, float: REAL}


def one_of(column, *values):
    return CheckConstraint(f"{column} IN ({','.join(map(repr, values))})")


class Track(Base):
    __tablename__ = "tracks"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str | None]
    artist: Mapped[str | None]
    album: Mapped[str | None]
    notes: Mapped[str | None]


class File(Base):
    """A distinct byte sequence. Provenance is specific to that version."""

    __tablename__ = "files"
    __table_args__ = (one_of("original", "yes", "no", "unknown"),)

    sha256: Mapped[str] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"))
    size_bytes: Mapped[int]
    original: Mapped[str] = mapped_column(server_default="unknown")
    source: Mapped[str | None]
    purchased_on: Mapped[str | None]
    title: Mapped[str | None]
    artist: Mapped[str | None]
    album: Mapped[str | None]
    album_artist: Mapped[str | None]
    track_number: Mapped[str | None]
    disc_number: Mapped[str | None]
    date: Mapped[str | None]
    genre: Mapped[str | None]
    recording_mbid: Mapped[str | None]
    codec: Mapped[str | None]
    duration_seconds: Mapped[float | None]
    bitrate_bps: Mapped[int | None]
    sample_rate_hz: Mapped[int | None]
    channels: Mapped[int | None]
    bit_depth: Mapped[int | None]
    lossless: Mapped[int | None]
    is_video: Mapped[int | None]
    has_cover: Mapped[int | None]
    missing_tags: Mapped[str]
    error: Mapped[str | None]
    # The encoded audio without tags and covers, NULL if not determined.
    audio_hash: Mapped[str | None]


Index("files_track", File.track_id)
Index("files_audio", File.audio_hash)


class FilePath(Base):
    __tablename__ = "paths"
    __table_args__ = (one_of("present", 0, 1),)

    path: Mapped[str] = mapped_column(primary_key=True)
    sha256: Mapped[str] = mapped_column(ForeignKey("files.sha256"), primary_key=True)
    mtime_ns: Mapped[int]
    ctime_ns: Mapped[int]
    present: Mapped[int]


Index("live_path", FilePath.path, unique=True, sqlite_where=text("present = 1"))
Index("paths_file", FilePath.sha256)


class Tag(Base):
    __tablename__ = "tags"

    sha256: Mapped[str] = mapped_column(ForeignKey("files.sha256"), primary_key=True)
    name: Mapped[str] = mapped_column(primary_key=True)
    value_json: Mapped[str]


class Playlist(Base):
    __tablename__ = "playlists"
    __table_args__ = (UniqueConstraint("platform", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str]
    external_id: Mapped[str]
    name: Mapped[str]
    url: Mapped[str]


class ExternalTrack(Base):
    __tablename__ = "external_tracks"
    __table_args__ = (
        CheckConstraint("duration_seconds >= 0"),
        CheckConstraint("(external_id IS NULL) != (fallback_key IS NULL)"),
        UniqueConstraint("platform", "external_id"),
        UniqueConstraint("platform", "fallback_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str]
    external_id: Mapped[str | None]
    url: Mapped[str | None]
    fallback_key: Mapped[str | None]
    title: Mapped[str]
    artist: Mapped[str | None]
    album: Mapped[str | None]
    duration_seconds: Mapped[int | None]
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"))


Index("external_track", ExternalTrack.track_id)


class PlaylistEntry(Base):
    __tablename__ = "playlist_entries"
    __table_args__ = (CheckConstraint("position > 0"),)

    playlist_id: Mapped[int] = mapped_column(
        ForeignKey("playlists.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    external_track_id: Mapped[int] = mapped_column(ForeignKey("external_tracks.id"))
    # When the platform says it was added (UTC), NULL if unknown.
    added_at: Mapped[str | None]


Index("entry_track", PlaylistEntry.external_track_id)


class SeparateTrack(Base):
    """Pairs confirmed as different recordings. Duplicate candidates skip them."""

    __tablename__ = "separate_tracks"
    __table_args__ = (CheckConstraint("a < b"),)

    a: Mapped[int] = mapped_column(ForeignKey("tracks.id"), primary_key=True)
    b: Mapped[int] = mapped_column(ForeignKey("tracks.id"), primary_key=True)


class TrackMetadata(Base):
    """Distinct from the mutable display fields refreshed by the scanner."""

    __tablename__ = "track_metadata"
    __table_args__ = (
        one_of(
            "kind",
            "song",
            "radio_show",
            "podcast",
            "album_mix",
            "dj_mix",
            "live_set",
            "other",
            "unknown",
        ),
        one_of("locked", 0, 1),
    )

    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(server_default="unknown")
    series: Mapped[str | None]
    reason: Mapped[str]
    canonical_title: Mapped[str | None]
    artist_credit: Mapped[str | None]
    version: Mapped[str | None]
    release_date: Mapped[str | None]
    genre: Mapped[str | None]
    subgenre: Mapped[str | None]
    duration_seconds: Mapped[float | None]
    locked: Mapped[int] = mapped_column(server_default=text("0"))


class TrackIdentifier(Base):
    """File identifiers are evidence, not automatically verified recording identities."""

    __tablename__ = "track_identifiers"

    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"), primary_key=True)
    scheme: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(primary_key=True)


Index("identifiers_value", TrackIdentifier.scheme, TrackIdentifier.value)


class Album(Base):
    __tablename__ = "albums"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_mbid: Mapped[str | None] = mapped_column(unique=True)
    title: Mapped[str]
    artist: Mapped[str]
    kind: Mapped[str | None]
    first_release_date: Mapped[str | None]
    cover_url: Mapped[str | None]
    notes: Mapped[str | None]


class Release(Base):
    __tablename__ = "releases"
    __table_args__ = (CheckConstraint("total_tracks > 0"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    album_id: Mapped[int] = mapped_column(ForeignKey("albums.id"))
    release_mbid: Mapped[str | None] = mapped_column(unique=True)
    title: Mapped[str]
    release_date: Mapped[str | None]
    country: Mapped[str | None]
    label: Mapped[str | None]
    barcode: Mapped[str | None]
    catalog_number: Mapped[str | None]
    format: Mapped[str | None]
    total_tracks: Mapped[int | None]


Index("edition_album", Release.album_id)


class ReleaseTrack(Base):
    __tablename__ = "release_tracks"
    __table_args__ = (one_of("verified", 0, 1),)

    release_id: Mapped[int] = mapped_column(ForeignKey("releases.id"), primary_key=True)
    disc: Mapped[int] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"), primary_key=True)
    number: Mapped[str | None]
    source: Mapped[str]
    confidence: Mapped[str]
    verified: Mapped[int] = mapped_column(server_default=text("0"))


Index("edition_track", ReleaseTrack.track_id)


class Research(Base):
    """Append-only history, with a stable import key for repeat runs."""

    __tablename__ = "research"
    __table_args__ = (
        one_of("outcome", "matched", "review", "unknown", "error", "rejected"),
        one_of("manual", 0, 1),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"))
    batch: Mapped[str]
    cohort: Mapped[str]
    source: Mapped[str]
    outcome: Mapped[str]
    recording_mbid: Mapped[str | None]
    candidates: Mapped[str]
    reason: Mapped[str]
    checked_at: Mapped[str] = mapped_column(server_default=text("CURRENT_TIMESTAMP"))
    manual: Mapped[int] = mapped_column(server_default=text("0"))
    import_key: Mapped[str] = mapped_column(unique=True)


Index("research_track", Research.track_id, Research.manual, Research.id)


class ResourceLink(Base):
    """A link applies to exactly one track or one particular edition."""

    __tablename__ = "resource_links"
    __table_args__ = (
        one_of("kind", "purchase", "free", "stream", "name_your_price"),
        one_of("status", "available", "unavailable", "uncertain", "error", "unchecked"),
        CheckConstraint("(track_id IS NULL) != (release_id IS NULL)"),
        CheckConstraint("status!='available' OR url IS NOT NULL"),
        Index(
            "resource_identity",
            text("ifnull(track_id,-1)"),
            text("ifnull(release_id,-1)"),
            "provider",
            "kind",
            text("ifnull(country,'')"),
            text("ifnull(url,'')"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int | None] = mapped_column(ForeignKey("tracks.id"))
    release_id: Mapped[int | None] = mapped_column(ForeignKey("releases.id"))
    provider: Mapped[str]
    kind: Mapped[str]
    url: Mapped[str | None]
    status: Mapped[str]
    country: Mapped[str | None]
    source: Mapped[str]
    checked_at: Mapped[str]


class OfferDetail(Base):
    """Prices are in the minor unit of the quoted currency, never floats."""

    __tablename__ = "offer_details"
    __table_args__ = (
        one_of("delivery", "digital", "physical"),
        one_of("price_type", "fixed", "minimum", "free", "variable", "unknown"),
        CheckConstraint("typeof(price_minor)='integer' AND price_minor>=0 OR price_minor IS NULL"),
        CheckConstraint("currency GLOB '[A-Z][A-Z][A-Z]'"),
        one_of("confidence", "confirmed", "probable"),
        CheckConstraint(
            "(price_type IN ('fixed','minimum') AND price_minor IS NOT NULL"
            " AND currency IS NOT NULL)"
            " OR (price_type='free' AND price_minor IS 0)"
            " OR (price_type IN ('variable','unknown') AND price_minor IS NULL)"
        ),
    )

    link_id: Mapped[int] = mapped_column(
        ForeignKey("resource_links.id", ondelete="CASCADE"), primary_key=True
    )
    delivery: Mapped[str]
    price_type: Mapped[str]
    price_minor: Mapped[int | None]
    currency: Mapped[str | None]
    confidence: Mapped[str]
    notes: Mapped[str | None]


class OfferFormat(Base):
    __tablename__ = "offer_formats"
    __table_args__ = (
        CheckConstraint("length(trim(format))>0"),
        one_of("lossless", 0, 1),
        CheckConstraint("bit_depth>0"),
        CheckConstraint("sample_rate_hz>0"),
    )

    link_id: Mapped[int] = mapped_column(
        ForeignKey("offer_details.link_id", ondelete="CASCADE"), primary_key=True
    )
    format: Mapped[str] = mapped_column(primary_key=True)
    lossless: Mapped[int | None]
    bit_depth: Mapped[int | None]
    sample_rate_hz: Mapped[int | None]


class OfferTrack(Base):
    """Only explicitly checked recordings inherit an album offer."""

    __tablename__ = "offer_tracks"

    link_id: Mapped[int] = mapped_column(
        ForeignKey("offer_details.link_id", ondelete="CASCADE"), primary_key=True
    )
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"), primary_key=True)


class OfferCheck(Base):
    __tablename__ = "offer_checks"
    __table_args__ = (
        one_of("outcome", "found", "no_match", "review", "error", "rejected"),
        CheckConstraint("(track_id IS NULL) != (release_id IS NULL)"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int | None] = mapped_column(ForeignKey("tracks.id"))
    release_id: Mapped[int | None] = mapped_column(ForeignKey("releases.id"))
    provider: Mapped[str]
    country: Mapped[str | None]
    outcome: Mapped[str]
    source: Mapped[str]
    reason: Mapped[str]
    checked_at: Mapped[str]
    batch: Mapped[str]
    import_key: Mapped[str] = mapped_column(unique=True)


Index("checks_track", OfferCheck.track_id, OfferCheck.provider)
Index("checks_release", OfferCheck.release_id, OfferCheck.provider)


class Procurement(Base):
    """Prioritized shopping list, edited in the web UI: one track or one album per entry."""

    __tablename__ = "procurement"
    __table_args__ = (CheckConstraint("(track_id IS NULL) <> (album_id IS NULL)"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int | None] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"))
    album_id: Mapped[int | None] = mapped_column(ForeignKey("albums.id", ondelete="CASCADE"))
    position: Mapped[int]
    added_at: Mapped[str] = mapped_column(
        server_default=text("(strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))")
    )


Index(
    "procurement_track",
    Procurement.track_id,
    unique=True,
    sqlite_where=text("track_id IS NOT NULL"),
)
Index(
    "procurement_album",
    Procurement.album_id,
    unique=True,
    sqlite_where=text("album_id IS NOT NULL"),
)


class SyncState(Base):
    """Outcome of the last sync, in a single row."""

    __tablename__ = "sync_state"
    __table_args__ = (CheckConstraint("id=1"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    attempted_at: Mapped[str]
    # The last sync that covered files and playlists.
    succeeded_at: Mapped[str | None]
    error: Mapped[str | None]


class SyncIssue(Base):
    """What the sync left for a person to decide. The playlist is the server's, not a row here."""

    __tablename__ = "sync_issues"
    __table_args__ = (one_of("kind", "unknown_file", "lost_on_server"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    playlist_id: Mapped[str]
    playlist: Mapped[str]
    title: Mapped[str]
    track_id: Mapped[int | None] = mapped_column(ForeignKey("tracks.id", ondelete="SET NULL"))
    path: Mapped[str | None]
    since: Mapped[str]


class Play(Base):
    """One time a track was played. Kept even if the server forgets it."""

    __tablename__ = "plays"

    track_id: Mapped[int] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True
    )
    played_at: Mapped[str] = mapped_column(primary_key=True)


class TrackFeedback(Base):
    """Favorite and rating from the server, only for tracks that have one."""

    __tablename__ = "track_feedback"
    __table_args__ = (
        one_of("favorite", 0, 1),
        CheckConstraint("rating BETWEEN 1 AND 5"),
    )

    track_id: Mapped[int] = mapped_column(
        ForeignKey("tracks.id", ondelete="CASCADE"), primary_key=True
    )
    # The server's song it was given to.
    song_id: Mapped[str]
    favorite: Mapped[int]
    favorited_at: Mapped[str | None]
    rating: Mapped[int | None]


# Views are created by the migrations. Their own metadata keeps them out of table comparisons.
views = MetaData()

# One representative file per track. Historical paths and files remain queryable.
library = Table(
    "library",
    views,
    Column("id", Integer),
    Column("notes", Text),
    Column("title", Text),
    Column("artist", Text),
    Column("album", Text),
    Column("present", Integer),
    Column("path", Text),
    Column("sha256", Text),
    Column("original", Text),
    Column("source", Text),
    Column("purchased_on", Text),
    Column("album_artist", Text),
    Column("track_number", Text),
    Column("disc_number", Text),
    Column("date", Text),
    Column("genre", Text),
    Column("recording_mbid", Text),
    Column("codec", Text),
    Column("duration_seconds", REAL),
    Column("size_bytes", Integer),
    Column("bitrate_bps", Integer),
    Column("sample_rate_hz", Integer),
    Column("channels", Integer),
    Column("bit_depth", Integer),
    Column("lossless", Integer),
    Column("is_video", Integer),
    Column("has_cover", Integer),
    Column("missing_tags", Text),
    Column("error", Text),
)

album_hints = Table(
    "album_hints",
    views,
    Column("track_id", Integer),
    Column("album", Text),
    Column("source", Text),
)
