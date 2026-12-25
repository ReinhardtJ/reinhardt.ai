"""Reviewed acquisition snapshots. No shop access or purchases in the web process."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.sqlite import insert

from .database import many
from .models import (
    Album,
    OfferCheck,
    OfferDetail,
    OfferFormat,
    OfferTrack,
    Release,
    ReleaseTrack,
    ResourceLink,
    Track,
)


def _target(db, row):
    track, release = row.get("track_id"), row.get("release_id")
    if (track is None) == (release is None):
        raise ValueError("Choose exactly one recording or edition")
    if track is not None:
        target = select(Track.title, Track.artist).where(Track.id == track)
    else:
        target = select(Release.title, Album.artist).join(Album).where(Release.id == release)
    current = db.execute(target).first()
    if not current or tuple(current) != (row["title"], row["artist"]):
        raise ValueError("Target missing or changed")
    date.fromisoformat(row["checked_at"])
    country = row.get("country")
    if country is not None and not re.fullmatch("[A-Z]{2}", country):
        raise ValueError("Invalid country")
    if not row["provider"].strip() or not row["source"].strip():
        raise ValueError("Provider and source required")
    return track, release, row["provider"], country


def _offer(db, row):
    track, release, provider, country = _target(db, row)
    url = row["url"]
    parsed = urlsplit(url)
    if not url.startswith("https://") or not parsed.hostname or parsed.username is not None:
        raise ValueError("Expected HTTPS product URL")
    kind, price_type = row["kind"], row["price_type"]
    if kind not in ("purchase", "free", "name_your_price"):
        raise ValueError("Not an acquisition link")
    if (kind == "free") != (price_type == "free"):
        raise ValueError("Inconsistent free offer")
    amount = row.get("price_minor")
    if amount is not None and type(amount) is not int:
        raise ValueError("Expected integer minor units")
    coverage = set(row.get("track_ids", []))
    if release is not None:
        members = set(
            db.scalars(select(ReleaseTrack.track_id).where(ReleaseTrack.release_id == release))
        )
        if not coverage or not coverage <= members:
            raise ValueError("Offer must cover verified tracks on this edition")
    elif coverage:
        raise ValueError("Coverage only applies to editions")
    status = "available" if row["confidence"] == "confirmed" else "uncertain"
    key = {
        "track_id": track,
        "release_id": release,
        "provider": provider,
        "country": country,
        "url": url,
    }
    old = db.execute(
        select(ResourceLink.id, ResourceLink.checked_at, ResourceLink.status)
        .filter_by(**key)  # None compares as IS NULL
        .where(ResourceLink.kind != "stream")
    ).all()
    if len(old) > 1:
        raise ValueError("Ambiguous offer identity")
    values = {
        "kind": kind,
        "status": status,
        "source": row["source"],
        "checked_at": row["checked_at"],
    }
    if old:
        link, checked, state = old[0]
        if checked[:10] > row["checked_at"] or (state == "available" and status == "uncertain"):
            raise ValueError("Refusing to overwrite newer or confirmed evidence")
        db.execute(update(ResourceLink).where(ResourceLink.id == link).values(**values))
        db.execute(delete(OfferDetail).where(OfferDetail.link_id == link))
    else:
        link = db.scalar(insert(ResourceLink).values(**key, **values).returning(ResourceLink.id))
    db.execute(
        insert(OfferDetail).values(
            link_id=link,
            delivery=row["delivery"],
            price_type=price_type,
            price_minor=amount,
            currency=row.get("currency"),
            confidence=row["confidence"],
            notes=row.get("notes"),
        )
    )
    many(
        db,
        insert(OfferFormat),
        (
            {
                "link_id": link,
                "format": f["format"],
                "lossless": f.get("lossless"),
                "bit_depth": f.get("bit_depth"),
                "sample_rate_hz": f.get("sample_rate_hz"),
            }
            for f in row["formats"]
        ),
    )
    many(db, insert(OfferTrack), ({"link_id": link, "track_id": i} for i in sorted(coverage)))


def apply_offers(db, snapshot):
    """Import a private snapshot inside the caller's transaction, including unsuccessful checks."""
    batch = snapshot["batch"]
    for row in snapshot["offers"]:
        _offer(db, row)
    for row in snapshot["checks"]:
        track, release, provider, country = _target(db, row)
        key = hashlib.sha256(json.dumps([batch, row], sort_keys=True).encode()).hexdigest()
        db.execute(
            insert(OfferCheck)
            .values(
                track_id=track,
                release_id=release,
                provider=provider,
                country=country,
                outcome=row["outcome"],
                source=row["source"],
                reason=row["reason"],
                checked_at=row["checked_at"],
                batch=batch,
                import_key=key,
            )
            .on_conflict_do_nothing(index_elements=[OfferCheck.import_key])
        )
    return {
        t.__tablename__: db.scalar(select(func.count()).select_from(t))
        for t in (OfferDetail, OfferFormat, OfferCheck)
    }


def read_offers(db):
    details = {
        r["link_id"]: dict(r, formats=[], track_ids=[])
        for r in db.execute(select(OfferDetail)).mappings()
    }
    formats = select(OfferFormat).order_by(OfferFormat.lossless.desc(), OfferFormat.format)
    for row in db.execute(formats).mappings():
        details[row["link_id"]]["formats"].append(dict(row))
    for row in db.execute(select(OfferTrack).order_by(OfferTrack.track_id)):
        details[row.link_id]["track_ids"].append(row.track_id)
    checks = defaultdict(list)
    for row in db.execute(
        select(
            OfferCheck.track_id,
            OfferCheck.release_id,
            OfferCheck.provider,
            OfferCheck.country,
            OfferCheck.outcome,
            OfferCheck.reason,
            OfferCheck.checked_at,
        ).order_by(OfferCheck.checked_at.desc(), OfferCheck.id.desc())
    ).mappings():
        target = "t" + str(row["track_id"]) if row["track_id"] else "r" + str(row["release_id"])
        checks[target].append(dict(row))
    return details, dict(checks)
