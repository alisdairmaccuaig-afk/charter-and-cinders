# Title theme credits

The title theme is `assets/audio/title.ogg`. It is an original instrumental
piece made for Charter & Cinders. It lasts 96 seconds and is meant to loop.

The full notes from the Audio Engineer are in `audio-README.md`.

## Soundfont licence

The theme was rendered with FluidSynth from the FluidR3_GM soundfont
(`fluid-soundfont-gm`), by Frank Wen. That soundfont is released under the
MIT licence.

The game ships the rendered audio only. It does not redistribute the
soundfont itself. FluidSynth was used only as a rendering tool.

## Slot

If `title.ogg` is missing, the browser build still runs and stays silent.
The theme starts after the player taps **Tap to start** or **New world**,
because browsers only allow sound after a user gesture. The **Sound** /
**Muted** button turns it off.
