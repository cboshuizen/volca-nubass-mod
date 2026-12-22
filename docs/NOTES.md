# Technical notes (volca nubass system 1.07)

These are reverse-engineering notes. Addresses are flash addresses unless stated
otherwise. No KORG code is reproduced here.

## Update audio format
See `nubass_mod/wavcodec.py`. In short: 44.1 kHz FSK (half-cycles of 5 or 10 samples),
LSB-first bytes, idle runs of 1 bits between frames.
- Header frame: `A9` + 32 bytes + sum8.
- Data frames: `A9` + 512 bytes + `55 55 55` + sum8.
- Fill frames: `4E v ~v`.
- Final frame: a 224-byte trailer + sum8. The trailer is 112 CRC-16s (reflected poly 0x8408,
  init 0xFFFF), one per KiB of the 0x1C000-byte image.

The encoder rebuilds KORG's 1.07 WAV byte-for-byte from the decoded image.

## Image layout (STM32F4, Cortex-M4, 64 KB RAM)
| Image offset | Flash / RAM | Contents |
|---|---|---|
| 0x0000–0x4000 | 0x08000000 | startup, vector table, HAL; calls into the app |
| 0x4004–0x7AAC | RAM 0x20000000 | updater (copied to RAM in update mode) |
| 0x8000–0x1C000 | 0x0800C000 | app; header `KORG 2C …`, version at +0xE/+0xF, 16-bit LE sum of the section = 0 |
| | 0x0801DE74–0x0801FE7C | **panel-chip firmware** (P0.09, mostly ASCII '0'); the bootloader reflashes the panel from it. Don't touch. |
| | 0x0801FE94–0x0801FFC4 | .data init image |
| | 0x0801FFC4–0x0801FFF0 | 44 free bytes (we use them) |

RAM: .bss ends at 0x20009EB0, the heap runs to 0x2000A6B0 (malloc is used) and the stack
top is 0x20010000. HAL `uwTick` (ms) is at 0x20009BC8.

## Updater checks
- The header must start with `KORG SYSTEM FILE`.
- The **version must be strictly higher** than the one in flash at 0x0800C00E/F (E.UEr).
  The whole image is written first, then the trailer CRCs are checked (E.CrC). A failed
  CRC can therefore still bump the stored version.
- Error strings: EDEC EHDR EDID ETYP EVER EDAT ESUM ECRC EOTH.
- Update mode: power on holding FUNC + PLAY. The version display (power on holding REC)
  is hard-coded in stock (`movw r1,#0x107` ×3, shown as major.minor in decimal).

## App internals we used
- **MIDI**:
  - Dispatch at 0x0800CACC.
  - Note-on 0x08016F34 stores the velocity at RAM 0x2000936A, then calls the MIDI voice
    trigger 0x0801657C.
  - CCs 40–50 go through a table at 0x080192DD; any other CC is ignored.
- **Voice trigger** 0x08015D18 (r1/sb = source: 4 MIDI, 3 panel keyboard):
  - It calls "accent off" (0x080125E4) for a new note.
  - Legato (the same source still held) sets up a glide instead: pitch offset at
    0x2000937E and a 72-tick counter at 0x20009382.
- **Accent**:
  - Pattern byte +0x1C+step = accent level 0/1/2.
  - 0x0800E890(level) scales the ACCENT knob (level 1 = half, 2 = full) and drives the
    accent output.
  - Sequencer playback applies the step's level through 0x080125C8.
- **Glide**: the tick routine at 0x080168F6 multiplies the offset by 0xE2F1/65536 per call.
  It's called from the clock handler 0x08013DE8, at a rate that depends on how busy the main
  loop is (measured ≈ 0.45 ms per call with quiet MIDI, ≈ 1–1.8 ms during dense CC streams).
  So **stock slide time varies with MIDI traffic**. The mod makes it time-based.
- **Transport state** 0x200091E9 (0 stopped, 1 REC armed, 2 playing, 3 playing+REC):
  - Legato and slides only work in 0/1.
  - MIDI Start/Continue/Stop change it, and a MIDI note-on while REC is armed starts the
    sequencer. That explains "slides randomly stop working": stop the sequencer.

## Measured slide times (1.15, stepped CC5, two-octave slide)
| CC5 | measured τ | emulator |
|---|---|---|
| 64 | settles in ~2 ms | 3 ms |
| 96 | 35 ms | 40 ms |
| 127 | 274 ms (to within 50 cents ≈ 1.0 s) | 291 ms |


## Mistakes worth not repeating
- A function looked unused because nothing in the *app* called it, but the startup code at
  0x0800141E/0x0800145A did (it's part of the main loop). Overwriting it broke the
  sequencer. Always search branches and pointers in **all** regions.
- Keystone silently mis-assembles labels named like registers (`S1`, `D2` …), and
  mis-encoded one `bne.w`. Disassemble everything you assemble.
- Free space here came from rewriting two fully unrolled 16-step blocks in the
  accent-randomize routine (0x08012FA4) as loops. They were proven equivalent in emulation
  before use.
