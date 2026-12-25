"""Schema of the hand-written migrations up to version 6.

Every statement skips objects that exist, so this creates a new catalog and also completes
databases from schema versions 1 to 6 (PRAGMA user_version), which had no Alembic revision.
Frozen: change the schema in a new revision, never here.
"""

from alembic import op

revision = "0001"
down_revision = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id INTEGER PRIMARY KEY,
    title TEXT,
    artist TEXT,
    album TEXT,
    notes TEXT
);

-- A file is a distinct byte sequence. Provenance is specific to that version.
CREATE TABLE IF NOT EXISTS files (
    sha256 TEXT PRIMARY KEY NOT NULL,
    track_id INTEGER NOT NULL REFERENCES tracks(id),
    size_bytes INTEGER NOT NULL,
    original TEXT NOT NULL DEFAULT 'unknown' CHECK (original IN ('yes','no','unknown')),
    source TEXT,
    purchased_on TEXT,
    title TEXT,
    artist TEXT,
    album TEXT,
    album_artist TEXT,
    track_number TEXT,
    disc_number TEXT,
    date TEXT,
    genre TEXT,
    recording_mbid TEXT,
    codec TEXT,
    duration_seconds REAL,
    bitrate_bps INTEGER,
    sample_rate_hz INTEGER,
    channels INTEGER,
    bit_depth INTEGER,
    lossless INTEGER,
    is_video INTEGER,
    has_cover INTEGER,
    missing_tags TEXT NOT NULL,
    error TEXT
);
CREATE INDEX IF NOT EXISTS files_track ON files(track_id);

CREATE TABLE IF NOT EXISTS paths (
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL REFERENCES files(sha256),
    mtime_ns INTEGER NOT NULL,
    ctime_ns INTEGER NOT NULL,
    present INTEGER NOT NULL CHECK (present IN (0,1)),
    PRIMARY KEY (path, sha256)
);
CREATE UNIQUE INDEX IF NOT EXISTS live_path ON paths(path) WHERE present = 1;
CREATE INDEX IF NOT EXISTS paths_file ON paths(sha256);

CREATE TABLE IF NOT EXISTS tags (
    sha256 TEXT NOT NULL REFERENCES files(sha256),
    name TEXT NOT NULL,
    value_json TEXT NOT NULL,
    PRIMARY KEY (sha256, name)
);

-- One representative file per track. Historical paths and files remain queryable.
CREATE VIEW IF NOT EXISTS library AS
WITH ranked AS (
    SELECT t.id, t.notes, t.title, t.artist, t.album,
           coalesce(p.present, 0) AS present, p.path, f.sha256,
           f.original, f.source, f.purchased_on, f.album_artist, f.track_number,
           f.disc_number, f.date, f.genre, f.recording_mbid, f.codec, f.duration_seconds,
           f.size_bytes, f.bitrate_bps, f.sample_rate_hz, f.channels, f.bit_depth,
           f.lossless, f.is_video, f.has_cover, f.missing_tags, f.error,
           row_number() OVER (
               PARTITION BY t.id
               ORDER BY p.present DESC, (f.original = 'yes') DESC, f.rowid DESC, p.path
           ) AS position
    FROM tracks t
    LEFT JOIN files f ON f.track_id = t.id
    LEFT JOIN paths p ON p.sha256 = f.sha256
)
SELECT * FROM ranked WHERE position = 1;

CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY,
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    UNIQUE(platform, external_id)
);

CREATE TABLE IF NOT EXISTS external_tracks (
    id INTEGER PRIMARY KEY,
    platform TEXT NOT NULL,
    external_id TEXT,
    url TEXT,
    fallback_key TEXT,
    title TEXT NOT NULL,
    artist TEXT,
    album TEXT,
    duration_seconds INTEGER CHECK(duration_seconds >= 0),
    track_id INTEGER NOT NULL REFERENCES tracks(id),
    CHECK ((external_id IS NULL) != (fallback_key IS NULL)),
    UNIQUE(platform, external_id),
    UNIQUE(platform, fallback_key)
);
CREATE INDEX IF NOT EXISTS external_track ON external_tracks(track_id);

CREATE TABLE IF NOT EXISTS playlist_entries (
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK(position > 0),
    external_track_id INTEGER NOT NULL REFERENCES external_tracks(id),
    PRIMARY KEY(playlist_id, position)
);
CREATE INDEX IF NOT EXISTS entry_track ON playlist_entries(external_track_id);

-- Pairs confirmed as different recordings. Duplicate candidates skip them.
CREATE TABLE IF NOT EXISTS separate_tracks (
    a INTEGER NOT NULL REFERENCES tracks(id),
    b INTEGER NOT NULL REFERENCES tracks(id),
    PRIMARY KEY (a, b),
    CHECK (a < b)
);

-- Distinct from the mutable display fields refreshed by the scanner.
CREATE TABLE IF NOT EXISTS track_metadata (
    track_id INTEGER PRIMARY KEY REFERENCES tracks(id),
    kind TEXT NOT NULL DEFAULT 'unknown' CHECK(kind IN
      ('song','radio_show','podcast','album_mix','dj_mix','live_set','other','unknown')),
    series TEXT,
    reason TEXT NOT NULL,
    canonical_title TEXT,
    artist_credit TEXT,
    version TEXT,
    release_date TEXT,
    genre TEXT,
    subgenre TEXT,
    duration_seconds REAL,
    locked INTEGER NOT NULL DEFAULT 0 CHECK(locked IN (0,1))
);

-- File identifiers are evidence, not automatically verified recording identities.
CREATE TABLE IF NOT EXISTS track_identifiers (
    track_id INTEGER NOT NULL REFERENCES tracks(id),
    scheme TEXT NOT NULL,
    value TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (track_id, scheme, value, source)
);
CREATE INDEX IF NOT EXISTS identifiers_value ON track_identifiers(scheme,value);

CREATE TABLE IF NOT EXISTS albums (
    id INTEGER PRIMARY KEY,
    group_mbid TEXT UNIQUE,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    kind TEXT,
    first_release_date TEXT,
    cover_url TEXT,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS releases (
    id INTEGER PRIMARY KEY,
    album_id INTEGER NOT NULL REFERENCES albums(id),
    release_mbid TEXT UNIQUE,
    title TEXT NOT NULL,
    release_date TEXT,
    country TEXT,
    label TEXT,
    barcode TEXT,
    catalog_number TEXT,
    format TEXT,
    total_tracks INTEGER CHECK(total_tracks>0)
);
CREATE INDEX IF NOT EXISTS edition_album ON releases(album_id);
CREATE TABLE IF NOT EXISTS release_tracks (
    release_id INTEGER NOT NULL REFERENCES releases(id),
    track_id INTEGER NOT NULL REFERENCES tracks(id),
    disc INTEGER NOT NULL,
    position INTEGER NOT NULL,
    number TEXT,
    source TEXT NOT NULL,
    confidence TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0,1)),
    PRIMARY KEY(release_id,disc,position,track_id)
);
CREATE INDEX IF NOT EXISTS edition_track ON release_tracks(track_id);

-- Append-only history, with a stable import key for repeat runs.
CREATE TABLE IF NOT EXISTS research (
    id INTEGER PRIMARY KEY,
    track_id INTEGER NOT NULL REFERENCES tracks(id),
    batch TEXT NOT NULL,
    cohort TEXT NOT NULL,
    source TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('matched','review','unknown','error','rejected')),
    recording_mbid TEXT,
    candidates TEXT NOT NULL,
    reason TEXT NOT NULL,
    checked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    manual INTEGER NOT NULL DEFAULT 0 CHECK(manual IN (0,1)),
    import_key TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS research_track ON research(track_id,manual,id);

-- A link applies to exactly one track or one particular edition.
CREATE TABLE IF NOT EXISTS resource_links (
    id INTEGER PRIMARY KEY,
    track_id INTEGER REFERENCES tracks(id),
    release_id INTEGER REFERENCES releases(id),
    provider TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('purchase','free','stream','name_your_price')),
    url TEXT,
    status TEXT NOT NULL CHECK(status IN ('available','unavailable','uncertain','error','unchecked')),
    country TEXT,
    source TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    CHECK((track_id IS NULL) != (release_id IS NULL)),
    CHECK(status!='available' OR url IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS resource_identity ON resource_links(
    ifnull(track_id,-1),ifnull(release_id,-1),provider,kind,ifnull(country,''),ifnull(url,'')
);
CREATE VIEW IF NOT EXISTS album_hints AS
    SELECT id AS track_id, album, 'index' AS source FROM tracks WHERE length(trim(album))>0
    UNION ALL SELECT track_id,album,platform FROM external_tracks WHERE length(trim(album))>0
    UNION ALL SELECT track_id,album,sha256 FROM files WHERE length(trim(album))>0;

-- Prices are in the minor unit of the quoted currency, never floats.
CREATE TABLE IF NOT EXISTS offer_details (
    link_id INTEGER PRIMARY KEY REFERENCES resource_links(id) ON DELETE CASCADE,
    delivery TEXT NOT NULL CHECK(delivery IN ('digital','physical')),
    price_type TEXT NOT NULL CHECK(price_type IN ('fixed','minimum','free','variable','unknown')),
    price_minor INTEGER CHECK(typeof(price_minor)='integer' AND price_minor>=0 OR price_minor IS NULL),
    currency TEXT CHECK(currency GLOB '[A-Z][A-Z][A-Z]'),
    confidence TEXT NOT NULL CHECK(confidence IN ('confirmed','probable')),
    notes TEXT,
    CHECK((price_type IN ('fixed','minimum') AND price_minor IS NOT NULL AND currency IS NOT NULL)
       OR (price_type='free' AND price_minor IS 0)
       OR (price_type IN ('variable','unknown') AND price_minor IS NULL))
);
CREATE TABLE IF NOT EXISTS offer_formats (
    link_id INTEGER NOT NULL REFERENCES offer_details(link_id) ON DELETE CASCADE,
    format TEXT NOT NULL CHECK(length(trim(format))>0),
    lossless INTEGER CHECK(lossless IN (0,1)),
    bit_depth INTEGER CHECK(bit_depth>0),
    sample_rate_hz INTEGER CHECK(sample_rate_hz>0),
    PRIMARY KEY(link_id,format)
);
-- Only explicitly checked recordings inherit an album offer.
CREATE TABLE IF NOT EXISTS offer_tracks (
    link_id INTEGER NOT NULL REFERENCES offer_details(link_id) ON DELETE CASCADE,
    track_id INTEGER NOT NULL REFERENCES tracks(id),
    PRIMARY KEY(link_id,track_id)
);
CREATE TABLE IF NOT EXISTS offer_checks (
    id INTEGER PRIMARY KEY,
    track_id INTEGER REFERENCES tracks(id),
    release_id INTEGER REFERENCES releases(id),
    provider TEXT NOT NULL,
    country TEXT,
    outcome TEXT NOT NULL CHECK(outcome IN ('found','no_match','review','error','rejected')),
    source TEXT NOT NULL,
    reason TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    batch TEXT NOT NULL,
    import_key TEXT NOT NULL UNIQUE,
    CHECK((track_id IS NULL) != (release_id IS NULL))
);
CREATE INDEX IF NOT EXISTS checks_track ON offer_checks(track_id,provider);
CREATE INDEX IF NOT EXISTS checks_release ON offer_checks(release_id,provider);
-- Prioritized shopping list, edited in the web UI: one track or one album per entry.
CREATE TABLE IF NOT EXISTS procurement (
    id INTEGER PRIMARY KEY,
    track_id INTEGER REFERENCES tracks(id) ON DELETE CASCADE,
    album_id INTEGER REFERENCES albums(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    added_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK ((track_id IS NULL) <> (album_id IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS procurement_track ON procurement(track_id) WHERE track_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS procurement_album ON procurement(album_id) WHERE album_id IS NOT NULL;
"""


def upgrade():
    connection = op.get_bind()
    for statement in SCHEMA.split(";\n"):
        if statement.strip():
            connection.exec_driver_sql(statement)


def downgrade():
    raise NotImplementedError("Restore a backup instead")
