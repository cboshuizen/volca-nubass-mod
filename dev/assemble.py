#!/usr/bin/env python3
"""Developer tool: re-assemble every patch from source and regenerate
nubass_mod/patches_1_15.json.

    pip install keystone-engine capstone numpy
    python3 dev/assemble.py /path/to/volca_nubass_sys_0107.wav [--write]

Needs YOUR copy of KORG's 1.07 updater only to check that each patch site still
contains the instruction we expect before we replace it. Without --write it
just compares the result with the shipped patch file.

All addresses are flash addresses (app base 0x0800C000 = image offset 0x8000).
"""
import json
import os
import struct
import sys

import capstone
from keystone import KS_ARCH_ARM, KS_MODE_THUMB, Ks

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from nubass_mod import wavcodec  # noqa: E402

ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)
NOP = b'\x00\xbf'


def asm(src, addr):
    # NB: never name a label like a register (s1, d2, q0 ...): keystone silently mis-assembles.
    return bytes(ks.asm(src, addr)[0])


def off(addr):
    return addr - 0x0800C000 + 0x8000


# --------------------------------------------------------------------------
# RAM used by the mod (unreferenced RAM between heap end 0x2000A6B0 and stack)
#   0x2000B800 u16 magic 0xA55A (vars valid; set on first CC5/CC51)
#   0x2000B802 u8  CC5  slide time   (default 64)
#   0x2000B803 u8  CC51 accent sweep (default 0)
#   0x2000B804 u8  sweep "capacitor" state S
#   0x2000B806 u16 last glide step time (ms, low 16 bits of HAL uwTick)
# --------------------------------------------------------------------------

# 1) MIDI velocity -> accent 0/1/2, in the free 44 bytes at 0x0801FFC4.
#    Called from the voice trigger (0x08015DB2) instead of "accent off".
#    sb (r9) == 4 means the note came from MIDI; anything else keeps accent off.
VEL_ACCENT = (0x0801FFC4, """
push {r4,lr}
movs r0,#0
cmp.w sb,#4
bne va_skip
movw r3,#0x936a        @ last MIDI note-on velocity
movt r3,#0x2000
ldrb r1,[r3]
adds r1,#18            @ 110 -> 128
lsrs r0,r1,#7          @ +1 if vel >= 110
subs r1,#10            @ 120 -> 128
add.w r0,r0,r1,lsr #7  @ +1 if vel >= 120
va_skip:
bl 0x800e890           @ set accent level (hooked below for the sweep)
movs r0,#1
bl 0x800edd8
pop {r4,pc}
""")

# 2) Accent-amount function 0x0800E890 replaced (same logic) + 303-style sweep.
ACCENT = (0x08013100, """
push {r3,r4,r5,lr}
mov r5,r0
movw r3,#0x473e
movt r3,#0x2000
ldrh r4,[r3,#4]        @ ACCENT knob amount
cbz r0,ac_zero
cmp r0,#1
it eq
asreq r4,r4,#1         @ level 1 = half amount
b ac_have
ac_zero:
movs r4,#0
ac_have:
movw r3,#0xb800
movt r3,#0x2000
ldrh r2,[r3]
movw r1,#0xa55a
cmp r2,r1
bne ac_apply           @ no CC received yet -> exactly stock
ldrb r2,[r3,#4]        @ S
cbz r5,ac_discharge
ldrb r1,[r3,#3]        @ CC51
mul r1,r1,r2
lsrs r1,r1,#7
beq ac_noboost
add r4,r4,r1           @ amount += S*CC51/128
cmp r4,#255
it hi
movhi r4,#255
ac_noboost:
rsb r1,r2,#255
add r2,r2,r1,lsr #1    @ charge: S += (255-S)/2
strb r2,[r3,#4]
b ac_apply
ac_discharge:
lsrs r2,r2,#1          @ unaccented note: S /= 2
strb r2,[r3,#4]
ac_apply:
mov r0,r4
bl 0x800ec74
mov r0,r5
bl 0x800ec80
mov r1,r4
mov r0,r5
bl 0x800f198
movw r3,#0x4756
movt r3,#0x2000
ldrb r3,[r3]
cbz r3,ac_tail
pop {r3,r4,r5,pc}
ac_tail:
mov r0,r4
pop.w {r3,r4,r5,lr}
b.w 0x800ecf0
""")

# 3) MIDI CC hook (CC lookup at 0x0800CB46): store CC5 / CC51, else continue.
CC = (0x08013180, """
cmp r1,#5
beq cc_store
cmp r1,#51
beq cc_store
movw r4,#0x92dd        @ replaced instruction: CC table address
movt r4,#0x0801
movs r3,#0             @ replaced instruction
b.w 0x800cb4a
cc_store:
movw r3,#0xb800
movt r3,#0x2000
ldrh r0,[r3]
movw r4,#0xa55a
cmp r0,r4
beq cc_ready
strh r4,[r3]           @ first CC: init vars
movs r0,#64
strb r0,[r3,#2]
movs r0,#0
strb r0,[r3,#3]
strb r0,[r3,#4]
cc_ready:
ldrb r0,[r2,#2]        @ CC value
cmp r1,#5
ite eq
strbeq r0,[r3,#2]
strbne r0,[r3,#3]
b.w 0x800cad6
""")

# 4) Slide: per-ms glide factor from CC5, at the glide step 0x080168F6.
#    f^n for the n ms since the last step (HAL uwTick 0x20009BC8), skip if n == 0.
SLIDE_TABLE_ADDR = 0x080131C4
TAU0, TAU64, TAU127 = 0.5, 3.6, 550.0   # ms (table target; see README for measured values)


def slide_table():
    def tau(v):
        return TAU0 * (TAU64 / TAU0) ** (v / 64) if v <= 64 else TAU64 * (TAU127 / TAU64) ** ((v - 64) / 63)
    return [max(1, min(65535, round(65536 / tau(16 * i)))) for i in range(9)]


SLIDE_SRC = """
push {r0,r1,r2}
movw r3,#0xb800
movt r3,#0x2000
ldrh r0,[r3]
movw r1,#0xa55a
cmp r0,r1
bne sl_stock
movw r1,#0x9bc8        @ HAL uwTick (ms)
movt r1,#0x2000
ldr r1,[r1]
ldrh r0,[r3,#6]
strh r1,[r3,#6]
subs r0,r1,r0
uxth r0,r0             @ n = ms since last step
cbz r0,sl_skip
cmp.w r8,#0x48         @ first step of a new glide counts as 1 ms
it hs
movhs r0,#1
usat r0,#6,r0
ldrb r2,[r3,#2]        @ CC5
lsrs r1,r2,#4
ADRLINE
add.w r3,r3,r1,lsl #1
ldrh r1,[r3]
ldrh r3,[r3,#2]
subs r3,r3,r1
and r2,r2,#15
mul r3,r3,r2
add.w r1,r1,r3,asr #4  @ interpolated d
rsb r1,r1,#0x10000     @ f per ms (Q16)
mov r3,r1
sl_pow:
subs r0,#1
beq sl_done
mul r3,r3,r1
lsrs r3,r3,#16
b sl_pow
sl_done:
cmp.w r8,#2            @ keep the 72-tick counter alive: glide ends when offset decays
it lo
movlo.w r8,#2
sl_ret:
pop {r0,r1,r2}
cmp r0,#1              @ re-create the flags the original code expects
b.w 0x80168fa
sl_stock:
movw r3,#0xe2f1        @ stock factor
b sl_ret
sl_skip:
pop {r0,r1,r2}
b.w 0x8016946
"""

# 5) Rewrite two unrolled 16-step blocks in the accent-randomize routine
#    0x08012FA4 as loops (verified equivalent in emulation) to free space.
COMPACT1 = (0x08012FAC, 0x0801304E, """
ldrh r3,[r6,#0xa]
bic r3,r3,#0x24
strh r3,[r6,#0xa]
sub sp,#0x24
mov r7,r0
movs r4,#0
movs r2,#0x1c
loop_a: ldrb r3,[r5,r2]
cbz r3,skip_a
adds r4,#1
skip_a: adds r2,#1
cmp r2,#0x2c
bne loop_a
b.w 0x801304e
""")
COMPACT2 = (0x080130E4, 0x080131DE, """
ldrh r3,[r6,#0xa]
movs r2,#0
loop_b: add r0,sp,#0x10
ldrb r0,[r0,r2]
cbnz r0,skip_b
bic r3,r3,#0x24
adds r1,r5,r2
strb r0,[r1,#0x1c]
skip_b: adds r2,#1
cmp r2,#16
bne loop_b
b.w 0x80131de
""")

# 6) Hook sites: (address, original instruction we expect, replacement)
SLIDE_AT = 0x08012FCC
HOOKS = [
    (0x08015DB2, 'bl 0x80125e4', 'bl 0x801ffc4'),        # voice trigger accent-off -> velocity accent
    (0x0800E890, None, 'b.w 0x8013100'),                 # accent amount -> ACCENT (function entry)
    (0x0800CB46, None, 'b.w 0x8013180'),                 # CC lookup -> CC hook
    (0x080168F6, 'movw r3,#0xe2f1', 'b.w 0x8012fcc'),    # glide factor -> SLIDE
]
VERSION_DISPLAY = [0x0800FB40, 0x0800FB7E, 0x0800FBEE]   # movw r1,#0x107 -> #0x10f ("1.15")


def build_image(stock):
    img = bytearray(stock)
    for start, end, src in (COMPACT1, COMPACT2):
        b = asm(src, start)
        img[off(start):off(end)] = b + NOP * ((end - start - len(b)) // 2)
    a = asm(ACCENT[1], ACCENT[0]); img[off(ACCENT[0]):off(ACCENT[0]) + len(a)] = a
    c = asm(CC[1], CC[0]); img[off(CC[0]):off(CC[0]) + len(c)] = c
    t = struct.pack('<9H', *slide_table()); img[off(SLIDE_TABLE_ADDR):off(SLIDE_TABLE_ADDR) + len(t)] = t
    tmp = asm(SLIDE_SRC.replace('ADRLINE', 'addw r3,pc,#0'), SLIDE_AT)
    apc = [i.address for i in md.disasm(tmp, SLIDE_AT) if i.mnemonic.startswith('add') and 'pc' in i.op_str][0]
    s = asm(SLIDE_SRC.replace('ADRLINE', 'addw r3,pc,#%d' % (SLIDE_TABLE_ADDR - ((apc + 4) & ~3))), SLIDE_AT)
    assert len(s) <= 0x0801304E - SLIDE_AT
    img[off(SLIDE_AT):off(SLIDE_AT) + len(s)] = s
    v = asm(VEL_ACCENT[1], VEL_ACCENT[0]); assert len(v) <= 0x0801FFEE - VEL_ACCENT[0]
    img[off(VEL_ACCENT[0]):off(VEL_ACCENT[0]) + len(v)] = v
    for at, expect, new in HOOKS:
        if expect:
            assert stock[off(at):off(at) + 4] == asm(expect, at), 'unexpected code at 0x%x' % at
        img[off(at):off(at) + 4] = asm(new, at)
    for at in VERSION_DISPLAY:
        assert stock[off(at):off(at) + 4] == asm('movw r1,#0x107', at)
        img[off(at):off(at) + 4] = asm('movw r1,#0x10f', at)
    return img


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    import hashlib
    raw = open(sys.argv[1], 'rb').read()
    _, stock, _ = wavcodec.decode(raw)
    img = build_image(stock)
    diff = [i for i in range(len(img)) if img[i] != stock[i]]
    ranges, st, pv = [], diff[0], diff[0]
    for i in diff[1:]:
        if i > pv + 16:
            ranges.append((st, pv + 1)); st = i
        pv = i
    ranges.append((st, pv + 1))
    patches = [{'addr': hex(s - 0x8000 + 0x0800C000), 'bytes': img[s:e].hex()} for s, e in ranges]
    pf = os.path.join(os.path.dirname(__file__), '..', 'nubass_mod', 'patches_1_15.json')
    meta = json.load(open(pf))
    same = meta['patches'] == patches
    print('patches regenerated: %d ranges, %d bytes; identical to shipped file: %s'
          % (len(patches), sum(len(p['bytes']) // 2 for p in patches), same))
    if '--write' in sys.argv:
        meta['patches'] = patches
        meta['base_wav_sha256'] = hashlib.sha256(raw).hexdigest()
        meta['base_image_sha256'] = hashlib.sha256(stock).hexdigest()
        json.dump(meta, open(pf, 'w'), indent=1)
        print('written', pf)


if __name__ == '__main__':
    main()
