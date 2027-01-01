# Charter & Cinders

Charter & Cinders is a Python roguelike empire strategy game. The project is early-stage: the core idea is to combine the replayable, high-stakes runs of a roguelike with the longer-horizon decisions of empire strategy, but the design is still open. Use this repository as a starting point and fill in the setting, systems, and player goals as the team settles them.

## Requirements

- Python 3.11 or newer
- `pip` and the standard library `venv` module

No game engine or third-party runtime libraries are chosen yet. The only declared dependencies are development tools (`pytest` and `ruff`).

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

After installing, either of these starts the current placeholder entry point:

```bash
python -m charter_and_cinders
charter-and-cinders
```

The placeholder prints a short message so the package, module runner, and console script can be checked before gameplay exists.

## Run tests

```bash
pytest
```

Lint with Ruff:

```bash
ruff check .
```

## Project structure

```text
.
├── assets/                 # Game assets (art, audio, data). Empty for now.
├── src/charter_and_cinders/
│   ├── __init__.py         # Package version and public metadata
│   ├── __main__.py         # `python -m charter_and_cinders`
│   └── main.py             # Console script and shared entry point
├── tests/                  # Automated tests
├── pyproject.toml          # Project metadata, packaging, and tool config
└── README.md
```

## Contributing

Work on a branch, keep changes focused, and open a pull request against `main`. Before you ask for review, install the development extras and make sure `ruff check .` and `pytest` both pass.

## Licence

The project licence is still to be decided. Do not assume a licence until one is added to this repository.
