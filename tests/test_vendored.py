"""The vendored library must import under the integration package, not an external copy."""

import importlib
import pathlib
import re

ROOT = (
    pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "samsung_tizen" / "tizenapi"
)


def test_no_absolute_import_of_the_library_name():
    pattern = re.compile(r"^\s*(from|import)\s+tizenapi\b", re.M)
    assert [p.name for p in ROOT.glob("*.py") if pattern.search(p.read_text())] == []


def test_every_vendored_module_imports_from_the_vendored_package():
    for path in sorted(ROOT.glob("*.py")):
        name = "custom_components.samsung_tizen.tizenapi" + (
            "" if path.stem == "__init__" else f".{path.stem}"
        )
        assert importlib.import_module(name).__name__ == name
