#!/usr/bin/env python3
"""Build the modded volca nubass update WAV from YOUR copy of KORG's 1.07 updater.

    python3 -m nubass_mod.build volca_nubass_sys_0107.wav [-o volca_nubass_sys_0115.wav]

The input may also be KORG's updater .zip. Nothing from KORG is stored in this
repository; the patches below are our own code, applied to your file locally.
"""
import argparse
import hashlib
import json
import os
import struct
import sys
import zipfile

from . import wavcodec

HERE = os.path.dirname(os.path.abspath(__file__))
APP_BASE = 0x0800C000      # flash address of image offset 0x8000
APP_START, APP_END = 0x8000, 0x1C000
CHECKSUM_WORD = 0x0801FFEE  # free halfword we use to keep the app's 16-bit sum at 0
HEADER_VERSION = 22         # header bytes 22..23 = major, minor
APP_VERSION = 0x800E        # image bytes = major, minor


def img_off(addr):
    return addr - APP_BASE + APP_START


def read_input(path):
    if path.lower().endswith('.zip'):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith('.wav')]
            if len(names) != 1:
                sys.exit('zip must contain exactly one .wav')
            return z.read(names[0])
    with open(path, 'rb') as f:
        return f.read()


def build(wav_in, patch_file):
    meta = json.load(open(patch_file))
    sha_in = hashlib.sha256(wav_in).hexdigest()
    if sha_in != meta['base_wav_sha256']:
        sys.exit('Input is not the KORG volca nubass 1.07 updater WAV this mod was made for\n'
                 '  expected sha256 %s\n  got      %s' % (meta['base_wav_sha256'], sha_in))
    header, image, trailer = wavcodec.decode(wav_in)
    if wavcodec.trailer_for(image) != trailer:
        sys.exit('input trailer CRCs do not match its image (corrupt input?)')
    if hashlib.sha256(image).hexdigest() != meta['base_image_sha256']:
        sys.exit('decoded image does not match the expected 1.07 image')
    img = bytearray(image)
    for p in meta['patches']:
        o = img_off(int(p['addr'], 16))
        b = bytes.fromhex(p['bytes'])
        img[o:o + len(b)] = b
    major, minor = meta['version']
    hdr = bytearray(header)
    hdr[HEADER_VERSION:HEADER_VERSION + 2] = bytes([major, minor])
    img[APP_VERSION:APP_VERSION + 2] = bytes([major, minor])
    cw = img_off(CHECKSUM_WORD)
    img[cw:cw + 2] = b'\0\0'
    s = sum(struct.unpack_from('<%dH' % ((APP_END - APP_START) // 2), img, APP_START)) & 0xFFFF
    img[cw:cw + 2] = struct.pack('<H', (-s) & 0xFFFF)
    wav_out = wavcodec.encode(bytes(hdr), bytes(img))
    # self-check: decode what we wrote and run the same checks the volca's updater runs
    h2, i2, t2 = wavcodec.decode(wav_out)
    assert h2 == bytes(hdr) and i2 == bytes(img) and t2 == wavcodec.trailer_for(i2)
    assert sum(struct.unpack_from('<%dH' % ((APP_END - APP_START) // 2), i2, APP_START)) & 0xFFFF == 0
    assert i2[:APP_START] == image[:APP_START], 'bootloader region must be untouched'
    return wav_out, meta


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help="KORG's volca_nubass_sys_0107.wav (or the updater .zip)")
    ap.add_argument('-o', '--output', default=None)
    ap.add_argument('--patches', default=os.path.join(HERE, 'patches_1_15.json'))
    a = ap.parse_args()
    wav_out, meta = build(read_input(a.input), a.patches)
    major, minor = meta['version']
    out = a.output or 'volca_nubass_sys_%02d%02d.wav' % (major, minor)
    with open(out, 'wb') as f:
        f.write(wav_out)
    sha = hashlib.sha256(wav_out).hexdigest()
    print('wrote %s (%d bytes)' % (out, len(wav_out)))
    print('sha256 %s %s' % (sha, '(matches reference build)' if sha == meta.get('result_wav_sha256') else '(DIFFERS from reference build!)'))


if __name__ == '__main__':
    main()
