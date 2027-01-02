# Charter & Cinders: first playable slice audio

Original synthesised sounds. Use the OGG files in the game; the 24-bit WAV files are masters.
All files are 44.1 kHz. OGG Vorbis quality 5. Short effects are mono; the death sting and ambience are stereo.

| File | Duration | Sample peak | True peak | Integrated loudness | Intended use |
|---|---:|---:|---:|---:|---|
| `sfx_hit.ogg` | 0.25 s | -2.8 dBFS | -2.8 dBTP | n/a (too short) | Melee hit; choose randomly among the three hit sounds. |
| `sfx_hit.wav` | 0.25 s | -3.0 dBFS | -3.0 dBTP | n/a (too short) | Melee hit; choose randomly among the three hit sounds. |
| `sfx_hit_2.ogg` | 0.26 s | -3.0 dBFS | -3.0 dBTP | n/a (too short) | Melee hit variation: slightly lower pitch and slower decay. |
| `sfx_hit_2.wav` | 0.26 s | -3.0 dBFS | -3.0 dBTP | n/a (too short) | Melee hit variation: slightly lower pitch and slower decay. |
| `sfx_hit_3.ogg` | 0.24 s | -3.2 dBFS | -3.2 dBTP | n/a (too short) | Melee hit variation: slightly higher pitch and different slash timing. |
| `sfx_hit_3.wav` | 0.24 s | -3.0 dBFS | -3.0 dBTP | n/a (too short) | Melee hit variation: slightly higher pitch and different slash timing. |
| `sfx_pickup.ogg` | 0.30 s | -2.8 dBFS | -2.8 dBTP | n/a (too short) | Gathering or picking up a resource. |
| `sfx_pickup.wav` | 0.30 s | -3.0 dBFS | -3.0 dBTP | n/a (too short) | Gathering or picking up a resource. |
| `sting_death.ogg` | 3.30 s | -5.0 dBFS | -5.0 dBTP | -16.1 LUFS | Character death, for the obituary and heir succession. |
| `sting_death.wav` | 3.30 s | -4.9 dBFS | -4.9 dBTP | -16.0 LUFS | Character death, for the obituary and heir succession. |
| `amb_local.ogg` | 30.00 s | n/a | -7.3 dBTP | -20.0 LUFS | Background on the local map; play with looping enabled. |
| `sting_sell.ogg` | 0.60 s | n/a | n/a | n/a | Successful Sell in the settlement. |
| `sting_buy.ogg` | 0.60 s | n/a | n/a | n/a | Successful Buy in the settlement. |
| `sting_marriage.ogg` | 2.80 s | n/a | n/a | n/a | Wedding, when a marriage succeeds. |
| `sting_birth.ogg` | 2.30 s | n/a | n/a | n/a | A child is born. Play at about 80% volume. |

The death sting is in D minor. amb_local is a continuous 30-second loop; do not add silence, fades or gaps between repeats. Missing files fail silently.

Regenerate with python3 generate_slice_audio.py. Requires numpy, scipy, FluidSynth, sox, ffmpeg and the FluidR3_GM soundfont (MIT licence), used for harp, lute and strings.
