# volca nubass mod (unofficial) — MIDI accent, slide time & accent sweep

An unofficial firmware **patch** for the KORG volca nubass, applied on top of KORG's own
system 1.07. It adds:

| Feature | How to use it |
|---|---|
| **Accent over MIDI**, two levels | Note velocity **110–119** = accent (same as the step ACCENT button), **120–127** = strong accent (accent level 2, ~2× the depth). Below 110 = no accent. The panel keyboard and the sequencer are unchanged. |
| **Slide time on CC5** | **0** = instant, **64** = stock, **127** ≈ 300 ms glide time constant (~1 s to fully settle). Timed in milliseconds, so it doesn't depend on tempo or MIDI traffic. Applies to MIDI legato, keyboard and sequencer slides. |
| **303-style accent sweep on CC51** | **0** = off (stock). Higher = consecutive accented notes build up like the TB-303's accent capacitor; unaccented notes drain it. Leave the ACCENT knob below max so the sweep has room. |
| Version display | Power on holding REC: shows **1.15** (stock always shows 1.07). |

Both CCs reset to stock after power-off, so send them at the start of a song. Overlapping
(legato) MIDI notes slide, as in stock.

**This repository contains no KORG firmware, no KORG update WAV and no prebuilt modified
firmware.** You supply KORG's official 1.07 updater yourself; the build script checks it by
SHA-256, applies our patches locally and writes the update WAV for your own unit.

> ⚠️ Unofficial and unsupported by KORG. Installing modified firmware may void your
> warranty. It has been tested on one unit. Use at your own risk. KORG and volca are
> trademarks of KORG Inc.; this project is not affiliated with or endorsed by KORG.

## Build

You need Python 3.8+ and numpy (`pip install numpy`), plus KORG's
`volca_nubass_updater_0107.zip` (from KORG's volca nubass download page).

```
git clone https://github.com/cboshuizen/volca-nubass-mod
cd volca-nubass-mod
pip install -r requirements.txt
python3 -m nubass_mod.build /path/to/volca_nubass_updater_0107.zip
```

This writes `volca_nubass_sys_0115.wav` and prints its SHA-256, which should say
`(matches reference build)`.

### Building with Claude (or another AI assistant)

Give your assistant this repository and your own copy of KORG's 1.07 updater zip, and ask
it to "build the volca nubass 1.15 update following CLAUDE.md". It runs the same
build and checks the result. `CLAUDE.md` has the exact steps.

## Install

Same as an official KORG update:

1. Connect your player's output to **SYNC IN**, with the cable **fully inserted**.
2. Hold **FUNC + PLAY** while powering on; the display shows "UPdt".
3. Play `volca_nubass_sys_0115.wav` **from 0:00**. Turn EQ, effects and enhancements off, mute
   notifications and keep the volume up. Never play it through speakers or headphones.
4. Wait for "End.", then power off and on.

**Errors:**
- `E.UEr`: the version isn't higher than what's installed (the updater only accepts newer versions).
- `E.dAt`: a frame arrived garbled, usually a loose cable or a notification sound.
- `E.CrC`: a checksum failed.

A failed update leaves the unit bootable; just retry.

**Going back to stock:** KORG's own 1.07 WAV will be refused because the version must
go up. Build an unmodified image with a higher version number instead (not included yet;
open an issue).

## How it works (short)

- `nubass_mod/wavcodec.py` decodes and encodes the volca update audio format (FSK, framed,
  checksummed, CRC-16 trailer). The format is documented in that file and in `docs/`.
- `nubass_mod/patches_1_15.json` holds the patch list: 10 small ranges, 471 bytes of our own
  Thumb-2 code and table data at fixed addresses in the 1.07 app. The bootloader, updater and
  panel-chip firmware are untouched.
- `dev/assemble.py` holds the assembly source of every patch and regenerates the JSON
  (needs `keystone-engine`, `capstone`).
- `dev/test_emulator.py` runs the stock and modded code side by side in an emulator
  (Unicorn) and checks they behave identically where they should.

`docs/NOTES.md` covers the firmware layout, the updater's checks, the functions we hooked,
what we measured and the mistakes to avoid.

## Credits

This builds on work by others in the volca modding community:

- **mongio — [stromboli-fm2](https://github.com/mongio/stromboli-fm2)**: alternative
  firmware for the volca FM2. Its tooling showed how the volca update audio is framed and
  how to rebuild a byte-identical updater; our decoder and encoder follow the same approach.
- **hj-oja — [vdcf](https://github.com/hj-oja/vdcf)** (hj Firmware for the volca drum),
  which showed velocity-driven accent on a volca and inspired this project.
- **mpasserini — [volca-bass-custom-firmware](https://github.com/mpasserini/volca-bass-custom-firmware)**:
  custom firmware for the volca bass, an earlier proof that these units can be patched safely.
- **pajen**: the unofficial volca FM and volca sample firmwares, which pioneered
  volca firmware modding.
- Tools: [Capstone](https://www.capstone-engine.org/), [Keystone](https://www.keystone-engine.org/),
  [Unicorn](https://www.unicorn-engine.org/).

Reverse engineering and patches by Chris Boshuizen, with Claude (Anthropic).

## License

The code in this repository is MIT licensed (see `LICENSE`). It does not include, and
the license does not cover, any KORG firmware or software.
