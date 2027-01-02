# Audio files

Drop finished tracks and sound effects in this folder. The game looks here
when the viewer starts. Large WAV masters stay out of git; commit OGG files
only, and only when they are small enough for the repository.

## Music

Three looping themes are registered by name:

| Name | Files looked up | Used for |
| --- | --- | --- |
| `title` | `title.ogg`, then `title_theme.ogg` | Title or world view |
| `war` | `war.ogg`, then `war_theme.ogg` | Wartime march (not triggered yet) |
| `industry` | `industry.ogg`, then `industry_theme.ogg` | Peacetime building waltz (not triggered yet) |

Switch tracks from code:

```python
from charter_and_cinders.audio import play_music

play_music("title")
play_music("war")       # later, when the player is at war
play_music("industry")  # later, when the player is building in peacetime
```

`play_music` fades the current theme out and the next one in when a swap
is possible. Use OGG Vorbis for looping. MP3 can leave a small gap at the
loop point.

## Sound effects

The first playable slice keeps its sounds in `slice/`. See `slice/README.md`.
Hits, pickup, sell, buy, marriage, birth and death are one-shots. `amb_local.ogg`
loops on the local map with no fade. The heir-succession moment reuses the
`title` theme. Missing slice files fail silently.

Put one-shot effects in `sfx/`, named after the action:

```text
assets/audio/sfx/click.ogg
assets/audio/sfx/zoom.ogg
```

Play them from code with `play_sfx("click")`. WAV is accepted as a fallback
(`sfx/click.wav`) but OGG is preferred.

## In the game

- The viewer starts `title` on the world view when a matching file is present.
- **M** mutes or unmutes.
- War and industry are registered by name only. Nothing in the current game
  switches to them yet.
- If `pygame-ce` is not installed, or the computer has no sound device, the
  game runs silently. Install audio support with `pip install -e ".[audio]"`.
