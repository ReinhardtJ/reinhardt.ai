"""Offline catalog enrichment. No network calls, tag writes or track creation."""

import json
import re
from collections import defaultdict
from uuid import UUID


def classify(title, artist, duration, playlists):
    title = (title or "").casefold()
    for name in sorted(playlists):
        if "weekly radio show" in name.casefold():
            return (
                "radio_show",
                re.split(r"\s+[-–]\s+weekly radio show", name, flags=re.IGNORECASE)[0],
                "Playlist einer Radioserie",
            )
    for pattern, kind in [
        (r"\bpodcast\b", "podcast"),
        (r"\blive (?:set|@|at )", "live_set"),
        (r"\b(?:full album|album mix)\b", "album_mix"),
        (r"\bdj (?:mix|set)\b", "dj_mix"),
    ]:
        if re.search(pattern, title):
            return kind, None, "Titelmerkmal"
    if duration and duration > 1200 and re.search(r"\bmix\b", title):
        return "dj_mix", None, "Langer Mix laut Titel"
    if not title or not artist or not duration or duration > 1200:
        return "unknown", None, "Langform oder fehlende Angaben"
    return "song", None, "Vermutung aus Titel, Interpret und Laufzeit"


def evidence(db):
    for track, digest, mbid in db.execute(
        "SELECT track_id,sha256,recording_mbid FROM files WHERE recording_mbid IS NOT NULL"
    ):
        try:
            yield track, "recording", str(UUID(mbid)), digest
        except ValueError:
            continue
    for track, digest, name, raw in db.execute("""
        SELECT track_id,sha256,name,value_json FROM tags JOIN files USING(sha256)
        WHERE lower(name) LIKE '%musicbrainz%' OR lower(name) LIKE '%barcode%'
        OR lower(name) LIKE '%isrc%' OR lower(name)='tsrc' """):
        field = name.casefold().split(":")[-1].replace(" ", "").replace("_", "")
        scheme = {
            "tsrc": "isrc",
            "isrc": "isrc",
            "barcode": "barcode",
            "musicbrainzalbumid": "release",
            "musicbrainzreleasegroupid": "group",
            "musicbrainzreleasetrackid": "release_track",
        }.get(field)
        if not scheme:
            continue
        values = json.loads(raw)
        for value in values if isinstance(values, list) else [values]:
            if not isinstance(value, str):
                continue
            if scheme == "isrc":
                value = value.upper().replace("-", "").strip()
                if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", value):
                    continue
            elif scheme == "barcode":
                if not value.isdigit():
                    continue
            else:
                try:
                    value = str(UUID(value))
                except ValueError:
                    continue
            yield track, scheme, value, digest


def prepare(db):
    playlists = defaultdict(set)
    for track, name in db.execute("""SELECT e.track_id,p.name FROM external_tracks e
        JOIN playlist_entries pe ON pe.external_track_id=e.id JOIN playlists p ON p.id=pe.playlist_id"""):
        playlists[track].add(name)
    for track, title, artist, duration in db.execute("""SELECT l.id,l.title,l.artist,
        coalesce(l.duration_seconds,max(e.duration_seconds)) FROM library l
        LEFT JOIN external_tracks e ON e.track_id=l.id GROUP BY l.id"""):
        db.execute(
            """INSERT INTO track_metadata(track_id,kind,series,reason)
           VALUES(?,?,?,?) ON CONFLICT(track_id) DO UPDATE SET kind=excluded.kind,
           series=excluded.series,reason=excluded.reason WHERE locked=0 AND
           (kind,series,reason) IS NOT (excluded.kind,excluded.series,excluded.reason)""",
            (track, *classify(title, artist, duration, playlists[track])),
        )
    db.executemany("INSERT OR IGNORE INTO track_identifiers VALUES (?,?,?,?)", evidence(db))


def move_research(db, keep, drop):
    # Reject conflicting confirmed identities before modifying either track.
    identities = db.execute(
        """SELECT DISTINCT recording_mbid FROM research
        WHERE track_id IN (?,?) AND outcome='matched' AND recording_mbid IS NOT NULL""",
        (keep, drop),
    ).fetchall()
    if len(identities) > 1:
        raise ValueError("Conflicting recording identities")
    meta = db.execute(
        """SELECT track_id,locked,canonical_title FROM track_metadata
        WHERE track_id IN (?,?) ORDER BY locked DESC,canonical_title IS NOT NULL DESC, track_id=? DESC""",
        (keep, drop, keep),
    ).fetchall()
    if len(meta) == 2:
        if meta[1]["locked"]:
            raise ValueError("Resolve locked metadata before merging")
        db.execute("DELETE FROM track_metadata WHERE track_id=?", (meta[1]["track_id"],))
    db.execute("UPDATE track_metadata SET track_id=? WHERE track_id=?", (keep, drop))
    db.execute("UPDATE research SET track_id=? WHERE track_id=?", (keep, drop))
    tables = ["track_identifiers", "release_tracks", "resource_links"]
    if db.execute("PRAGMA user_version").fetchone()[0] >= 5:
        tables.extend(["offer_checks", "offer_tracks"])
    for table in tables:
        if table == "release_tracks":
            db.execute(
                """UPDATE release_tracks AS k SET verified=1 WHERE k.track_id=? AND EXISTS
                (SELECT 1 FROM release_tracks d WHERE d.track_id=? AND d.verified AND
                (k.release_id,k.disc,k.position)=(d.release_id,d.disc,d.position))""",
                (keep, drop),
            )
        db.execute(f"UPDATE OR IGNORE {table} SET track_id=? WHERE track_id=?", (keep, drop))
        db.execute(f"DELETE FROM {table} WHERE track_id=?", (drop,))


def edition(db, track_id, item, source):
    group = str(UUID(item["group_mbid"]))
    release = str(UUID(item["release_mbid"]))
    db.execute(
        """INSERT INTO albums(group_mbid,title,artist,kind,first_release_date)
      VALUES(?,?,?,?,?) ON CONFLICT(group_mbid) DO NOTHING""",
        (group, item["album"], item["artist"], item.get("kind"), item.get("first_date")),
    )
    album_id = db.execute("SELECT id FROM albums WHERE group_mbid=?", (group,)).fetchone()[0]
    db.execute(
        """INSERT INTO releases(album_id,release_mbid,title,release_date,country,
      label,barcode,catalog_number,format,total_tracks) VALUES(?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(release_mbid) DO NOTHING""",
        (
            album_id,
            release,
            item["title"],
            item.get("date"),
            item.get("country"),
            item.get("label"),
            item.get("barcode"),
            item.get("catalog_number"),
            item.get("format"),
            item.get("total"),
        ),
    )
    row = db.execute("SELECT id,album_id FROM releases WHERE release_mbid=?", (release,)).fetchone()
    if row["album_id"] != album_id:
        raise ValueError("Conflicting release group")
    db.execute(
        """INSERT INTO release_tracks(release_id,track_id,disc,position,number,source,confidence)
      VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
        (row["id"], track_id, item["disc"], item["position"], item.get("number"), source, "high"),
    )


def apply_research(db, snapshot):
    """Import reviewed decisions, never unfiltered search results. Caller owns transaction."""
    prepare(db)
    apply_decisions(db, snapshot)


def apply_decisions(db, snapshot):
    """Apply decisions for already classified tracks without refreshing unrelated rows."""
    import hashlib

    batch = snapshot["batch"]
    seen = set()
    for entry in snapshot["entries"]:
        track = entry["id"]
        if track in seen:
            raise ValueError("Repeated track")
        seen.add(track)
        manual = entry.get("manual", False)
        if not isinstance(manual, bool):
            raise TypeError("Expected manual as boolean")
        actual = db.execute("SELECT title,artist FROM tracks WHERE id=?", (track,)).fetchone()
        if not actual or tuple(actual) != (entry["title"], entry["artist"]):
            raise ValueError(f"Stale track {track}")
        key = hashlib.sha256(json.dumps([batch, entry], sort_keys=True).encode()).hexdigest()
        if db.execute("SELECT 1 FROM research WHERE import_key=?", (key,)).fetchone():
            continue
        if db.execute(
            """SELECT 1 FROM research WHERE track_id=? AND (manual OR outcome='matched')
            UNION ALL SELECT 1 FROM track_metadata WHERE track_id=? AND locked""",
            (track, track),
        ).fetchone():
            raise ValueError(f"Review existing decision for {track}")
        matched = entry["outcome"] == "matched"
        mbid = str(UUID(entry["recording_mbid"])) if matched else None
        if not matched and (entry.get("editions") or entry.get("links")):
            raise ValueError("Unresolved track cannot have confirmed editions or links")
        source = entry["source"]
        db.execute(
            """INSERT INTO research(track_id,batch,cohort,source,outcome,recording_mbid,
            candidates,reason,manual,import_key) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                track,
                batch,
                entry["cohort"],
                source,
                entry["outcome"],
                mbid,
                json.dumps(entry["candidates"], ensure_ascii=False),
                entry["reason"],
                int(manual),
                key,
            ),
        )
        if not matched:
            continue
        db.execute(
            """UPDATE track_metadata SET canonical_title=?,artist_credit=?,duration_seconds=?,
            release_date=?,version=? WHERE track_id=? AND NOT locked""",
            (
                entry["canonical_title"],
                entry["artist_credit"],
                entry.get("seconds"),
                entry.get("first_date"),
                entry.get("version"),
                track,
            ),
        )
        db.execute(
            "INSERT OR IGNORE INTO track_identifiers VALUES (?,?,?,?)",
            (track, "recording", mbid, source),
        )
        for isrc in entry.get("isrcs", []):
            db.execute(
                "INSERT OR IGNORE INTO track_identifiers VALUES (?,?,?,?)",
                (track, "isrc", isrc, source),
            )
        for item in entry["editions"]:
            edition(db, track, item, source)
        for link in entry.get("links", []):
            rid = None
            if link.get("release_mbid"):
                row = db.execute(
                    """SELECT r.id FROM releases r JOIN release_tracks rt ON rt.release_id=r.id
                    WHERE r.release_mbid=? AND rt.track_id=?""",
                    (link["release_mbid"], track),
                ).fetchone()
                if not row:
                    raise ValueError("Offer for unrelated release")
                rid = row[0]
            if not link["url"].startswith("https://"):
                raise ValueError("Expected HTTPS link")
            db.execute(
                """INSERT INTO resource_links(track_id,release_id,provider,kind,url,status,
                country,source,checked_at) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                (
                    None if rid else track,
                    rid,
                    link["provider"],
                    link["kind"],
                    link["url"],
                    link["status"],
                    link.get("country"),
                    link["source"],
                    link["checked_at"],
                ),
            )


def report(db):
    result = {}
    for table in (
        "track_metadata",
        "track_identifiers",
        "research",
        "albums",
        "releases",
        "release_tracks",
        "resource_links",
    ):
        result[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    result["outcomes"] = dict(db.execute("SELECT outcome,count(*) FROM research GROUP BY outcome"))
    return result


def content_kind(kind, title, locked=False):
    """Group detailed source classifications by the number of songs in the audio."""
    if kind in {"radio_show", "dj_mix", "album_mix", "live_set"}:
        return "mix"
    if not locked and kind in {"song", "unknown"}:
        title = (title or "").casefold()
        if re.search(r"\b(?:mash[ -]?up|mega[ -]?mix|mini[ -]?mix|medley)\b", title):
            return "mix"
        if re.search(r"^(?:top \d+ \||best of .+ music\b|\d+ hours? of .+ music\b)", title):
            return "mix"
    return "song" if kind == "song" else None


def collection(db):
    """Assemble related records once per read transaction. Support pre-migration readers."""
    if db.execute("PRAGMA user_version").fetchone()[0] < 4:
        return {"albums": [], "research": {}, "kinds": {}, "isrcs": {}}
    outcomes = {}
    for row in db.execute("""SELECT r.*,m.canonical_title,m.artist_credit,m.version
        FROM research r JOIN track_metadata m USING(track_id) ORDER BY manual, outcome='matched', r.id"""):
        item = dict(row)
        item["candidates"] = json.loads(item["candidates"])
        item["links"] = []
        outcomes[row["track_id"]] = item
    albums = {
        r["id"]: dict(r, editions=[])
        for r in db.execute("SELECT * FROM albums ORDER BY title COLLATE NOCASE")
    }
    editions = {}
    for row in db.execute("SELECT * FROM releases ORDER BY release_date,country,id"):
        edition = dict(row, tracks=[], links=[])
        editions[row["id"]] = edition
        albums[row["album_id"]]["editions"].append(edition)
    for row in db.execute("SELECT * FROM release_tracks ORDER BY disc,position,track_id"):
        editions[row["release_id"]]["tracks"].append(dict(row))
    details, checks = {}, {}
    if db.execute("PRAGMA user_version").fetchone()[0] >= 5:
        from .offers import read_offers

        details, checks = read_offers(db)
    unassigned = defaultdict(list)
    for row in db.execute("SELECT * FROM resource_links ORDER BY provider"):
        target = editions.get(row["release_id"]) or outcomes.get(row["track_id"])
        link = dict(row)
        if row["id"] in details:
            link["offer"] = details[row["id"]]
        if target:
            target["links"].append(link)
        elif row["track_id"] is not None:
            unassigned[row["track_id"]].append(link)
    conflicts = defaultdict(list)
    for row in db.execute("""SELECT track_id,min(album) AS album FROM album_hints
            WHERE track_id IN (SELECT track_id FROM album_hints
                GROUP BY track_id HAVING count(DISTINCT lower(trim(album)))>1)
            GROUP BY track_id,lower(trim(album)) ORDER BY track_id,album"""):
        conflicts[row["track_id"]].append(row["album"])
    isrcs = defaultdict(list)
    for track, value in db.execute(
        "SELECT DISTINCT track_id,value FROM track_identifiers WHERE scheme='isrc' ORDER BY track_id,value"
    ):
        isrcs[track].append(value)
    return {
        "offer_checks": checks,
        "unassigned_links": dict(unassigned),
        "isrcs": dict(isrcs),
        "hints": dict(conflicts),
        "albums": list(albums.values()),
        "research": outcomes,
        "kinds": {
            track: content_kind(kind, title, locked)
            for track, kind, title, locked in db.execute(
                "SELECT m.track_id,m.kind,t.title,m.locked FROM track_metadata m JOIN tracks t ON t.id=m.track_id"
            )
        },
    }
