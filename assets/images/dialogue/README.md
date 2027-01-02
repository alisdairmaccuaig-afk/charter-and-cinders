# Dialogue art

Painted close-ups and the art director's dialogue backdrops for the slice.

## Backdrops

The source paintings are 1920×1080. The game ships only the scenes the slice
uses, saved as 1920×1080 JPEG so the web bundle stays small. Swap a file and
keep the same name.

| File | Used for |
| --- | --- |
| `backdrops/town_square.jpg` | Reeve |
| `backdrops/tavern.jpg` | Tavern keeper |
| `backdrops/forge.jpg` | Smith |
| `backdrops/cottage_interior.jpg` | Spouse, courtship and marriage |
| `backdrops/guildhall.jpg` | Guild agent, when that NPC is enabled |
| `backdrops/grove.jpg` | Druid, when that NPC is enabled |

Throne room, desert, forest and forest-ranger paintings are not shipped yet.

Forge, guildhall and throne room are dark. The dialogue box sits on a solid
plate, with a slightly stronger scrim on those scenes, so the text still reads.

If a backdrop is missing, the scene draws a dark plate instead.

## Portraits

Transparent 880×900 PNG files in `portraits/`. Spouse uses `spouse_f.png` or `spouse_m.png`. If a portrait is missing, the scene draws a silhouette and keeps the name plate.
