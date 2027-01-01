"""Smoke tests for the project scaffold."""

from charter_and_cinders import __version__
from charter_and_cinders.main import main


def test_package_imports_and_main_runs(capsys) -> None:
    assert __version__ == "0.1.0"

    main()
    captured = capsys.readouterr()
    assert "Charter & Cinders" in captured.out
