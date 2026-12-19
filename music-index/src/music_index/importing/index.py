"""Catalog writes for a single prepared batch. The caller owns the transaction."""

from datetime import date
from urllib.parse import urlsplit

from .. import catalog, enrichment, offers, scanner
from ..text import folded


def _one(rows, what):
    rows = list(rows)
    if len(rows) > 1:
        raise ValueError(f"Ambiguous {what}. Review existing editions first.")
    return rows[0][0] if rows else None


def _album(db, a):
    group = a.release["release-group"] if a.release else {}
    gid = group.get("id")
    if gid:
        row = db.execute("SELECT id FROM albums WHERE group_mbid=?", (gid,)).fetchone()
        if row:
            return row[0]
    existing = _one(
        db.execute(
            """SELECT id FROM albums WHERE fold(title)=? AND fold(artist)=?
                              AND (group_mbid IS NULL OR ? IS NULL)""",
            (folded(a.title), folded(a.artist), gid),
        ),
        "album",
    )
    if existing is not None:
        if gid:
            db.execute(
                "UPDATE albums SET group_mbid=? WHERE id=? AND group_mbid IS NULL", (gid, existing)
            )
        return existing
    return db.execute(
        """INSERT INTO albums(group_mbid,title,artist,kind,first_release_date)
                         VALUES(?,?,?,?,?)""",
        (
            gid,
            a.title,
            a.artist,
            group.get("primary-type") or "Album",
            group.get("first-release-date") or a.tracks[0].tags["date"],
        ),
    ).lastrowid


def _store_link(db, aid, album):
    if album.provider != "iTunes Store" or not album.url:
        return None
    store_id = album.url.rsplit("/", 1)[-1]
    matches = []
    for row in db.execute(
        """SELECT l.release_id,l.id,l.url FROM resource_links l
           JOIN releases r ON r.id=l.release_id JOIN offer_details o ON o.link_id=l.id
           WHERE r.album_id=? AND l.provider=? AND l.kind='purchase'""",
        (aid, album.provider),
    ):
        parsed = urlsplit(row[2])
        if parsed.hostname == "music.apple.com" and parsed.path.rstrip("/").endswith(
            "/" + store_id
        ):
            matches.append(row)
    if len(matches) > 1:
        raise ValueError("Ambiguous store release")
    return matches[0] if matches else None


def _edition(db, aid, a, stream=False, store=None):
    r = a.streaming if stream else (a.release or {})
    mid = None if stream else r.get("id")
    code = r.get("barcode") or None
    existing = store[0] if store else None
    if mid and not existing:
        existing = _one(
            db.execute("SELECT id FROM releases WHERE album_id=? AND release_mbid=?", (aid, mid)),
            "release ID",
        )
    if not existing and code:
        existing = _one(
            db.execute("SELECT id FROM releases WHERE album_id=? AND barcode=?", (aid, code)),
            "barcode",
        )
    if not existing and not stream:
        existing = _one(
            db.execute(
                """SELECT DISTINCT r.id FROM releases r JOIN resource_links l
            ON l.release_id=r.id WHERE r.album_id=? AND l.provider=? AND l.url=?
            AND (r.release_mbid IS NULL OR ? IS NULL)""",
                (aid, a.provider, a.url, mid),
            ),
            "purchase link",
        )
    if not existing and not stream and a.loose and not mid:
        existing = _one(
            db.execute(
                "SELECT id FROM releases WHERE album_id=? AND format='Digital Media' AND title=?",
                (aid, a.title),
            ),
            "digital release",
        )
    if not existing and not stream:
        existing = _one(
            db.execute(
                """SELECT id FROM releases WHERE album_id=? AND release_mbid IS NULL
           AND barcode IS NULL AND format='Digital Media' AND (total_tracks IS NULL OR total_tracks=?) AND title=?""",
                (aid, a.total_tracks, a.title),
            ),
            "digital release",
        )
    if existing:
        row = db.execute(
            "SELECT total_tracks,release_mbid FROM releases WHERE id=?", (existing,)
        ).fetchone()
        if (row[0] and a.total_tracks and row[0] != a.total_tracks) or (
            mid and row[1] and mid != row[1]
        ):
            raise ValueError("Existing edition differs from the import")
        if mid and not row[1]:
            db.execute("UPDATE releases SET release_mbid=? WHERE id=?", (mid, existing))
        if row[0] and any(t.position > row[0] for t in a.tracks):
            raise ValueError("Track position outside the existing edition")
        if mid:
            db.execute(
                "UPDATE releases SET barcode=coalesce(barcode,?), total_tracks=coalesce(total_tracks,?) WHERE id=?",
                (code, a.total_tracks, existing),
            )
        return existing
    label = next(iter(r.get("label-info", [])), {})
    return db.execute(
        """INSERT INTO releases(album_id,release_mbid,title,release_date,country,label,
       barcode,catalog_number,format,total_tracks) VALUES(?,?,?,?,?,?,?,?,'Digital Media',?)""",
        (
            aid,
            mid,
            a.title,
            r.get("date") or a.tracks[0].tags["date"],
            r.get("country"),
            (label.get("label") or {}).get("name"),
            code,
            label.get("catalog-number"),
            a.total_tracks,
        ),
    ).lastrowid


def _associate(db, rid, tid, t, source):
    known = {
        r[0]
        for r in db.execute(
            """SELECT track_id FROM release_tracks WHERE release_id=?
        AND disc=? AND position=?""",
            (rid, t.disc, t.position),
        )
    }
    if known and known != {tid}:
        raise ValueError(f"Conflicting track at position {t.disc}.{t.position} on release {rid}")
    db.execute(
        """INSERT INTO release_tracks(release_id,track_id,disc,position,number,source,confidence,verified)
        VALUES(?,?,?,?,?,?,'high',1) ON CONFLICT DO NOTHING""",
        (rid, tid, t.disc, t.position, str(t.position), source),
    )


def _stream(db, tid, rid, kind, key):
    if db.execute(
        """SELECT 1 FROM resource_links WHERE track_id IS ? AND release_id IS ?
                    AND provider='TIDAL' AND kind='stream'""",
        (tid, rid),
    ).fetchone():
        return
    db.execute(
        """INSERT INTO resource_links(track_id,release_id,provider,kind,url,status,country,source,checked_at)
        VALUES(?,?,'TIDAL','stream',?,'available','DE','TIDAL API',?)""",
        (tid, rid, f"https://tidal.com/{kind}/{key}", date.today().isoformat()),
    )


def _metadata(db, tid, t):
    tags = t.tags
    kind, series, reason = enrichment.classify(
        tags["title"], tags["artist"], tags["duration_seconds"], []
    )
    db.execute(
        """INSERT INTO track_metadata(track_id,kind,series,reason,genre,duration_seconds)
       VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
        (tid, kind, series, reason, tags["genre"], tags["duration_seconds"]),
    )
    if (
        not t.recording
        or db.execute(
            """SELECT 1 FROM research WHERE track_id=? AND (manual OR outcome='matched')
       UNION ALL SELECT 1 FROM track_metadata WHERE track_id=? AND locked""",
            (tid, tid),
        ).fetchone()
    ):
        return
    row = t.recording
    rec = row["recording"]
    title, artist = db.execute("SELECT title,artist FROM tracks WHERE id=?", (tid,)).fetchone()
    decision = {
        "id": tid,
        "title": title,
        "artist": artist,
        "canonical_title": row["title"],
        "cohort": "Import",
        "artist_credit": "".join(a["name"] + a["joinphrase"] for a in row["artist-credit"]),
        "seconds": tags["duration_seconds"],
        "first_date": rec.get("first-release-date"),
        "source": "MusicBrainz",
        "reason": "Offizielle Ausgabe anhand von Quelle, Titel, Position und Laufzeit zugeordnet.",
        "outcome": "matched",
        "recording_mbid": rec["id"],
        "isrcs": rec.get("isrcs", []),
        "candidates": [],
        "editions": [],
    }
    enrichment.apply_decisions(db, {"batch": "Album import", "entries": [decision]})


def record(db, album, entries, root=None):
    """Use staged files during preview and the final files during publication."""
    aid = rid = store = None
    if album.title and any(t.position for t in album.tracks):
        aid = _album(db, album)
        store = _store_link(db, aid, album)
        rid = _edition(db, aid, album, store=store)
    streaming = _edition(db, aid, album, True) if album.streaming else None
    if streaming:
        _stream(db, None, streaming, "album", album.streaming["id"])
    members = []
    for e in entries:
        t = e.track
        tid = e.track_id
        if e.write_file:
            path = root / e.path if root else t.path
            size, mtime, ctime = scanner.signature(path)
            tid = scanner.save_metadata(db, path, t.digest, size, tid)
            row = db.execute(
                "SELECT track_id,error FROM files WHERE sha256=?", (t.digest,)
            ).fetchone()
            if row[0] != tid or row[1]:
                raise ValueError("Cannot verify imported track")
            db.execute(
                """INSERT INTO paths VALUES(?,?,?,?,1) ON CONFLICT(path,sha256) DO UPDATE SET
               present=1,mtime_ns=excluded.mtime_ns,ctime_ns=excluded.ctime_ns""",
                (str(e.path), t.digest, mtime, ctime),
            )
        if e.action != "skip":
            db.execute(
                """UPDATE files SET source=CASE WHEN source IS NULL OR source=? THEN ? ELSE source END,
                original=CASE WHEN ? IS NOT NULL AND original='unknown' THEN 'yes' ELSE original END,
                purchased_on=coalesce(purchased_on,?) WHERE track_id=? AND original!='no'
                AND sha256 IN (SELECT sha256 FROM paths WHERE path=? AND present)""",
                (
                    album.provider,
                    store[2] if store else album.url or album.provider,
                    album.purchased_on,
                    album.purchased_on,
                    tid,
                    str(e.path),
                ),
            )
            catalog.refresh_titles(db, tid)
            _metadata(db, tid, t)
        if rid and t.position:
            _associate(db, rid, tid, t, album.provider)
        if streaming:
            _associate(db, streaming, tid, t, "TIDAL")
            _stream(db, tid, None, "track", t.tidal)
        if store and t.recording:
            db.execute(
                "INSERT OR IGNORE INTO offer_tracks(link_id,track_id) VALUES(?,?)", (store[1], tid)
            )
        members.append(tid)
    if (
        album.offer
        and not db.execute(
            """SELECT 1 FROM resource_links WHERE release_id=? AND
           provider=? AND url=?""",
            (rid, album.provider, album.url),
        ).fetchone()
    ):
        base = {
            "release_id": rid,
            "title": album.title,
            "artist": album.artist,
            "provider": album.provider,
            "source": album.url,
            "checked_at": date.today().isoformat(),
        }
        first = album.tracks[0].tags
        fmt = {
            "format": first["codec"],
            "lossless": first["lossless"],
            "bit_depth": first["bit_depth"],
            "sample_rate_hz": first["sample_rate_hz"],
        }
        offer = dict(
            base,
            url=album.url,
            kind="purchase",
            delivery="digital",
            track_ids=members,
            confidence="confirmed",
            formats=[fmt],
            **album.offer,
        )
        check = dict(base, outcome="found", reason="Albumseite und Trackliste geprüft.")
        offers.apply_offers(db, {"batch": "Album import", "offers": [offer], "checks": [check]})
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Catalog failed its foreign key check")
    return {"album_id": aid, "release_id": rid, "tracks": members}
