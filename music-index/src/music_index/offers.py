"""Reviewed acquisition snapshots. No shop access or purchases in the web process."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from urllib.parse import urlsplit


def _target(db, row):
    track, release = row.get("track_id"), row.get("release_id")
    if (track is None) == (release is None):
        raise ValueError("Choose exactly one recording or edition")
    if track is not None:
        current = db.execute("SELECT title,artist FROM tracks WHERE id=?", (track,)).fetchone()
    else:
        current = db.execute(
            "SELECT r.title,a.artist FROM releases r JOIN albums a ON a.id=r.album_id WHERE r.id=?",
            (release,),
        ).fetchone()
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
        members = {
            r[0]
            for r in db.execute(
                "SELECT track_id FROM release_tracks WHERE release_id=?", (release,)
            )
        }
        if not coverage or not coverage <= members:
            raise ValueError("Offer must cover verified tracks on this edition")
    elif coverage:
        raise ValueError("Coverage only applies to editions")
    status = "available" if row["confidence"] == "confirmed" else "uncertain"
    key = (track, release, provider, country, url)
    old = db.execute(
        """SELECT id,checked_at,status FROM resource_links WHERE track_id IS ?
        AND release_id IS ? AND provider=? AND country IS ? AND url=? AND kind!='stream'""",
        key,
    ).fetchall()
    if len(old) > 1:
        raise ValueError("Ambiguous offer identity")
    values = (kind, status, row["source"], row["checked_at"])
    if old:
        link, checked, state = old[0]
        if checked[:10] > row["checked_at"] or (state == "available" and status == "uncertain"):
            raise ValueError("Refusing to overwrite newer or confirmed evidence")
        db.execute(
            "UPDATE resource_links SET kind=?,status=?,source=?,checked_at=? WHERE id=?",
            (*values, link),
        )
        db.execute("DELETE FROM offer_details WHERE link_id=?", (link,))
    else:
        link = db.execute(
            """INSERT INTO resource_links(track_id,release_id,provider,country,url,
            kind,status,source,checked_at) VALUES(?,?,?,?,?,?,?,?,?)""",
            (*key, *values),
        ).lastrowid
    db.execute(
        """INSERT INTO offer_details(link_id,delivery,price_type,price_minor,currency,
        confidence,notes) VALUES(?,?,?,?,?,?,?)""",
        (
            link,
            row["delivery"],
            price_type,
            amount,
            row.get("currency"),
            row["confidence"],
            row.get("notes"),
        ),
    )
    for f in row["formats"]:
        db.execute(
            """INSERT INTO offer_formats(link_id,format,lossless,bit_depth,sample_rate_hz)
            VALUES(?,?,?,?,?)""",
            (link, f["format"], f.get("lossless"), f.get("bit_depth"), f.get("sample_rate_hz")),
        )
    db.executemany("INSERT INTO offer_tracks VALUES(?,?)", [(link, i) for i in sorted(coverage)])


def apply_offers(db, snapshot):
    """Import a private snapshot inside the caller's transaction, including unsuccessful checks."""
    batch = snapshot["batch"]
    for row in snapshot["offers"]:
        _offer(db, row)
    for row in snapshot["checks"]:
        target = _target(db, row)
        key = hashlib.sha256(json.dumps([batch, row], sort_keys=True).encode()).hexdigest()
        db.execute(
            """INSERT INTO offer_checks(track_id,release_id,provider,country,outcome,
            source,reason,checked_at,batch,import_key) VALUES(?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(import_key) DO NOTHING""",
            (*target, row["outcome"], row["source"], row["reason"], row["checked_at"], batch, key),
        )
    return {
        t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        for t in ("offer_details", "offer_formats", "offer_checks")
    }


def read_offers(db):
    details = {
        r["link_id"]: dict(r, formats=[], track_ids=[])
        for r in db.execute("SELECT * FROM offer_details")
    }
    for row in db.execute("SELECT * FROM offer_formats ORDER BY lossless DESC,format"):
        details[row["link_id"]]["formats"].append(dict(row))
    for link, track in db.execute("SELECT * FROM offer_tracks ORDER BY track_id"):
        details[link]["track_ids"].append(track)
    checks = defaultdict(list)
    for row in db.execute("""SELECT track_id,release_id,provider,country,outcome,reason,checked_at
        FROM offer_checks ORDER BY checked_at DESC,id DESC"""):
        target = "t" + str(row["track_id"]) if row["track_id"] else "r" + str(row["release_id"])
        checks[target].append(dict(row))
    return details, dict(checks)
