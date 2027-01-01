# Charter & Cinders — Title Theme

Original instrumental title-screen theme, composed for this project. Nothing is taken from an existing melody.

## Musical facts

| | |
|---|---|
| Duration | 96.0 s (exactly 32 bars), designed to loop |
| Key / mode | D Dorian (D E F G A B C; the natural 6th, B, gives it the modal colour) |
| Tempo | 80 BPM, 4/4 (one bar = 3.0 s) |
| Loudness | −14.1 LUFS integrated, true peak about −1.1 dBTP, no clipping |
| Format | 44.1 kHz stereo; WAV is 24-bit PCM, MP3 is 256 kbps, OGG is Vorbis q7 (~190 kbps) |

## Structure

| Time | Bars | Section | What you hear |
|---|---|---|---|
| 0:00 – 0:12 | 1–4 | Intro | Quiet hurdy-gurdy drone and harp arpeggios; the harp sketches the theme's opening phrase in bars 3–4; cello enters in bar 3. |
| 0:12 – 0:36 | 5–12 | Main melody | The lute states the main theme (phrase A, bars 5–8) and its answer (phrase B, bars 9–12) over harp, cello and soft strings. Faint gear ticks creep in from bar 9. |
| 0:36 – 1:12 | 13–24 | Swell | Choir, low brass (trombone and tuba), anvil strikes on beats 1 and 3, gear ticks and brighter crystal shimmer enter. The lute takes the theme higher (bars 13–16), moves through a darker Am – Em – Bdim – Am sequence (bars 17–20), then restates phrase A (bars 21–24). |
| 1:12 – 1:36 | 25–32 | Outro | The lute winds the theme down onto D, brass and anvil drop away, choir and strings fade, and the harp echoes the theme's opening over the drone, settling back to the quiet intro texture. |
| 1:36 | — | Loop point | The end leads straight back into 0:00. |

Chord plan (one chord per bar):
- Intro: Dm Dm C Dm
- Melody: Dm C G Dm | Dm C G Dm
- Swell: Dm C G Dm | Am Em Bdim Am | Dm C G Dm
- Outro: Dm C G Dm | Dm C Dm Dm

## Instruments and layers

Rendered from MIDI with FluidSynth:
- **Lute** — GM 25, Acoustic Guitar (nylon), the main melody
- **Harp** — GM 47, Orchestral Harp, broken-chord accompaniment throughout, plus the theme's opening in the intro and outro
- **Cello** — GM 43, bass line
- **String Ensemble** — GM 49, soft pad from the melody section
- **Choir Aahs** — GM 53, wordless choir from the swell
- **Trombone** and **Tuba** — GM 58 and GM 59, low brass in the swell

Synthesised in numpy/scipy:
- **Hurdy-gurdy drone** — additive, buzzy D2 + A2 (+ D3) drone with a slow wheel ripple, present throughout and matched in level at the loop point
- **Anvil** — inharmonic metal-bar strikes with a hammer noise transient, on beats 1 and 3 from the swell into the early outro
- **Gear ticks** — short band-passed clicks on eighth notes, faint, from late in the melody section
- **Crystal shimmer** — glassy bell tones high above the texture, sparse

Note: General MIDI program numbers above are the usual 1-based numbers.

## Looping

- The MIDI render's release tail (past 96 s) is folded back onto the start.
- Reverb is applied circularly: the dry mix is tiled three times, reverberated with SoX, and the middle copy is kept, so the reverb tail from the end carries into the start.
- The drone's partials are tuned to complete whole cycles in 96 s, so it is continuous across the loop.
- Mastering uses a fixed gain plus a light peak limiter, not dynamic loudness processing, so the dynamics and the seam are preserved.
- Measured: no silence at the loop point; the sample step across the boundary is within the normal sample-to-sample range (no click). The last bar and the first bar are within about 0.2 dB RMS of each other.
- **Use the OGG (or WAV) for in-game looping.** The OGG decodes to exactly 96.000 s and is sample-aligned with the WAV. MP3 carries encoder padding (container duration 96.026 s), so some players add a tiny gap when looping MP3.

## Files

- `title_theme.ogg` — for the game (pygame and most engines)
- `title_theme.wav` — 24-bit master
- `title_theme.mp3` — 256 kbps preview
- `title_theme.mid` — the MIDI score (lute, harp, cello, choir, brass, strings), with section markers
- `generate_title_theme.py` — generator script
- `title_theme_spectrogram.png` — spectrogram used for the quality check

## Soundfont and licence

FluidR3_GM (`/usr/share/sounds/sf2/FluidR3_GM.sf2`), from the Debian package `fluid-soundfont-gm`, by Frank Wen. It is released under the **MIT licence**, which permits use, modification and distribution, including in commercial games. If the soundfont itself is redistributed, the MIT copyright notice must be included; shipping only the rendered audio does not redistribute it. FluidSynth itself is LGPL and is only used as a rendering tool.

## Regenerating

```bash
sudo apt-get install -y fluidsynth fluid-soundfont-gm sox ffmpeg python3-numpy python3-scipy
cd /workspace/charter-and-cinders-docs/audio
python3 generate_title_theme.py
```

The script writes `title_theme.mid`, `.wav`, `.mp3` and `.ogg` next to itself (or into `--outdir DIR`). `--keep-stems` also saves the separate layers in `_work/`. The random seed is fixed, so the output is repeatable. If the soundfont is somewhere else, change `SF2` at the top of the script.
