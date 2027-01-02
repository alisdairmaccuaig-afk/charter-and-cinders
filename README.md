# Charter & Cinders

Charter & Cinders is a Python roguelike empire strategy game. The project is early-stage: the core idea is to combine the replayable, high-stakes runs of a roguelike with the longer-horizon decisions of empire strategy. Design details are still being filled in.

The current build covers step 1 (world map) and step 2 (settlements and population). It creates a fantasy world from a seed, draws continents and terrain, places settlements, and runs a monthly population simulation.

## What it does

- Creates a world of **400 x 250 tiles** from a **seed** number. The same seed always gives exactly the same world, so you can share a seed with a friend.
- Draws **7 continents**, loosely laid out like Earth's, separated by ocean. Each gets a made-up name, and **3 are "developed"** and **4 are "tribal"** (chosen differently for each seed).
- Paints terrain using height, temperature (hot at the equator, cold at the poles, colder on high ground) and moisture: Ocean/Sea, Farmland, Grassland, Savannah, Steppe, Desert, Coastal Desert, Woods, Taiga, Polar, Hills, Mountains, and three impassable wastelands: Mountainous Wasteland, Sandy Wasteland and Deep Jungle.
- Adds **rivers** that flow from high ground down to the sea or into a **lake**. Dips in the land are filled using a "priority-flood" method, so rivers no longer stop in the middle of dry land. Lakes are a terrain of their own (impassable water).
- Has three **zoom levels**:
  - **World view**: the whole map.
  - **Region view**: the world is split into regions of 10 x 10 world tiles. Each region is drawn as **100 x 100** smaller tiles, with extra detail (smoother coastlines, small patches of woods and so on) that stays true to the world map.
  - **Local view (1 x 1)**: a placeholder for now. Later this becomes the roguelike level with characters and combat.

## Requirements

- Python 3.11 or newer
- `pip` and the standard library `venv` module

Runtime libraries: `tcod` (the game window), `numpy` (fast map calculations) and `pillow` (saving PNG pictures and fitting the font). Optional sound uses `pygame-ce`. Development tools are `pytest` and `ruff`.

## Windows download

If you use Windows, you can play without installing Python.

1. Open the [Releases](https://github.com/alisdairmaccuaig-afk/charter-and-cinders/releases) page.
2. Download `CharterAndCinders-windows.zip`.
3. Right-click the zip and choose **Extract All**. Pick any folder you like.
4. Open the unzipped folder and double-click `CharterAndCinders.exe`.

Windows may show a SmartScreen warning because the app is not signed. Click **More info**, then **Run anyway**.

Keep the whole unzipped folder together. The `.exe` needs the other files beside it.

## Setup

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows:

```powershell
python -m venv .venv
.venv\Scripts\activate
```

Install the package in editable mode, including development tools:

```bash
pip install -e ".[dev]"
```

For music and sound effects as well:

```bash
pip install -e ".[dev,audio]"
```

The minigames need pygame-ce. The development extras already include it. You can also install:

```bash
pip install -e ".[minigames]"
```

## Run the game

From the repository root, after installing:

```bash
python main.py
python main.py --seed 7
python main.py --slice
python -m charter_and_cinders
charter-and-cinders
```

Save pictures instead of opening a window (useful if you can't open windows):

```bash
python main.py --export --seed 42
python -m charter_and_cinders --export --seed 42
```

This saves `output-images/world_42.png` and a sample region picture such as `output-images/region_42_10_7.png`. To choose the region yourself, add `--region X,Y`, for example `--region 10,7`.

Step 2 export also saves `output-images/world_settlements_42.png` (the world map with settlements and a legend of tiers), a region picture containing a town or city (`region_settlements_42_X_Y.png`) and a text summary (`settlements_42.txt`).

Run the simulation without opening a window:

```bash
python main.py --simulate 120 --seed 42
python -m charter_and_cinders --simulate 120 --seed 42
```

This runs 120 months and prints, before and after: settlement counts per tier per continent, total population per race and the biggest settlements, plus a list of tier changes.

## Browser version

The desktop game still opens with tcod. A separate pygame-ce viewer can run in a
phone browser, including Chrome on Android. It reuses the same world, region,
settlement and simulation code.

Install the web tools, then build and serve the page:

```bash
pip install -e ".[web]"
python scripts/build_web.py
python -m http.server 8000 --directory web-dist
```

`scripts/build_web.py` copies the package and any title assets into `web/`, then
runs pygbag. It also writes the finished page into `web/` and `web-dist/`.
Open `http://127.0.0.1:8000/` in Chrome. The first load downloads
the Python and numpy WebAssembly builds, so it can take a little while.

You can also run the pygame viewer on the desktop, without the browser:

```bash
pip install pygame-ce
PYTHONPATH=src python web/main.py
```

The browser build keeps the full 400 x 250 world. World generation shows a
loading message. Numpy works in the pygbag build (the web runtime currently
loads numpy 2.0.2).

### Title screen, picture and theme

The first screen is **Tap to start**, because browsers only allow sound after a
tap or click.

- Title picture: `assets/images/title.jpg`. The whole 16:9 picture is fitted
  on screen in both portrait and landscape, with dark bars if the screen is a
  different shape. The painted menu is not tappable. Real buttons, **Tap to
  start**, **New world** and **Minigames**, sit over the picture. If the picture
  is missing, a plain title is used.
- Title theme: `assets/audio/title.ogg`. It loops after the start tap. If the
  file is missing, the game stays silent. Credits are in `assets/audio/CREDITS.md`.
- **Sound** / **Muted** in the game turns the theme off or on.

### Phone controls

- Drag to pan, pinch or the **+** / **-** buttons to zoom.
- Tap a tile to select it. Settlement badges are at least fingertip size, and a
  tap near a settlement snaps to it.
- **Region** zooms into the 100 x 100 region under the selected tile. **World**
  goes back.
- **Next month**, **+12 months** and **New world** are on-screen buttons.
- The layout works in portrait and landscape. Keyboard and mouse still work on a
  desktop browser: drag to pan, wheel to zoom, click to select, arrows or WASD
  to move, T for a month, Shift+T for a year, K to switch region tiles and
  text, Enter to open the region, Esc to go back, R for a new world, and M to
  mute. The **Tile** / **Text** button does the same on a phone.
- **Minigames** on the title screen opens The Forge, Caravan Run and Tavern
  Dice. Those games use pygame only, so they can run before numpy has finished
  downloading. **Back** returns to the title.

## Minigames

Three small games sit beside the main map.

```bash
python -m charter_and_cinders.minigames
python main.py --minigames
```

On the desktop map, **F3** opens the same menu and returns to the world
afterwards. **M** stays mute. In the browser, use the **Minigames** button on
the title screen.

A menu lists **The Forge**, **Caravan Run** and **Tavern Dice**. Each game has a title card, how-to-play text, a result screen, and Play again or Back. Keys, mouse and touch all work. The window can be resized, including a tall phone shape.

| Game | What you do |
| --- | --- |
| The Forge | Hold **Heat** (or Space) to keep the metal in the amber band. Tap **Strike** when the marker sits on the gold beat. Tap **Quench** in the blue band. Three rounds, then the blade is Crude, Fine or Masterwork. |
| Caravan Run | Steer with **A/D**, arrows, the Left/Right buttons, or by dragging on the road. Dodge bandits, potholes and wolves. Collect crates. The road speeds up. The run ends after three hits and reports coins earned. |
| Tavern Dice | Throw five dice against the innkeeper. Ones, fives and three of a kind score. A throw with no score is a farkle. Keep scoring dice, then Throw again or Bank. First to 1000 wins. |

**Esc** returns to the previous card, or leaves a game from its title. In the menu, **1**, **2** and **3** start a game and **Q** quits.

Pictures of the three games are in `docs/screenshots/minigames/`.

## Run tests

```bash
pytest
```

Lint with Ruff:

```bash
ruff check .
```

## QA gates

The tester checks also run in CI. Locally, from the repository root:

```bash
python tools/qa_gates.py
```

The script prints a PASS/WARN/FAIL table, writes `qa_results.json`, and exits
non-zero if any gate fails. `QA_PERF_SCALE` defaults to 1 locally. CI sets it
to 1.5 so slower runners do not fail the absolute frame-time limits.

## Controls

| Key | Action |
| --- | --- |
| Arrow keys or W A S D | Move the cursor |
| Shift + arrow keys | Move the cursor quickly (10 tiles, or several world-view cells) |
| Enter or Z | Zoom in (world -> region -> local) |
| X | Zoom out |
| 1 / 2 / 3 | Jump to local, region or world view |
| Space or left click | Select (pin) a settlement |
| [ / ] | Previous / next settlement |
| Mouse hover, or cursor on a settlement | Show a short tooltip |
| N | Show or hide settlement names on the region view |
| V | Next overlay: Terrain, Food, Population |
| P | Play a life (the first playable slice) |
| O | Switch the side panel between Settlement and Tile |
| Tab | Switch focus between the map and the side panel |
| Up / Down (panel focus) | Move through population groups |
| PgUp / PgDn or mouse wheel on the panel | Change group pages |
| G | Change how population groups are sorted |
| T | Advance one month |
| K | Switch the region map between pixel tiles and text glyphs |
| Shift + T | Advance 12 months (one year) |
| F1 | Help |
| F2 | Full legend |
| F3 | Open the minigames menu |
| F11 | Fullscreen |
| Esc | Close a popup, leave panel focus, or zoom out. It does not quit. |
| M | Mute or unmute music and sound effects |
| R | Make a new world (asks first) |
| Q | Quit (asks first) |

The local slice map and the region map can draw the 20 x 20 pixel-art tiles from `src/charter_and_cinders/assets/tiles/`. The world map, panels, menus and the log stay as text. If the sheet is missing, or a name is not on it, that cell keeps its old glyph. The choice is saved in `charter_settings.json`.

The window uses a **96 x 54** grid of square **20 x 20** cells, which is **1920 x 1080** at full size. The bundled DejaVu Sans Mono font is drawn to fill each cell, so the letters stay readable at 1080p. On a larger screen the picture scales up; on a smaller screen it scales down so nothing is cut off. F11 switches to fullscreen. Mouse clicks and the wheel use tile coordinates converted from pixels.

The world view fits the whole 400 x 250 map into the viewport by combining tiles. The region and local views still show one tile per cell and scroll to follow the cursor.

Row 0 is the status bar. The map sits in columns 0-57. The side panel is on the right. The bottom rows hold the message log, the overlay legend and the control hints.

On the region view, settlements show their names. Hover a glyph or name, or move the cursor onto a settlement, to see a tooltip. Click or press Space to pin that settlement. The side panel then keeps showing it while the cursor moves, with a scrollable list of population groups. Press **O** for the tile under the cursor. **P** starts a life. **F2** opens the full legend.

## First playable slice

The slice is a 10-20 minute loop: one person, one local map, one hamlet or village, then death and an heir.

```bash
python main.py --slice
python main.py --slice --seed 7
```

On the world or region map, **P** also starts a life. If the selected tile holds a hamlet or village, that place is used. Otherwise the game picks a random hamlet or village.

Name your house, then:

| Key | Action |
| --- | --- |
| Arrow keys, WASD or numpad | Move one tile, up, down, left or right |
| G | Gather from the tile underfoot |
| Walk into an enemy | Attack |
| F | Flee from adjacent enemies |
| Enter | Open the settlement menu when you stand in the village |
| I | Inventory |
| H | Family tree |
| E | Eat food |
| T | Switch the local map between pixel tiles and text glyphs |
| Esc | Leave a menu, or ask before leaving the slice |

A life stays on the local map. There is no region or world browsing during a life.

In the village: **S** sell, **D** food, **T** better tool, **W** weapon, **B** bandage, **R** rest, **C** court, **N** talk. Choosing **Buy** and pressing Enter opens the four shop items. **C** opens a marriage confirmation scene: **Y** or **1** confirms, **Esc** or **B** goes back. If more than one candidate is available, choose with **1**, **2** or **3** first. **N** opens Talk: Reeve, Tavern keeper, Smith, and Spouse once you are married. Dialogue takes no game time, and talking never changes reputation. The tavern keeper gives at most one new rumour each in-game day. On the local map, **Esc** asks before quitting; the autosave is kept.

During a full dialogue scene the world is hidden. **Enter** or **Space** continues a page, **1–4** choose a reply, **L** opens History, **A** toggles Auto, **X** skips pages already read, and **Esc** leaves. The first visit, an heir's first visit, and Court/Marry use a painted scene. Repeat visits and successful trades use a short bark over the map.

Hunger is shown as a 20-segment meter. The internal scale stays 0 to 48. At 0 the panel shows **Starving** and HP falls each turn. Buy food, or you will starve. Rest is never blocked. Resting eats one food ration if you have one. If hunger is still 0, rest does not heal and that day's starvation damage still applies. Reputation comes from selling, from killing bandits and blighted boars, and from the first sale of each resource. Resting gives no reputation. Marriage needs coin and reputation. After the wedding, each season has a chance of a birth, and a house may have more than one child. Living siblings never share a first name. The eldest living child is the heir. When you die, the obituary lists what the heir receives: all items, half the coin, half the reputation, skills reset, and +1 in the parent's highest skill. With no child, the line ends. The next house then rolls a fresh seed, so `--slice --seed N` still starts the first house from N. A slice autosave that is not valid JSON, or that is missing a required field, is renamed to `.bak` and a new house starts.

Every tunable number lives in `src/charter_and_cinders/data/slice.json`. Story text lives in `slice_story.json`:

- `first_names.male` / `first_names.female` and `surnames`
- `traits`: `name`, `flavour`, and a suggested `effect` line
- `obituaries`: templates 0-3 are used when there is an heir; template 4 is the line ending
- placeholders: `{name}` `{house}` `{born_age}` `{age}` `{cause}` `{deed}` `{coin}` `{heir}` `{generation}` `{legacy}`
- `causes` and `deeds_fallback`

Glyphs and colours for the five resources and three enemies are in `slice.json`. Trait numbers are in the `traits` block of the same file.

A balance report:

```bash
python -m charter_and_cinders.slice.balance
```

The browser build does not include the slice yet.

## Step 2: settlements and population

- Places **settlements** on the map: **Hamlet, Village, Town, City and Capital**. They go on good land: farmland and grassland are best, and rivers, coasts and lakes are a bonus. Nothing is placed on water or on the impassable wastelands, and settlements keep a minimum distance from each other. Developed continents get more and bigger settlements, with towns, cities and 1 or 2 capitals each. Tribal continents are mostly hamlets and villages, with at most one town. Each settlement gets a made-up name.
- Gives every settlement **population groups**. A group is a number of people who share a race, subrace, profession and social class, for example "120 Goatfeet Halfling farmers, peasants". Each group also has wealth, happiness (0 to 100), faith and health.
  - **Races**: Human, Elf, Dwarf, Halfling, Gnome, Kobold, Goblin and Orc. Dragons exist in the data but are rare and don't live in settlements yet. Each continent has its own mix of races, and races prefer certain terrain (dwarves like hills and mountains, elves like woods). Hills and mountains are good settlement sites, and extra mining holds are placed there so most dwarves live on high ground.
  - **Professions** come from the skill list, and depend on the land around the settlement: coasts and rivers bring fishermen, hills bring miners, farmland brings farmers.
  - **Social classes**: slave, peasant, burgher and noble. Most people are peasants or slaves; bigger settlements have more burghers and nobles.
- Runs a **monthly simulation**. Farmers, fishermen and hunters produce food and everyone eats. Polar and coastal places lean on fishing and hunting. Each race works its home terrain without a penalty; dwarves in hills and mountains also sell ore and stone for food. Each settlement has a **carrying capacity** from the surrounding land, and growth slows as that limit is approached. Surplus settlements send food to hungry neighbours, mainly along rivers. Hungry people move to a nearby settlement with spare food before they starve. A shortage still lowers happiness and health. People slowly change profession towards what is needed. Settlements move up or down a tier when they cross a population threshold. A capital stays a capital unless it shrinks below the city threshold. The game starts in January 1000. Tunables live in `data/simulation.json`. Later steps can raise carrying capacity with roads, canals and land reclamation.
- Can pull **one named person** out of a group: name, race, subrace, age, profession, class, six attributes from 1 to 10 and three personality traits. The pinned settlement panel shows one example person from the highlighted population group.

The tier symbols and colours come from the Lead Artist and are stored in the package data file `settlements.json`, so they can be swapped without changing any code.

### Step 1 fixes included

- Lakes in the region view now keep the continent of the land around them.
- Inland polar and other cold areas no longer turn into grassland when zoomed in, unless there is grassland on the world map nearby.
- If the bundled font is missing, the viewer uses another monospace font, or stops with a clear message naming the missing file.

## Project structure

```text
.
├── assets/                          # Title picture, title theme and credits
├── assets/audio/                    # Music and sound effects (OGG; see the README there)
├── main.py                          # Root shim for `python main.py`
├── web/                             # Browser entry point for pygbag
├── scripts/build_web.py             # Builds the browser version
├── src/charter_and_cinders/
│   ├── __init__.py                  # Package version
│   ├── __main__.py                  # `python -m charter_and_cinders`
│   ├── main.py                      # Command-line entry point
│   ├── world.py                     # World generation
│   ├── region.py                    # Region and local views
│   ├── noise.py                     # Noise functions
│   ├── viewer.py                    # Interactive window
│   ├── audio.py                     # Optional music and sound effects
│   ├── settlement_ui.py             # Settlement panel, tooltips, overlays and legends
│   ├── export.py                    # PNG export
│   ├── settlements.py               # Settlement placement
│   ├── population.py                # Population groups and characters
│   ├── simulation.py                # Monthly simulation, trade and migration
│   ├── web_viewer.py                # Browser and phone pygame viewer
│   ├── minigames/                   # Forge, Caravan Run, Tavern Dice and the launcher
│   ├── slice/                       # First playable slice: rules, bot and tcod screens
│   ├── data/                        # JSON game data, loaded as package data
│   └── fonts/                       # DejaVu Sans Mono and its licence
├── tests/                           # pytest checks for steps 1 and 2
├── docs/screenshots/                # Headless viewer pictures
├── pyproject.toml
├── CharterAndCinders.spec           # PyInstaller recipe for the Windows folder build
├── packaging/                       # Frozen-app runtime hook and zip README
└── README.md
```

| File | What it does |
| --- | --- |
| `main.py` / `src/charter_and_cinders/main.py` | Starting point. Reads the options and either opens the viewer or exports pictures. |
| `world.py` | The `World` class: builds the continents, climate, rivers and terrain, and stores them as grids. |
| `region.py` | `generate_region()` makes a 100 x 100 region from the world. `generate_local()` is the placeholder for the local view. |
| `noise.py` | The noise functions that make natural-looking shapes. |
| `viewer.py` | The interactive window and controls (using tcod). |
| `audio.py` | Optional looping music and named sound effects. Silent if audio is missing. |
| `settlement_ui.py` | Settlement labels, tooltips, the pinned panel, overlays and legends. |
| `web_viewer.py` | The pygame viewer used by the browser build. |
| `export.py` | Draws the PNG pictures with a legend. |
| `settlements.py` | Settlement tiers, suitability, placement and names. |
| `population.py` | Population groups, races, professions and named characters. |
| `simulation.py` | The monthly simulation, food trade, migration and the date. |
| `tests/test_step1.py` | Checks 7 continents, all terrain types, repeatable results, river endings, region rivers, command-line errors, the 96 x 54 window and scaling. |
| `tests/test_step2.py` | Checks step 2: repeatable results, placement rules, the 120-month run, races, characters, tooltips, pinned selection and group paging. |
| `tests/test_population_balance.py` | Checks multi-decade growth, continent and race bounds, and tribal tiers. |
| `tests/test_round3_fixes.py` | Checks mouse conversion, dwarf homes, fast movement, type, Esc, swings and audio. |
| `src/charter_and_cinders/minigames/` | Three pygame-ce minigames and a launcher menu. Logic is kept apart from drawing. |
| `tests/test_minigames.py` | Checks forge scoring, caravan collisions, dice rules and a dummy-driver draw. |
| `docs/screenshots/` | Headless pictures of the world view and the region view with a settlement pinned.
| `data/terrain.json` | Every terrain's name, colour, map symbol, whether it is passable and its movement cost. |
| `data/continents.json` | The outlines of the 7 continents and the pieces used to make their names. |
| `data/settlements.json` | Tier thresholds, map symbols, colours and buildings. |
| `data/buildings.json` | Buildings (Church and Workshop for now). |
| `data/races.json` | Races, subraces, terrain preferences and faiths. |
| `data/professions.json` | Professions and the terrain or buildings they need. |
| `data/names.json` | Syllables for settlement names. |
| `data/simulation.json` | Food, growth, carrying capacity, trade and migration tunables. |
| `data/slice.json` | Slice tunables, glyphs, prices, enemies and trait numbers. |
| `data/slice_story.json` | Slice names, trait flavour, obituaries and death causes. |
| `data/slice_dialogue.json` | NPC lines for the dialogue scene. |
| `data/slice_replies.json` | Player reply menus for the dialogue scene. |
| `slice/` | Slice rules, map generation, save/load, bot, balance report, dialogue and tcod screens. |
| `assets/images/dialogue/` | Painted backdrops and character close-ups for dialogue. |
| `fonts/` | The bundled DejaVu Sans Mono font and its licence. |
| `output-images/` | Where exported pictures go, including viewer screenshots. |

Because the terrain, continent and settlement information lives in JSON files, you can change colours or names without touching the code.

The `World` object keeps one grid per feature (`terrain`, `continent`, `elevation`, `temperature`, `moisture`, `river`). Later steps can add more grids and lists to it, such as empires.

## Step 3

Step 3 will add **empires, rulers, monarch power and collapse meters**.

## Audio

Sound is optional. Install `pip install -e ".[audio]"` and put OGG files in `assets/audio/`. Three looping themes are registered by name: `title`, `war` and `industry`. The viewer plays `title` on the world view (`title.ogg` or `title_theme.ogg`). Later steps can call `play_music("war")` for the wartime march (`war_theme.ogg`) or `play_music("industry")` for the peacetime building waltz (`industry_theme.ogg`). A swap fades the old theme out and the new one in. **M** mutes. Sound effects live in `assets/audio/sfx/` and play with `play_sfx("click")`. If pygame-ce is missing, or the computer has no sound device, the game stays silent. Do not commit large WAV masters. Details for the audio team are in `assets/audio/README.md`.

## Contributing

Work on a branch, keep changes focused, and open a pull request against `main`. Before you ask for review, install the development extras and make sure `ruff check .` and `pytest` both pass.

## Licence

The project licence is still to be decided. Do not assume a licence until one is added to this repository. The bundled DejaVu font keeps its own licence file next to the font.
