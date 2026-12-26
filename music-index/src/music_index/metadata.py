"""Read the embedded tags and covers. Never infer tags or provenance from filenames."""

import base64
from pathlib import Path

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, PRIV, UFID
from mutagen.mp4 import MP4, Atoms, MP4Cover

MEDIA_TYPES = {
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".m4b": "audio/mp4",
    ".mp4": "audio/mp4",
    ".m4v": "video/mp4",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".aiff": "audio/aiff",
    ".aif": "audio/aiff",
}
EXTENSIONS = set(MEDIA_TYPES)

# ID3, MPEG-4 and Vorbis comments, in that order.
FIELDS = {
    "title": ("TIT2", "©nam", "title"),
    "artist": ("TPE1", "©ART", "artist"),
    "album": ("TALB", "©alb", "album"),
    "album_artist": ("TPE2", "aART", "albumartist"),
    "track_number": ("TRCK", "trkn", "tracknumber"),
    "disc_number": ("TPOS", "disk", "discnumber"),
    "date": ("TDRC", "©day", "date"),
    "genre": ("TCON", "©gen", "genre"),
    "recording_mbid": (
        "UFID:http://musicbrainz.org",
        "----:com.apple.iTunes:MusicBrainz Track Id",
        "musicbrainz_trackid",
    ),
}
CORE = ("title", "artist", "album")
CHECKED = tuple(name for name in FIELDS if name != "recording_mbid")


def binary(data, **attrs):
    return {"bytes": len(data), **attrs}


def value(item):
    if isinstance(item, APIC):
        return binary(item.data, mime=item.mime, type=int(item.type), description=item.desc)
    if isinstance(item, MP4Cover):
        return binary(item, image_format=int(item.imageformat))
    if isinstance(item, PRIV):
        return binary(item.data)
    if isinstance(item, UFID):
        return value(item.data)
    if isinstance(item, bytes):
        try:
            return item.decode("utf-8")
        except UnicodeDecodeError:
            return binary(item)
    if isinstance(item, (list, tuple)):
        return [value(v) for v in item]
    if hasattr(item, "text"):
        return value(item.text)
    if hasattr(item, "people"):
        return value(item.people)
    if isinstance(item, (int, float)):
        return item
    return str(item)


def read_tags(audio):
    tags = {}
    for key, frame in (audio.tags or {}).items():
        # Mutagen appends the entire binary payload to PRIV hash keys.
        if isinstance(frame, PRIV):
            tags.setdefault("PRIV:" + frame.owner, []).append(value(frame))
        elif key.lower() in {"metadata_block_picture", "coverart"}:
            tags[key] = [binary(data) for data in frame]
        else:
            tags[key] = value(frame)
    if isinstance(audio, FLAC) and audio.pictures:
        tags["PICTURE"] = [
            binary(p.data, mime=p.mime, type=p.type, description=p.desc) for p in audio.pictures
        ]
    return tags


def text_field(raw):
    if not isinstance(raw, list):
        raw = [raw]
    # MP4 track and disc numbers are pairs of (number, total).
    if raw and isinstance(raw[0], list):
        raw = [raw[0][0]] if raw[0] and raw[0][0] else []
    values = [str(x).strip() for x in raw if isinstance(x, (str, int)) and str(x).strip()]
    return "; ".join(values) or None


def mp4_has_video(path):
    # Only a video track counts. An attached album cover is not a video.
    with path.open("rb") as stream:
        for track in Atoms(stream)[b"moov"].findall(b"trak"):
            ok, data = track[b"mdia", b"hdlr"].read(stream)
            if ok and data[8:12] == b"vide":
                return True
    return False


def read_metadata(path: Path):
    audio = mutagen.File(path)
    if audio is None or not audio.info:
        raise ValueError("No readable audio stream")
    info = audio.info
    tags = read_tags(audio)
    mp4 = isinstance(audio, MP4)
    if mp4 and not info.channels:
        raise ValueError("No MP4 audio track")
    if isinstance(audio.tags, ID3):
        column = 0
    elif mp4:
        column = 1
    else:
        column = 2
    fields = {name: text_field(tags.get(keys[column])) for name, keys in FIELDS.items()}
    if column == 2:
        fields["date"] = fields["date"] or text_field(tags.get("year"))
        fields["album_artist"] = fields["album_artist"] or text_field(tags.get("album artist"))
    codec = getattr(info, "codec_description", None) or type(audio).__name__
    lossless = type(audio).__name__ in {"FLAC", "OggFLAC", "WAVE", "AIFF"}
    if mp4:
        lossless = info.codec == "alac"
    fields.update(
        codec=codec,
        duration_seconds=info.length,
        bitrate_bps=getattr(info, "bitrate", None) or None,
        sample_rate_hz=getattr(info, "sample_rate", None) or None,
        channels=getattr(info, "channels", None) or None,
        bit_depth=getattr(info, "bits_per_sample", None) if lossless else None,
        lossless=lossless,
        is_video=mp4 and mp4_has_video(path),
        has_cover=any(
            key.startswith("APIC:")
            or key.lower() in {"covr", "picture", "metadata_block_picture", "coverart"}
            for key in tags
        ),
    )
    return fields, tags


def embedded_image(path):
    audio = mutagen.File(path)
    tags = getattr(audio, "tags", None) or {}
    pictures = getattr(audio, "pictures", None)
    if not pictures and hasattr(tags, "getall"):
        pictures = tags.getall("APIC")
    if pictures:
        return next((p for p in pictures if p.type == 3), pictures[0]).data
    if tags.get("covr"):
        return bytes(tags["covr"][0])
    if tags.get("metadata_block_picture"):
        return Picture(base64.b64decode(tags["metadata_block_picture"][0])).data
    if tags.get("coverart"):
        return base64.b64decode(tags["coverart"][0])
    raise ValueError("No embedded cover")
