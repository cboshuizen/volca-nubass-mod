"""Encoder/decoder for the KORG volca nubass system-update audio format.

Format (as observed in the official 1.07 updater):
  * 44.1 kHz, 16-bit mono square wave. A half-cycle of 5 samples is a 1 bit,
    10 samples is a 0 bit (both halves of a cycle have equal length).
    Bytes are sent LSB first. Each half-cycle starts at +/-28672, ends at
    +/-10752 and is +/-32767 in between.
  * Frames are separated by runs of 1 bits (idle). A frame starts with a 0 bit
    followed by a marker byte:
      header : A9, 32 bytes, sum8                (first frame)
      data   : A9, 512 bytes, 55 55 55, sum8
      fill   : 4E, v, ~v                         (512 bytes of value v)
      final  : A9, 224 trailer bytes, sum8       (no 55 55 55)
  * Image = 0x1C000 bytes (224 x 512). Trailer = 112 x uint16 LE CRC-16
    (reflected poly 0x8408, init 0xFFFF, no final xor), one per 1 KiB of image.

This module contains no KORG code or data. It only reads a file you supply.
"""
import io
import struct
import wave

import numpy as np

IMAGE_SIZE = 0x1C000
TRAILER_SIZE = 224
IDLE_HEADER, IDLE_FIRST, IDLE = 10000, 13000, 700
TAIL_ONES = 4000
FILL_VALUES = (0x00, 0xFF, 0x30)


def crc16(data):
    c = 0xFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ (0x8408 if c & 1 else 0)
    return c


def trailer_for(image):
    assert len(image) == IMAGE_SIZE
    return struct.pack('<112H', *[crc16(image[i:i + 1024]) for i in range(0, IMAGE_SIZE, 1024)])


def _bits_from_wav(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as f:
        if f.getframerate() != 44100 or f.getsampwidth() != 2 or f.getnchannels() != 1:
            raise ValueError('expected 44.1 kHz 16-bit mono WAV')
        pcm = np.frombuffer(f.readframes(f.getnframes()), dtype='<i2')
    s = pcm > 0
    edges = np.flatnonzero(s[1:] != s[:-1]) + 1
    runs = np.diff(np.r_[0, edges, len(pcm)])
    if len(runs) % 2 or not np.all(runs[::2] == runs[1::2]) or not set(np.unique(runs)) <= {5, 10}:
        raise ValueError('not a volca update signal (unexpected half-cycle lengths)')
    return (runs[::2] == 5).astype(np.uint8)


def decode(wav_bytes):
    """Return (header32, image, trailer224). Raises on any frame/checksum error."""
    bits = _bits_from_wav(wav_bytes)
    take = lambda p, n: np.packbits(bits[p:p + 8 * n], bitorder='little').tobytes()
    p = 0
    header = None
    image = bytearray()
    trailer = None
    while p < len(bits):
        while p < len(bits) and bits[p] == 1:
            p += 1
        if p >= len(bits):
            break
        p += 1
        marker = take(p, 1)[0]
        if header is None:
            r = take(p, 34)
            if r[0] != 0xA9 or sum(r[1:33]) & 0xFF != r[33]:
                raise ValueError('bad header frame')
            header = r[1:33]
            p += 8 * 34
        elif marker == 0x4E:
            r = take(p, 3)
            if r[1] ^ r[2] != 0xFF:
                raise ValueError('bad fill frame')
            image += bytes([r[1]]) * 512
            p += 8 * 3
        elif marker == 0xA9 and len(image) == IMAGE_SIZE:
            r = take(p, 1 + TRAILER_SIZE + 1)
            if sum(r[1:-1]) & 0xFF != r[-1]:
                raise ValueError('bad trailer frame')
            trailer = r[1:-1]
            p += 8 * len(r)
        elif marker == 0xA9:
            r = take(p, 517)
            if r[513:516] != b'UUU' or sum(r[1:513]) & 0xFF != r[516]:
                raise ValueError('bad data frame at image offset 0x%x' % len(image))
            image += r[1:513]
            p += 8 * 517
        else:
            raise ValueError('unknown frame marker 0x%02x' % marker)
    if header is None or len(image) != IMAGE_SIZE or trailer is None:
        raise ValueError('incomplete update file')
    return bytes(header), bytes(image), bytes(trailer)


def _frames(header, image, trailer):
    yield IDLE_HEADER, b'\xA9' + header + bytes([sum(header) & 0xFF])
    first = True
    for at in range(0, IMAGE_SIZE, 512):
        blk = image[at:at + 512]
        if blk == bytes([blk[0]]) * 512 and blk[0] in FILL_VALUES:
            pk = bytes([0x4E, blk[0], blk[0] ^ 0xFF])
        else:
            pk = b'\xA9' + blk + b'UUU' + bytes([sum(blk) & 0xFF])
        yield (IDLE_FIRST if first else IDLE), pk
        first = False
    yield IDLE, b'\xA9' + trailer + bytes([sum(trailer) & 0xFF])


def encode(header, image, trailer=None):
    """Return WAV bytes. Trailer CRCs are computed from the image if not given."""
    if trailer is None:
        trailer = trailer_for(image)
    chunks = []
    for idle, pk in _frames(header, image, trailer):
        chunks += [np.ones(idle, np.uint8), np.zeros(1, np.uint8),
                   np.unpackbits(np.frombuffer(pk, np.uint8), bitorder='little')]
    chunks.append(np.ones(TAIL_ONES, np.uint8))
    bits = np.concatenate(chunks)
    lengths = np.repeat(np.where(bits == 1, 5, 10), 2)
    starts = np.r_[0, np.cumsum(lengths[:-1])]
    ends = starts + lengths - 1
    sign = np.where(np.arange(len(lengths)) % 2 == 0, 1, -1).astype(np.int16)
    pcm = np.repeat(sign * 32767, lengths).astype('<i2')
    pcm[starts] = sign * 28672
    pcm[ends] = sign * 10752
    out = io.BytesIO()
    with wave.open(out, 'wb') as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(44100)
        f.writeframes(pcm.tobytes())
    return out.getvalue()
