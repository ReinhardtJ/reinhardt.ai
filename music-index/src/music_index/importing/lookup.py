"""Optional metadata for an exact, public Bandcamp release. No fuzzy search."""

import base64
import json
import os
import re
import time
from decimal import Decimal
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from ..text import folded
from .bandcamp import AGENT, _Redirects

LOOKUP_ERRORS = (
    HTTPException,
    OSError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
)


class _Page(HTMLParser):
    info = None
    genre = None
    tag = False
    ld = False
    offer = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "script":
            self.ld = values.get("type") == "application/ld+json"
        if values.get("data-tralbum"):
            self.info = json.loads(values["data-tralbum"])
        if tag == "a":
            self.tag = "tag" in values.get("class", "").split()

    def handle_endtag(self, tag):
        if tag == "script":
            self.ld = False
        if tag == "a":
            self.tag = False

    def handle_data(self, data):
        if self.ld:
            try:
                self.offer = json.loads(data)["albumRelease"][0]["offers"]
            except (ValueError, TypeError, KeyError, IndexError):
                pass
        if self.tag and not self.genre and data.strip():
            self.genre = data.strip().capitalize()


def _key(title):
    return "".join(c for c in folded(title) if c.isalnum())


def _matches(track, title, seconds):
    return (
        _key(track.tags["title"]) == _key(title)
        and abs(track.tags["duration_seconds"] - float(seconds)) <= 2
    )


def _page(album):
    with build_opener(_Redirects()).open(
        Request(album.url, headers={"User-Agent": AGENT}), timeout=15
    ) as response:
        parser = _Page()
        parser.feed(response.read(5_000_000).decode())
    data = parser.info
    if not data:
        raise ValueError("Missing Bandcamp metadata")
    if (
        _key(data["current"]["title"]) != _key(album.title)
        or _key(data["artist"]) != _key(album.artist)
        or len(data["trackinfo"]) != len(album.tracks)
        or any(
            not _matches(t, r["title"], r["duration"])
            for t, r in zip(album.tracks, data["trackinfo"])
        )
    ):
        raise Mismatch("The public Bandcamp track list differs from this ZIP")
    album.offer = {"price_type": "unknown", "price_minor": None}
    offer = parser.offer or {}
    currency = offer.get("priceCurrency", "")
    price = offer.get("price")
    minimum = offer.get("priceSpecification", {}).get("minPrice")
    if (
        re.fullmatch("[A-Z]{3}", currency)
        and isinstance(price, (int, float))
        and price > 0
        and currency in ("USD", "EUR", "GBP", "CAD", "AUD", "CHF", "NZD")
    ):
        album.offer = {
            "currency": currency,
            "price_type": "minimum" if minimum == price else "fixed",
            "price_minor": int(Decimal(str(price)) * 100),
        }
    return parser.genre, parsedate_to_datetime(data["current"]["release_date"]).date().isoformat()


class Mismatch(Exception):
    """Stop when the supplied source belongs to a different album."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _json(request):
    with build_opener(_NoRedirect()).open(request, timeout=15) as response:
        return json.loads(response.read(5_000_000))


def _mb(endpoint, **params):
    url = "https://musicbrainz.org/ws/2/" + endpoint + "?" + urlencode(dict(params, fmt="json"))
    for delay in (1.1, 2.2, 4.4):
        time.sleep(delay)
        try:
            return _json(Request(url, headers={"User-Agent": AGENT}))
        except HTTPError as exc:
            if exc.code != 503 or delay == 4.4:
                raise


def _release(album):
    page = _mb("url", resource=album.url, inc="release-rels")
    ids = {
        r["release"]["id"]
        for r in page["relations"]
        if r["type"] == "purchase for download" and not r.get("ended")
    }
    if len(ids) != 1:
        return None
    return _mb(
        "release/" + str(UUID(ids.pop())),
        inc="release-groups+recordings+artist-credits+isrcs+labels",
    )


def _identify(album, release):
    if (
        not release
        or release["status"] != "Official"
        or _key(release["title"]) != _key(album.title)
    ):
        return False
    if _key("".join(a["name"] + a["joinphrase"] for a in release["artist-credit"])) != _key(
        album.artist
    ):
        return False
    UUID(release["id"])
    UUID(release["release-group"]["id"])
    matches = []
    for medium in release["media"]:
        if medium["format"] != "Digital Media":
            return False
        for row in medium["tracks"]:
            matches.append((medium["position"], row))
    if len(matches) != len(album.tracks):
        return False
    for t, (disc, row) in zip(album.tracks, matches):
        title = re.sub(r"\s*[\[(](?:ft|feat)\.? .*$", "", t.tags["title"], flags=re.IGNORECASE)
        seconds = row["length"] / 1000
        if (t.disc, t.position) != (disc, row["position"]) or not (
            _matches(t, row["title"], seconds)
            or (
                _key(title) == _key(row["title"]) and abs(t.tags["duration_seconds"] - seconds) <= 2
            )
        ):
            return False
        UUID(row["recording"]["id"])
        UUID(row["id"])
    album.release = release
    for t, (_, row) in zip(album.tracks, matches):
        t.recording = row
    return True


def _tidal(album, client, secret):
    auth = base64.b64encode(f"{client}:{secret}".encode()).decode()
    token = _json(
        Request(
            "https://auth.tidal.com/v1/oauth2/token",
            data=b"grant_type=client_credentials",
            headers={"Authorization": "Basic " + auth},
        )
    )["access_token"]

    def get(endpoint, **params):
        query = urlencode(dict(params, countryCode="DE"), doseq=True)
        return _json(
            Request(
                "https://openapi.tidal.com/v2/" + endpoint + "?" + query,
                headers={"Authorization": "Bearer " + token},
            )
        )

    codes = sorted(
        {code for t in album.tracks for code in t.recording["recording"].get("isrcs", [])}
    )
    hits = []
    albums = {}
    for start in range(0, len(codes), 20):
        if start:
            time.sleep(1.1)
        doc = get("tracks", **{"filter[isrc]": codes[start : start + 20], "include": "albums"})
        hits.extend(doc["data"])
        for x in doc.get("included", []):
            a = x["attributes"]
            if (
                x["type"] == "albums"
                and x["id"].isdigit()
                and _key(a["title"]) == _key(album.title)
                and a["numberOfItems"] == len(album.tracks)
            ):
                albums[x["id"]] = a
    # Only use a complete, unambiguous edition. Singles can have the same ISRC.
    editions = []
    for aid, meta in albums.items():
        matched = []
        for t in album.tracks:
            matches = [
                x
                for x in hits
                if x["attributes"]["isrc"] in t.recording["recording"].get("isrcs", [])
                and x["id"].isdigit()
                and any(r["id"] == aid for r in x["relationships"]["albums"]["data"])
            ]
            if len(matches) != 1:
                break
            row = matches[0]
            m = re.fullmatch(
                r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?", row["attributes"]["duration"]
            )
            if (
                not m
                or abs(
                    sum(float(x or 0) * f for x, f in zip(m.groups(), (3600, 60, 1)))
                    - t.tags["duration_seconds"]
                )
                > 2
            ):
                break
            matched.append(row["id"])
        if len(set(matched)) == len(album.tracks):
            editions.append((aid, meta, matched))
    if len(editions) == 1:
        aid, meta, matched = editions[0]
        album.streaming = {
            "id": aid,
            "barcode": meta.get("barcodeId"),
            "date": meta.get("releaseDate"),
        }
        for t, tid in zip(album.tracks, matched):
            t.tidal = tid


def enrich(album):
    """Fetch only public release metadata and configured streaming links."""
    genre = published = None
    try:
        genre, published = _page(album)
    except Mismatch as exc:
        raise ValueError(str(exc)) from None
    except LOOKUP_ERRORS:
        album.warnings.append("Bandcamp page unavailable. Check the public URL.")
    try:
        found = _identify(album, _release(album))
    except LOOKUP_ERRORS:
        found = False
    if not found:
        album.warnings.append("No verified MusicBrainz edition. Using the archive tags.")
    else:
        _streaming(album)
    return genre, published


def exact_release(album, mbid):
    """Only an explicitly requested, complete, verified digital release may be used."""
    key = str(UUID(mbid))
    try:
        release = _mb(
            "release/" + key, inc="release-groups+recordings+artist-credits+isrcs+labels+url-rels"
        )
        if release["id"] != key or not _identify(album, release):
            raise ValueError
        if album.url:
            apple_ids = {
                r["url"]["resource"].split("?")[0].rstrip("/").split("/")[-1]
                for r in release.get("relations", [])
                if r["url"]["resource"].startswith("https://music.apple.com/")
            }
            if apple_ids and album.url.split("/")[-1] not in apple_ids:
                raise ValueError
    except LOOKUP_ERRORS:
        raise ValueError(
            "Cannot verify the complete album against this MusicBrainz release"
        ) from None
    _streaming(album)


def _streaming(album):
    if os.getenv("TIDAL_CLIENT_ID") and os.getenv("TIDAL_CLIENT_SECRET"):
        try:
            _tidal(album, os.environ["TIDAL_CLIENT_ID"], os.environ["TIDAL_CLIENT_SECRET"])
        except LOOKUP_ERRORS:
            album.warnings.append("TIDAL lookup failed")
        else:
            if not album.streaming:
                album.warnings.append("No unambiguous complete TIDAL edition.")
