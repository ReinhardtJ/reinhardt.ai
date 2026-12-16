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

PRAGMA user_version = 3;
