"""Offline catalog enrichment. No network calls, tag writes or track creation."""

import json
import re
from collections import defaultdict
from uuid import UUID

from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import aliased

from . import models
from .database import many
from .models import (
    Album,
    ExternalTrack,
    File,
    OfferCheck,
    OfferTrack,
    Playlist,
    PlaylistEntry,
    Release,
    ReleaseTrack,
    Research,
    ResourceLink,
    Tag,
    Track,
    TrackIdentifier,
    TrackMetadata,
)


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
        select(File.track_id, File.sha256, File.recording_mbid).where(
            File.recording_mbid.is_not(None)
        )
    ):
        try:
            yield track, "recording", str(UUID(mbid)), digest
        except ValueError:
            continue
    lower = func.lower(Tag.name)
    for track, digest, name, raw in db.execute(
        select(File.track_id, File.sha256, Tag.name, Tag.value_json)
        .join(Tag)
        .where(
            or_(
                lower.contains("musicbrainz"),
                lower.contains("barcode"),
                lower.contains("isrc"),
                lower == "tsrc",
            )
        )
    ):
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


def identify(db, rows):
    """Add (track, scheme, value, source) identifiers that are not known yet."""
    many(
        db,
        insert(TrackIdentifier).on_conflict_do_nothing(),
        (dict(zip(("track_id", "scheme", "value", "source"), row, strict=True)) for row in rows),
    )


def prepare(db):
    playlists = defaultdict(set)
    for track, name in db.execute(
        select(ExternalTrack.track_id, Playlist.name)
        .select_from(ExternalTrack)
        .join(PlaylistEntry)
        .join(Playlist)
    ):
        playlists[track].add(name)
    view = models.library.c
    longest = func.max(ExternalTrack.duration_seconds)
    tracks = db.execute(
        select(view.id, view.title, view.artist, func.coalesce(view.duration_seconds, longest))
        .select_from(models.library)
        .outerjoin(ExternalTrack, ExternalTrack.track_id == view.id)
        .group_by(view.id)
    ).all()
    new = insert(TrackMetadata)
    fields = {k: new.excluded[k] for k in ("kind", "series", "reason")}
    many(
        db,
        new.on_conflict_do_update(
            index_elements=[TrackMetadata.track_id],
            set_=fields,
            where=and_(
                TrackMetadata.locked == 0,
                or_(*(getattr(TrackMetadata, k).is_distinct_from(v) for k, v in fields.items())),
            ),
        ),
        (
            dict(
                zip(fields, classify(title, artist, duration, playlists[track]), strict=True),
                track_id=track,
            )
            for track, title, artist, duration in tracks
        ),
    )
    identify(db, evidence(db))


def move_research(db, keep, drop):
    # Reject conflicting confirmed identities before modifying either track.
    identities = db.scalars(
        select(Research.recording_mbid)
        .distinct()
        .where(
            Research.track_id.in_((keep, drop)),
            Research.outcome == "matched",
            Research.recording_mbid.is_not(None),
        )
    ).all()
    if len(identities) > 1:
        raise ValueError("Conflicting recording identities")
    meta = db.execute(
        select(TrackMetadata.track_id, TrackMetadata.locked)
        .where(TrackMetadata.track_id.in_((keep, drop)))
        .order_by(
            TrackMetadata.locked.desc(),
            TrackMetadata.canonical_title.is_not(None).desc(),
            (TrackMetadata.track_id == keep).desc(),
        )
    ).all()
    if len(meta) == 2:
        if meta[1].locked:
            raise ValueError("Resolve locked metadata before merging")
        db.execute(delete(TrackMetadata).where(TrackMetadata.track_id == meta[1].track_id))
    for table in (TrackMetadata, Research):
        db.execute(update(table).where(table.track_id == drop).values(track_id=keep))
    dropped = aliased(ReleaseTrack)
    db.execute(
        update(ReleaseTrack)
        .where(
            ReleaseTrack.track_id == keep,
            exists().where(
                dropped.track_id == drop,
                dropped.verified == 1,
                dropped.release_id == ReleaseTrack.release_id,
                dropped.disc == ReleaseTrack.disc,
                dropped.position == ReleaseTrack.position,
            ),
        )
        .values(verified=1)
    )
    for table in (TrackIdentifier, ReleaseTrack, ResourceLink, OfferCheck, OfferTrack):
        # Rows the kept track already has stay behind and are removed.
        db.execute(
            update(table)
            .prefix_with("OR IGNORE")
            .where(table.track_id == drop)
            .values(track_id=keep)
        )
        db.execute(delete(table).where(table.track_id == drop))


def edition(db, track_id, item, source):
    group = str(UUID(item["group_mbid"]))
    release = str(UUID(item["release_mbid"]))
    db.execute(
        insert(Album)
        .values(
            group_mbid=group,
            title=item["album"],
            artist=item["artist"],
            kind=item.get("kind"),
            first_release_date=item.get("first_date"),
        )
        .on_conflict_do_nothing(index_elements=[Album.group_mbid])
    )
    album_id = db.scalar(select(Album.id).where(Album.group_mbid == group))
    db.execute(
        insert(Release)
        .values(
            album_id=album_id,
            release_mbid=release,
            title=item["title"],
            release_date=item.get("date"),
            country=item.get("country"),
            label=item.get("label"),
            barcode=item.get("barcode"),
            catalog_number=item.get("catalog_number"),
            format=item.get("format"),
            total_tracks=item.get("total"),
        )
        .on_conflict_do_nothing(index_elements=[Release.release_mbid])
    )
    row = db.execute(
        select(Release.id, Release.album_id).where(Release.release_mbid == release)
    ).one()
    if row.album_id != album_id:
        raise ValueError("Conflicting release group")
    db.execute(
        insert(ReleaseTrack)
        .values(
            release_id=row.id,
            track_id=track_id,
            disc=item["disc"],
            position=item["position"],
            number=item.get("number"),
            source=source,
            confidence="high",
        )
        .on_conflict_do_nothing()
    )


def is_decided(db, track_id):
    """Whether a match, manual decision or lock protects this track from new research."""
    return db.scalar(
        select(
            or_(
                exists().where(
                    Research.track_id == track_id,
                    or_(Research.manual == 1, Research.outcome == "matched"),
                ),
                exists().where(TrackMetadata.track_id == track_id, TrackMetadata.locked == 1),
            )
        )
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
        actual = db.execute(select(Track.title, Track.artist).where(Track.id == track)).first()
        if not actual or tuple(actual) != (entry["title"], entry["artist"]):
            raise ValueError(f"Stale track {track}")
        key = hashlib.sha256(json.dumps([batch, entry], sort_keys=True).encode()).hexdigest()
        if db.scalar(select(exists().where(Research.import_key == key))):
            continue
        if is_decided(db, track):
            raise ValueError(f"Review existing decision for {track}")
        matched = entry["outcome"] == "matched"
        mbid = str(UUID(entry["recording_mbid"])) if matched else None
        if not matched and (entry.get("editions") or entry.get("links")):
            raise ValueError("Unresolved track cannot have confirmed editions or links")
        source = entry["source"]
        db.execute(
            insert(Research).values(
                track_id=track,
                batch=batch,
                cohort=entry["cohort"],
                source=source,
                outcome=entry["outcome"],
                recording_mbid=mbid,
                candidates=json.dumps(entry["candidates"], ensure_ascii=False),
                reason=entry["reason"],
                manual=int(manual),
                import_key=key,
            )
        )
        if not matched:
            continue
        db.execute(
            update(TrackMetadata)
            .where(TrackMetadata.track_id == track, TrackMetadata.locked == 0)
            .values(
                canonical_title=entry["canonical_title"],
                artist_credit=entry["artist_credit"],
                duration_seconds=entry.get("seconds"),
                release_date=entry.get("first_date"),
                version=entry.get("version"),
            )
        )
        identify(
            db,
            [
                (track, "recording", mbid, source),
                *((track, "isrc", isrc, source) for isrc in entry.get("isrcs", [])),
            ],
        )
        for item in entry["editions"]:
            edition(db, track, item, source)
        for link in entry.get("links", []):
            rid = None
            if link.get("release_mbid"):
                rid = db.scalar(
                    select(Release.id)
                    .join(ReleaseTrack)
                    .where(
                        Release.release_mbid == link["release_mbid"],
                        ReleaseTrack.track_id == track,
                    )
                )
                if rid is None:
                    raise ValueError("Offer for unrelated release")
            if not link["url"].startswith("https://"):
                raise ValueError("Expected HTTPS link")
            db.execute(
                insert(ResourceLink)
                .values(
                    track_id=None if rid else track,
                    release_id=rid,
                    provider=link["provider"],
                    kind=link["kind"],
                    url=link["url"],
                    status=link["status"],
                    country=link.get("country"),
                    source=link["source"],
                    checked_at=link["checked_at"],
                )
                .on_conflict_do_nothing()
            )


def report(db):
    result = {
        table.__tablename__: db.scalar(select(func.count()).select_from(table))
        for table in (
            TrackMetadata,
            TrackIdentifier,
            Research,
            Album,
            Release,
            ReleaseTrack,
            ResourceLink,
        )
    }
    outcomes = select(Research.outcome, func.count()).group_by(Research.outcome)
    result["outcomes"] = dict(db.execute(outcomes).all())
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
    """Assemble related records once per read transaction."""
    from .offers import read_offers

    def rows(statement):
        return db.execute(statement).mappings()

    outcomes = {}
    for row in rows(
        select(
            Research,
            TrackMetadata.canonical_title,
            TrackMetadata.artist_credit,
            TrackMetadata.version,
        )
        .join(TrackMetadata, TrackMetadata.track_id == Research.track_id)
        .order_by(Research.manual, Research.outcome == "matched", Research.id)
    ):
        item = dict(row)
        item["candidates"] = json.loads(item["candidates"])
        item["links"] = []
        outcomes[row["track_id"]] = item
    albums = {
        r["id"]: dict(r, editions=[])
        for r in rows(select(Album).order_by(Album.title.collate("NOCASE")))
    }
    editions = {}
    for row in rows(select(Release).order_by(Release.release_date, Release.country, Release.id)):
        edition = dict(row, tracks=[], links=[])
        editions[row["id"]] = edition
        albums[row["album_id"]]["editions"].append(edition)
    for row in rows(
        select(ReleaseTrack).order_by(
            ReleaseTrack.disc, ReleaseTrack.position, ReleaseTrack.track_id
        )
    ):
        editions[row["release_id"]]["tracks"].append(dict(row))
    details, checks = read_offers(db)
    unassigned = defaultdict(list)
    for row in rows(select(ResourceLink).order_by(ResourceLink.provider)):
        target = editions.get(row["release_id"]) or outcomes.get(row["track_id"])
        link = dict(row)
        if row["id"] in details:
            link["offer"] = details[row["id"]]
        if target:
            target["links"].append(link)
        elif row["track_id"] is not None:
            unassigned[row["track_id"]].append(link)
    hints = models.album_hints.c
    name = func.lower(func.trim(hints.album))
    ambiguous = (
        select(hints.track_id).group_by(hints.track_id).having(func.count(name.distinct()) > 1)
    )
    shown = func.min(hints.album).label("shown")
    conflicts = defaultdict(list)
    for track, album in db.execute(
        select(hints.track_id, shown)
        .where(hints.track_id.in_(ambiguous))
        .group_by(hints.track_id, name)
        .order_by(hints.track_id, shown)
    ):
        conflicts[track].append(album)
    isrcs = defaultdict(list)
    for track, value in db.execute(
        select(TrackIdentifier.track_id, TrackIdentifier.value)
        .distinct()
        .where(TrackIdentifier.scheme == "isrc")
        .order_by(TrackIdentifier.track_id, TrackIdentifier.value)
    ):
        isrcs[track].append(value)
    kinds = select(
        TrackMetadata.track_id, TrackMetadata.kind, Track.title, TrackMetadata.locked
    ).join(Track)
    return {
        "offer_checks": checks,
        "unassigned_links": dict(unassigned),
        "isrcs": dict(isrcs),
        "hints": dict(conflicts),
        "albums": list(albums.values()),
        "research": outcomes,
        "kinds": {
            track: content_kind(kind, title, locked)
            for track, kind, title, locked in db.execute(kinds)
        },
    }
