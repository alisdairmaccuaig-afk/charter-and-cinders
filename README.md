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

Runtime libraries: `tcod` (the game window), `numpy` (fast map calculations) and `pillow` (saving PNG pictures). Development tools are `pytest` and `ruff`.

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

## Run the game

From the repository root, after installing:

```bash
python main.py
python main.py --seed 7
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
runs pygbag. Open `http://127.0.0.1:8000/` in Chrome. The first load downloads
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

- Title picture: `assets/images/title.jpg`. In landscape the whole 16:9 picture
  is shown. In portrait it is cropped to the centre. The painted menu is not
  tappable. Real buttons, **Tap to start** and **New world**, sit on a dimmed
  band. If the picture is missing, a plain title is used.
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
  to move, T for a month, Shift+T for a year, Enter to open the region, Esc to
  go back, R for a new world, and M to mute.

## Run tests

```bash
pytest
```

Lint with Ruff:

```bash
ruff check .
```

## Controls

| Key | Action |
| --- | --- |
| Arrow keys or W A S D | Move the cursor |
| Shift + arrow keys | Move the cursor quickly (10 tiles at a time) |
| Enter or Z | Zoom in (world -> region -> local) |
| Esc or X | Zoom out (Esc on the world view quits) |
| T | Advance one month |
| Shift + T | Advance 12 months (one year) |
| R | Make a new world with a random seed |
| Q | Quit |

The window opens at **1272 x 792** pixels, using square 12 x 12 cells and the bundled DejaVu Sans Mono font in the package `fonts/` folder, so it fits on a 1920 x 1080 screen and looks the same on computers without fonts installed. The world and region maps are larger than the window, so the view scrolls to follow the cursor. The exported PNG pictures still show the whole world.

The panel on the right shows the tile under the cursor: its terrain, whether it has a river, which continent it belongs to, whether that continent is developed or tribal, and whether you can walk on it. It also lists all the continents.

Settlements are drawn on the world and region maps with their tier symbol and colour. Move the cursor onto a settlement (on the region view, anywhere in its 10 x 10 block) to see it in the side panel: name, tier, continent, population, buildings, food balance, happiness, the top races, jobs and classes, and one person who lives there. The date is shown at the top of the panel.

## Step 2: settlements and population

- Places **settlements** on the map: **Hamlet, Village, Town, City and Capital**. They go on good land: farmland and grassland are best, and rivers, coasts and lakes are a bonus. Nothing is placed on water or on the impassable wastelands, and settlements keep a minimum distance from each other. Developed continents get more and bigger settlements, with towns, cities and 1 or 2 capitals each. Tribal continents are mostly hamlets and villages, with at most one town. Each settlement gets a made-up name.
- Gives every settlement **population groups**. A group is a number of people who share a race, subrace, profession and social class, for example "120 Goatfeet Halfling farmers, peasants". Each group also has wealth, happiness (0 to 100), faith and health.
  - **Races**: Human, Elf, Dwarf, Halfling, Gnome, Kobold, Goblin and Orc. Dragons exist in the data but are rare and don't live in settlements yet. Each continent has its own mix of races, and races prefer certain terrain (dwarves like hills and mountains, elves like woods).
  - **Professions** come from the skill list, and depend on the land around the settlement: coasts and rivers bring fishermen, hills bring miners, farmland brings farmers.
  - **Social classes**: slave, peasant, burgher and noble. Most people are peasants or slaves; bigger settlements have more burghers and nobles.
- Runs a **monthly simulation**. Farmers, fishermen and hunters produce food and everyone eats. A surplus makes groups grow; a shortage makes them shrink and lowers happiness and health. People slowly change profession towards what is needed. Settlements move up or down a tier when they cross a population threshold. A capital stays a capital unless it shrinks below the city threshold. There is no trade yet. The game starts in January 1000.
- Can pull **one named person** out of a group: name, race, subrace, age, profession, class, six attributes from 1 to 10 and three personality traits. The side panel shows one example person from the settlement under the cursor.

The tier symbols and colours come from the Lead Artist and are stored in the package data file `settlements.json`, so they can be swapped without changing any code.

### Step 1 fixes included

- Lakes in the region view now keep the continent of the land around them.
- Inland polar and other cold areas no longer turn into grassland when zoomed in, unless there is grassland on the world map nearby.
- If the bundled font is missing, the viewer uses another monospace font, or stops with a clear message naming the missing file.

## Project structure

```text
.
├── assets/                          # Title picture, title theme and credits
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
│   ├── export.py                    # PNG export
│   ├── settlements.py               # Settlement placement
│   ├── population.py                # Population groups and characters
│   ├── simulation.py                # Monthly simulation
│   ├── data/                        # JSON game data, loaded as package data
│   └── fonts/                       # DejaVu Sans Mono and its licence
├── tests/                           # pytest checks for steps 1 and 2
├── pyproject.toml
└── README.md
```

| File | What it does |
| --- | --- |
| `main.py` / `src/charter_and_cinders/main.py` | Starting point. Reads the options and either opens the viewer or exports pictures. |
| `world.py` | The `World` class: builds the continents, climate, rivers and terrain, and stores them as grids. |
| `region.py` | `generate_region()` makes a 100 x 100 region from the world. `generate_local()` is the placeholder for the local view. |
| `noise.py` | The noise functions that make natural-looking shapes. |
| `viewer.py` | The interactive window and controls (using tcod). |
| `web_viewer.py` | The pygame viewer used by the browser build. |
| `export.py` | Draws the PNG pictures with a legend. |
| `settlements.py` | Settlement tiers, suitability, placement and names. |
| `population.py` | Population groups, races, professions and named characters. |
| `simulation.py` | The monthly simulation and the date. |
| `tests/test_step1.py` | Checks 7 continents, all terrain types, repeatable results, river endings, region rivers, command-line errors and the window size. |
| `tests/test_step2.py` | Checks step 2: repeatable results, placement rules, the 120-month run, races and characters. |
| `data/terrain.json` | Every terrain's name, colour, map symbol, whether it is passable and its movement cost. |
| `data/continents.json` | The outlines of the 7 continents and the pieces used to make their names. |
| `data/settlements.json` | Tier thresholds, map symbols, colours and buildings. |
| `data/buildings.json` | Buildings (Church and Workshop for now). |
| `data/races.json` | Races, subraces, terrain preferences and faiths. |
| `data/professions.json` | Professions and the terrain or buildings they need. |
| `data/names.json` | Syllables for settlement names. |
| `fonts/` | The bundled DejaVu Sans Mono font and its licence. |
| `output-images/` | Where exported pictures go, including viewer screenshots. |

Because the terrain, continent and settlement information lives in JSON files, you can change colours or names without touching the code.

The `World` object keeps one grid per feature (`terrain`, `continent`, `elevation`, `temperature`, `moisture`, `river`). Later steps can add more grids and lists to it, such as empires.

## Step 3

Step 3 will add **empires, rulers, monarch power and collapse meters**.

## Contributing

Work on a branch, keep changes focused, and open a pull request against `main`. Before you ask for review, install the development extras and make sure `ruff check .` and `pytest` both pass.

## Licence

The project licence is still to be decided. Do not assume a licence until one is added to this repository. The bundled DejaVu font keeps its own licence file next to the font.
