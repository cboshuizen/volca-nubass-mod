#!/usr/bin/env python3
"""Emulator checks for the mod (Unicorn). Uses YOUR copy of KORG's 1.07 updater.

    pip install unicorn numpy
    python3 dev/test_emulator.py /path/to/volca_nubass_sys_0107.wav

Checks:
  1. the rewritten accent-randomize routine behaves exactly like stock (random RAM states)
  2. with no CC5/CC51 received, the accent function behaves exactly like stock
  3. CCs other than 5/51 have exactly the stock effect; CC5/CC51 are stored
  4. MIDI velocity -> accent levels
  5. glide: untouched == stock; with CC5 the time in ms is independent of call rate
"""
import os
import random
import sys

import numpy as np
from unicorn import UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R9, UC_ARM_REG_SP

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from nubass_mod import build, wavcodec  # noqa: E402

STOP = 0x08030000


def mk(img, ram=None):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mu.mem_map(0x08000000, 0x40000)
    mu.mem_write(0x08000000, img[:0x4000])
    mu.mem_write(0x0800C000, img[0x8000:0x1C000])
    mu.mem_write(STOP, b'\xfe\xe7')
    mu.mem_map(0x20000000, 0x20000)
    if ram:
        mu.mem_write(0x20000000, ram)
    mu.mem_map(0x40000000, 0x100000)
    mu.mem_map(0xE0000000, 0x100000)
    mu.reg_write(UC_ARM_REG_SP, 0x2000FE00)
    return mu


def call(mu, addr, r0=0, r1=0, r9=None):
    mu.reg_write(UC_ARM_REG_R0, r0); mu.reg_write(UC_ARM_REG_R1, r1)
    if r9 is not None:
        mu.reg_write(UC_ARM_REG_R9, r9)
    mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    mu.emu_start(addr | 1, STOP, count=3000000)


rd = lambda mu, a, n=1: int.from_bytes(mu.mem_read(a, n), 'little')
wr = lambda mu, a, v, n=1: mu.mem_write(a, int(v).to_bytes(n, 'little'))
RAM = lambda mu: bytes(mu.mem_read(0x20000000, 0xB800))
PERIPH = lambda mu: bytes(mu.mem_read(0x40000000, 0x30000))


def rand_ram(seed):
    random.seed(seed)
    r = bytearray(random.getrandbits(8) for _ in range(0x10000))
    for i in range(16):
        r[0x4D3C + 0x1C + i] = random.choice([0, 0, 0, 1, 1, 2])
    r[0xB800:0xB802] = b'\x00\x00'   # mod vars invalid unless a test sets them
    return bytes(r)


def check(name, ok):
    print(('PASS ' if ok else 'FAIL ') + name)
    return ok


def main():
    raw = open(sys.argv[1], 'rb').read()
    _, stock, _ = wavcodec.decode(raw)
    out, _ = build.build(raw, os.path.join(os.path.dirname(__file__), '..', 'nubass_mod', 'patches_1_15.json'))
    _, mod, _ = wavcodec.decode(out)
    ok = True

    bad = 0
    for t in range(200):
        ram = rand_ram(t)
        r = []
        for img in (stock, mod):
            mu = mk(img, ram); call(mu, 0x08012FA4, r0=t % 2)
            # the only real caller (0x08010C3A) passes r0=1, where r0 is re-set before return;
            # with r0=0 only the (unused) return value may differ, so compare r0 only for r0=1
            r.append((RAM(mu), mu.reg_read(UC_ARM_REG_R0) if t % 2 else None))
        bad += r[0] != r[1]
    ok &= check('1. accent-randomize routine identical to stock (200 random states, both paths): %d mismatches' % bad, bad == 0)

    bad = 0
    for t in range(200):
        ram = rand_ram(1000 + t); lvl = t % 3; knob = (t * 37) % 256
        r = []
        for img in (stock, mod):
            mu = mk(img, ram); wr(mu, 0x20004742, knob, 2); call(mu, 0x0800E890, lvl)
            r.append((RAM(mu), PERIPH(mu)))
        bad += r[0] != r[1]
    ok &= check('2. accent function identical to stock with no CC sent (200 cases): %d mismatches' % bad, bad == 0)

    def cc(img, num, val):
        mu = mk(img, rand_ram(7))
        wr(mu, 0x2000400C, 1); wr(mu, 0x200045A5, 0xB0); wr(mu, 0x200045A6, num); wr(mu, 0x200045A7, val); wr(mu, 0x200045A8, 0)
        call(mu, 0x0800CA98)
        return mu
    diff = [n for n in list(range(40, 51)) + [1, 7, 60, 74, 120, 127]
            if RAM(cc(stock, n, 77)) != RAM(cc(mod, n, 77)) or PERIPH(cc(stock, n, 77)) != PERIPH(cc(mod, n, 77))]
    m5, m51 = cc(mod, 5, 100), cc(mod, 51, 90)
    ok &= check('3. other CCs unchanged %s; CC5 stored %d; CC51 stored %d' % (diff or '', rd(m5, 0x2000B802), rd(m51, 0x2000B803)),
                not diff and rd(m5, 0x2000B802) == 100 and rd(m51, 0x2000B803) == 90)

    lv = {}
    for mode, vel in ((3, 127), (4, 100), (4, 110), (4, 119), (4, 120), (4, 127)):
        mu = mk(mod); wr(mu, 0x2000936A, vel); wr(mu, 0x20004742, 200, 2); call(mu, 0x0801FFC4, r9=mode)
        lv[(mode, vel)] = rd(mu, 0x20004771)
    ok &= check('4. velocity accent: keyboard 127->%d, MIDI 100->%d 110->%d 119->%d 120->%d 127->%d' % tuple(lv.values()),
                list(lv.values()) == [0, 0, 1, 1, 2, 2])

    def glide(img, v, ms_per_call, valid=True):
        mu = mk(img); wr(mu, 0x200091E9, 0); V = 0x2000937A
        for o, val in ((0xC, 4), (0, 0x3C00), (2, 0x3C00), (4, 6144), (6, 6144), (8, 72), (0xA, 72)):
            wr(mu, V + o, val, 1 if o == 0xC else 2)
        wr(mu, 0x20009359, 0); wr(mu, 0x2000B800, 0xA55A if valid else 0, 2); wr(mu, 0x2000B802, v)
        t, ts, os_ = 0.0, [], []
        while t < 4000:
            wr(mu, 0x20009BC8, int(50000 + t), 4); call(mu, 0x080166F8)
            x = rd(mu, V + 4, 2); ts.append(t); os_.append(x / 256)
            if x == 0 and rd(mu, V + 8, 2) == 0:
                break
            t += ms_per_call
        ts, os_ = np.array(ts), np.array(os_); r = (os_ > 0.3) & (os_ < 20)
        tau = -1 / np.polyfit(ts[r], np.log(os_[r]), 1)[0] if r.sum() > 3 else 0.0
        return tau, ts[-1], rd(mu, 0x20004032, 2)
    same = all(glide(stock, 0, r, False)[1] == glide(mod, 0, r, False)[1] for r in (0.45, 1.76))
    rows = [(v,) + tuple(round(glide(mod, v, r)[0], 1) for r in (0.45, 1.76)) for v in (48, 64, 96, 127)]
    landed = all(glide(mod, v, 1.0)[2] == 0x3C00 for v in (0, 64, 127))
    indep = all(abs(a - b) / max(a, b) < 0.2 for _, a, b in rows)
    ok &= check('5. glide: untouched==stock %s; tau ms (CC5: quiet / busy MIDI) %s; lands on pitch %s'
                % (same, rows, landed), same and landed and indep)
    print('ALL PASS' if ok else 'SOME CHECKS FAILED')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
