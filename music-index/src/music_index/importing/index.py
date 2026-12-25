"""Catalog writes for a single prepared batch. The caller owns the transaction."""

from datetime import date
from urllib.parse import urlsplit

from sqlalchemy import case, exists, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert

from .. import catalog, enrichment, offers, scanner
from ..database import check_foreign_keys
from ..models import (
    Album,
    File,
    FilePath,
    OfferDetail,
    OfferTrack,
    Release,
    ReleaseTrack,
    ResourceLink,
    Track,
    TrackMetadata,
)
from ..text import folded


def _one(db, statement, what):
    ids = db.scalars(statement).all()
    if len(ids) > 1:
        raise ValueError(f"Ambiguous {what}. Review existing editions first.")
    return ids[0] if ids else None


def _album(db, a):
    group = a.release["release-group"] if a.release else {}
    gid = group.get("id")
    if gid:
        known = db.scalar(select(Album.id).where(Album.group_mbid == gid))
        if known is not None:
            return known
    named = select(Album.id).where(
        func.fold(Album.title) == folded(a.title), func.fold(Album.artist) == folded(a.artist)
    )
    if gid:
        named = named.where(Album.group_mbid.is_(None))
    existing = _one(db, named, "album")
    if existing is not None:
        if gid:
            db.execute(update(Album).where(Album.id == existing).values(group_mbid=gid))
        return existing
    return db.scalar(
        insert(Album)
        .values(
            group_mbid=gid,
            title=a.title,
            artist=a.artist,
            kind=group.get("primary-type") or "Album",
            first_release_date=group.get("first-release-date") or a.tracks[0].tags["date"],
        )
        .returning(Album.id)
    )


def _store_link(db, aid, album):
    if album.provider != "iTunes Store" or not album.url:
        return None
    store_id = album.url.rsplit("/", 1)[-1]
    matches = []
    for row in db.execute(
        select(ResourceLink.release_id, ResourceLink.id, ResourceLink.url)
        .select_from(ResourceLink)
        .join(Release)
        .join(OfferDetail)
        .where(
            Release.album_id == aid,
            ResourceLink.provider == album.provider,
            ResourceLink.kind == "purchase",
        )
    ):
        parsed = urlsplit(row.url)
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
    existing = store.release_id if store else None
    editions = select(Release.id).where(Release.album_id == aid)
    digital = editions.where(Release.format == "Digital Media", Release.title == a.title)
    if mid and not existing:
        existing = _one(db, editions.where(Release.release_mbid == mid), "release ID")
    if not existing and code:
        existing = _one(db, editions.where(Release.barcode == code), "barcode")
    if not existing and not stream and a.url:
        linked = (
            editions.distinct()
            .join(ResourceLink)
            .where(ResourceLink.provider == a.provider, ResourceLink.url == a.url)
        )
        if mid:
            linked = linked.where(Release.release_mbid.is_(None))
        existing = _one(db, linked, "purchase link")
    if not existing and not stream and a.loose and not mid:
        existing = _one(db, digital, "digital release")
    if not existing and not stream:
        plain = digital.where(
            Release.release_mbid.is_(None),
            Release.barcode.is_(None),
            or_(Release.total_tracks.is_(None), Release.total_tracks == a.total_tracks),
        )
        existing = _one(db, plain, "digital release")
    if existing:
        row = db.execute(
            select(Release.total_tracks, Release.release_mbid).where(Release.id == existing)
        ).one()
        if (row.total_tracks and a.total_tracks and row.total_tracks != a.total_tracks) or (
            mid and row.release_mbid and mid != row.release_mbid
        ):
            raise ValueError("Existing edition differs from the import")
        if row.total_tracks and any(t.position > row.total_tracks for t in a.tracks):
            raise ValueError("Track position outside the existing edition")
        if mid:
            db.execute(
                update(Release)
                .where(Release.id == existing)
                .values(
                    release_mbid=mid,
                    barcode=func.coalesce(Release.barcode, code),
                    total_tracks=func.coalesce(Release.total_tracks, a.total_tracks),
                )
            )
        return existing
    label = next(iter(r.get("label-info", [])), {})
    return db.scalar(
        insert(Release)
        .values(
            album_id=aid,
            release_mbid=mid,
            title=a.title,
            release_date=r.get("date") or a.tracks[0].tags["date"],
            country=r.get("country"),
            label=(label.get("label") or {}).get("name"),
            barcode=code,
            catalog_number=label.get("catalog-number"),
            format="Digital Media",
            total_tracks=a.total_tracks,
        )
        .returning(Release.id)
    )


def _associate(db, rid, tid, t, source):
    known = set(
        db.scalars(
            select(ReleaseTrack.track_id).where(
                ReleaseTrack.release_id == rid,
                ReleaseTrack.disc == t.disc,
                ReleaseTrack.position == t.position,
            )
        )
    )
    if known and known != {tid}:
        raise ValueError(f"Conflicting track at position {t.disc}.{t.position} on release {rid}")
    db.execute(
        insert(ReleaseTrack)
        .values(
            release_id=rid,
            track_id=tid,
            disc=t.disc,
            position=t.position,
            number=str(t.position),
            source=source,
            confidence="high",
            verified=1,
        )
        .on_conflict_do_nothing()
    )


def _stream(db, target, kind, key):
    """Link one target, {"track_id": n} or {"release_id": n}, to TIDAL unless it has a link."""
    ((column, value),) = target.items()
    if db.scalar(
        select(
            exists().where(
                getattr(ResourceLink, column) == value,
                ResourceLink.provider == "TIDAL",
                ResourceLink.kind == "stream",
            )
        )
    ):
        return
    db.execute(
        insert(ResourceLink).values(
            **target,
            provider="TIDAL",
            kind="stream",
            url=f"https://tidal.com/{kind}/{key}",
            status="available",
            country="DE",
            source="TIDAL API",
            checked_at=date.today().isoformat(),
        )
    )


def _metadata(db, tid, t):
    tags = t.tags
    kind, series, reason = enrichment.classify(
        tags["title"], tags["artist"], tags["duration_seconds"], []
    )
    db.execute(
        insert(TrackMetadata)
        .values(
            track_id=tid,
            kind=kind,
            series=series,
            reason=reason,
            genre=tags["genre"],
            duration_seconds=tags["duration_seconds"],
        )
        .on_conflict_do_nothing()
    )
    if not t.recording or enrichment.is_decided(db, tid):
        return
    row = t.recording
    rec = row["recording"]
    title, artist = db.execute(select(Track.title, Track.artist).where(Track.id == tid)).one()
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
        _stream(db, {"release_id": streaming}, "album", album.streaming["id"])
    members = []
    for e in entries:
        t = e.track
        tid = e.track_id
        if e.write_file:
            path = root / e.path if root else t.path
            size, mtime, ctime = scanner.signature(path)
            tid = scanner.save_metadata(db, path, t.digest, size, tid)
            row = db.execute(select(File.track_id, File.error).where(File.sha256 == t.digest)).one()
            if row.track_id != tid or row.error:
                raise ValueError("Cannot verify imported track")
            scanner.save_paths(db, [(str(e.path), t.digest, mtime, ctime)])
        if e.action != "skip":
            here = select(FilePath.sha256).where(
                FilePath.path == str(e.path), FilePath.present == 1
            )
            source = store.url if store else album.url or album.provider
            unnamed = or_(File.source.is_(None), File.source == album.provider)
            changes = {"source": case((unnamed, source), else_=File.source)}
            if album.purchased_on:
                changes["original"] = "yes"
                changes["purchased_on"] = func.coalesce(File.purchased_on, album.purchased_on)
            db.execute(
                update(File)
                .where(File.track_id == tid, File.original != "no", File.sha256.in_(here))
                .values(**changes)
            )
            catalog.refresh_titles(db, tid)
            _metadata(db, tid, t)
        if rid and t.position:
            _associate(db, rid, tid, t, album.provider)
        if streaming:
            _associate(db, streaming, tid, t, "TIDAL")
            _stream(db, {"track_id": tid}, "track", t.tidal)
        if store and t.recording:
            db.execute(
                insert(OfferTrack).values(link_id=store.id, track_id=tid).on_conflict_do_nothing()
            )
        members.append(tid)
    if album.offer and not db.scalar(
        select(
            exists().where(
                ResourceLink.release_id == rid,
                ResourceLink.provider == album.provider,
                ResourceLink.url == album.url,
            )
        )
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
    check_foreign_keys(db)
    return {"album_id": aid, "release_id": rid, "tracks": members}
