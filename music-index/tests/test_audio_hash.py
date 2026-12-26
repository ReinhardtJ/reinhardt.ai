"""Tag edits by Mutagen must not change the hash, other audio must."""

import struct

import mutagen
import pytest
from mutagen.apev2 import APEv2
from mutagen.flac import Picture
from mutagen.id3 import APIC, ID3, TIT2

from music_index.audio_hash import audio_hash

LONG = "x" * 100_000


def mp3(audio):
    return (b"\xff\xfb\x90\x00" + bytes([audio]) * 413) * 20


def flac(audio):
    # 44100 Hz, 2 channels, 16 bits
    info = struct.pack(">HH6xQ16x", 4096, 4096, 44100 << 44 | 1 << 41 | 15 << 36 | 4096)
    return b"fLaC\x80" + len(info).to_bytes(3) + info + b"\xff\xf8" + bytes([audio]) * 2000


def ogg_page(flags, number, packet):
    lacing = bytes([255] * (len(packet) // 255) + [len(packet) % 255])
    page = struct.pack("<4sBBQIIIB", b"OggS", 0, flags, 960 * number, 7, number, 0, len(lacing))
    return page + lacing + packet


def opus(audio):
    head = b"OpusHead" + struct.pack("<BBHIhB", 1, 2, 0, 48000, 0, 0)
    tags = b"OpusTags" + struct.pack("<I4sI", 4, b"test", 0)
    pages = [(2, head), (0, tags), (0, bytes([audio]) * 700), (4, bytes([audio]) * 90)]
    return b"".join(ogg_page(flags, n, packet) for n, (flags, packet) in enumerate(pages))


def atom(kind, *content):
    data = b"".join(content)
    return struct.pack(">I4s", 8 + len(data), kind) + data


def mp4(audio):
    media = atom(b"mdhd", struct.pack(">IIIIII", 0, 0, 0, 44100, 44100, 0))
    handler = atom(b"hdlr", bytes(8), b"soun", bytes(13))
    # An empty child atom stands in for the codec details, which Mutagen skips for unknown codecs.
    entry = atom(b"test", bytes(16), struct.pack(">HHII", 2, 16, 0, 44100 << 16), atom(b"none"))
    table = atom(
        b"stbl",
        atom(b"stsd", struct.pack(">II", 0, 1), entry),
        atom(b"stco", struct.pack(">III", 0, 1, 500)),
    )
    track = atom(b"trak", atom(b"mdia", media, handler, atom(b"minf", table)))
    return (
        atom(b"ftyp", b"M4A ", bytes(4))
        + atom(b"moov", track)
        + atom(b"mdat", bytes([audio]) * 900)
    )


@pytest.mark.parametrize(
    "suffix,build,key",
    [("mp3", mp3, None), ("flac", flac, "title"), ("opus", opus, "title"), ("m4a", mp4, "©nam")],
)
def test_tag_edits_keep_the_hash(tmp_path, suffix, build, key):
    path = tmp_path / f"song.{suffix}"
    path.write_bytes(build(1))
    before = audio_hash(path)
    assert before
    for title in ("Short", LONG, ""):
        if suffix == "mp3":
            tags = ID3()
            tags.add(TIT2(text=title))
            tags.add(APIC(type=3, mime="image/jpeg", data=title.encode()))
            tags.save(path, v1=2)
        else:
            audio = mutagen.File(path)
            if audio.tags is None:
                audio.add_tags()
            audio.tags[key] = [title]
            if suffix == "flac":
                picture = Picture()
                picture.data = title.encode()
                audio.clear_pictures()
                audio.add_picture(picture)
            audio.save()
        assert mutagen.File(path).tags
        assert audio_hash(path) == before
    path.write_bytes(build(2))
    assert audio_hash(path) not in (None, before)


def test_trailing_ape_tags_are_ignored(tmp_path):
    path = tmp_path / "song.mp3"
    path.write_bytes(mp3(1))
    before = audio_hash(path)
    tags = APEv2()
    tags["Title"] = LONG
    tags.save(path)
    assert path.stat().st_size > len(LONG) and audio_hash(path) == before


@pytest.mark.parametrize(
    "name,data",
    [
        ("empty.mp3", b""),
        ("text.flac", b"not audio"),
        ("cut.flac", b"fLaC\x00\x00"),
        ("cut.opus", opus(1)[:-20]),
        ("speex.ogg", ogg_page(2, 0, b"Speex   ")),
        ("loop.mp4", atom(b"ftyp", b"M4A ") + struct.pack(">I4s", 3, b"mdat")),
        ("empty.m4a", atom(b"ftyp", b"M4A ", bytes(4)) + atom(b"mdat")),
    ],
)
def test_unreadable_audio_has_no_hash(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    assert audio_hash(path) is None
