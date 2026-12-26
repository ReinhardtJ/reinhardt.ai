"""Identify the encoded audio inside a file, regardless of its tags and covers."""

import hashlib
import os
import struct
from pathlib import Path

BLOCK = 1 << 20


def audio_hash(path: Path):
    """SHA-256 of the encoded audio, or None for unsupported or damaged containers."""
    digest = hashlib.sha256()
    empty = True
    with path.open("rb") as stream:
        try:
            for data in audio_data(stream, path.suffix.lower()):
                digest.update(data)
                empty = False
        except (ValueError, struct.error):
            return None
    return None if empty else digest.hexdigest()


def audio_data(stream, suffix):
    start = after_id3(stream)
    magic = read_at(stream, start, 12)
    if magic[:4] == b"fLaC":
        return span(stream, after_flac_metadata(stream, start), before_trailing_tags(stream))
    if magic[:4] == b"OggS":
        return ogg_packets(stream, start)
    if magic[4:8] == b"ftyp":
        return mp4_media(stream)
    if magic[:4] == b"RIFF" and magic[8:] == b"WAVE":
        return chunks(stream, "<I", {b"fmt ", b"data"})
    if magic[:4] == b"FORM" and magic[8:] in {b"AIFF", b"AIFC"}:
        return chunks(stream, ">I", {b"COMM", b"SSND"})
    if suffix == ".mp3":
        return span(stream, start, before_trailing_tags(stream))
    raise ValueError("Unsupported container")


def after_id3(stream):
    position = 0
    while (header := read_at(stream, position, 10))[:3] == b"ID3" and len(header) == 10:
        # The size has seven bits per byte. Flag 0x10 announces a footer.
        size = sum(byte << shift for byte, shift in zip(header[6:], (21, 14, 7, 0), strict=True))
        position += 10 + size + (10 if header[5] & 0x10 else 0)
    return position


def before_trailing_tags(stream):
    end = size_of(stream)
    if end >= 128 and read_at(stream, end - 128, 3) == b"TAG":
        end -= 128
    if end >= 32 and (footer := read_at(stream, end - 32, 32))[:8] == b"APETAGEX":
        size, _, flags = struct.unpack("<III", footer[12:24])
        # The size includes the footer, but not the optional header.
        end -= size + (32 if flags & 1 << 31 else 0)
    return end


def after_flac_metadata(stream, start):
    position, last = start + 4, False
    while not last:
        (header,) = struct.unpack(">I", read_at(stream, position, 4))
        last = bool(header >> 31)
        position += 4 + (header & 0xFFFFFF)
    return position


def mp4_media(stream):
    position, end = 0, size_of(stream)
    while position < end:
        size, kind = struct.unpack(">I4s", read_at(stream, position, 8))
        header = 8
        if size == 1:
            (size,) = struct.unpack(">Q", read_at(stream, position + 8, 8))
            header = 16
        elif size == 0:
            size = end - position
        if size < header:
            raise ValueError("Invalid MP4 atom")
        if kind == b"mdat":
            yield from span(stream, position + header, min(position + size, end))
        position += size


def chunks(stream, size_format, wanted):
    position, end = 12, size_of(stream)
    while position + 8 <= end:
        header = read_at(stream, position, 8)
        (size,) = struct.unpack(size_format, header[4:])
        if header[:4] in wanted:
            yield from span(stream, position + 8, min(position + 8 + size, end))
        position += 8 + size + size % 2


def ogg_packets(stream, position):
    """Packets survive a tag edit, while pages are renumbered."""
    end, partial = size_of(stream), {}
    while position < end:
        header = read_at(stream, position, 27)
        magic, flags, serial, segments = struct.unpack("<4sxB8xI8xB", header)
        if magic != b"OggS":
            raise ValueError("Invalid Ogg page")
        lacing = read_at(stream, position + 27, segments)
        body = read_at(stream, position + 27 + segments, sum(lacing))
        if len(lacing) != segments or len(body) != sum(lacing):
            raise ValueError("Truncated Ogg page")
        if flags & 2 and not body.startswith((b"OpusHead", b"\x01vorbis")):
            raise ValueError("Unsupported Ogg codec")
        position += 27 + segments + len(body)
        packet, offset = partial.pop(serial, b""), 0
        for length in lacing:
            packet += body[offset : offset + length]
            offset += length
            if length < 255:
                if not packet.startswith((b"OpusTags", b"\x03vorbis")):
                    yield len(packet).to_bytes(4) + packet
                packet = b""
        partial[serial] = packet


def span(stream, start, end):
    while start < end and (data := read_at(stream, start, min(BLOCK, end - start))):
        yield data
        start += len(data)


def read_at(stream, position, size):
    stream.seek(position)
    return stream.read(size)


def size_of(stream):
    return stream.seek(0, os.SEEK_END)
