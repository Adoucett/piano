"""Style engine + master clock + FluidSynth backing band.

Phase 4 components:

- ``soundfont_loader``: locate / download GeneralUser GS SF2.
- ``fluidsynth_player``: thin wrapper around pyFluidSynth for bass + drums.
- ``master_clock``: asyncio bar-by-bar dispatcher.
- ``style_base``: shared ``StyleEvent`` dataclass + voicing helpers.
- ``style_*``: per-style ``events_for_bar`` modules (swing, bossa, latin,
  funk, ballad, uptempo, waltz).
- ``style_engine``: name → module dispatch + iRealPro string mapping.
"""
