# Instructions for an AI assistant building this mod

The user will give you this repository and their own copy of KORG's official volca nubass
**1.07** updater (`volca_nubass_updater_0107.zip`, or the `volca_nubass_sys_0107.wav` inside).

1. Install the build dependency: `pip install numpy` (only numpy is needed to build).
2. Run: `python3 -m nubass_mod.build <path to the user's zip or wav>`.
3. Confirm the output says `sha256 ... (matches reference build)`. If it says DIFFERS, or the
   build refuses the input (wrong SHA-256), stop and tell the user; don't work around it.
   The input must be the unmodified KORG 1.07 file.
4. Give the user the resulting `volca_nubass_sys_0115.wav` and the install steps from
   README.md (FUNC+PLAY at power-on, cable fully inserted in SYNC IN, play from 0:00, no
   EQ or notifications).

Rules:
- Don't commit or redistribute the KORG WAV or the built WAV. The user builds it for their own unit.
- Don't edit `patches_1_15.json` by hand. Changes go in `dev/assemble.py` (assembly source)
  and are checked with `dev/test_emulator.py` (`pip install keystone-engine capstone unicorn`).
- When adding code, never write into a region without proving it unused. Callers from the
  bootloader region (0x08000000–0x08004000) count too (see docs/NOTES.md, "mistakes").
- Never touch image offsets 0x0000–0x8000 (bootloader and updater) or the panel-chip
  firmware blob at 0x0801DE74–0x0801FE7C.
