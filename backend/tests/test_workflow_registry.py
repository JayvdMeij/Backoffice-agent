import importlib
from pathlib import Path

import pytest

from draftline.core.workflow import UnknownWorkflowError, discover_workflows, get_workflow


def package(
    root: Path, name: str, workflows: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Create an importable package with one folder per workflow."""
    folder = root / name
    folder.mkdir()
    (folder / "__init__.py").touch()
    for workflow, code in workflows.items():
        (folder / workflow).mkdir()
        (folder / workflow / "__init__.py").write_text(code, encoding="utf-8")
    monkeypatch.syspath_prepend(root)


def test_a_new_folder_is_found_without_touching_the_core(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = "class W:\n    name = '{}'\nworkflow = W()\n"
    package(tmp_path, "found_pkg", {n: code.format(n) for n in ("one", "two")}, monkeypatch)

    found = discover_workflows(importlib.import_module("found_pkg"))

    assert sorted(found) == ["one", "two"]


@pytest.mark.parametrize(
    ("code", "error", "message"),
    [
        ("", TypeError, "must define `workflow`"),
        ("class W:\n    name = 'other'\nworkflow = W()\n", ValueError, "is in folder 'one'"),
    ],
)
def test_a_broken_workflow_folder_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    code: str,
    error: type[Exception],
    message: str,
) -> None:
    name = f"broken_{error.__name__.lower()}"
    package(tmp_path, name, {"one": code}, monkeypatch)

    with pytest.raises(error, match=message):
        discover_workflows(importlib.import_module(name))


def test_an_unknown_workflow_lists_the_known_ones() -> None:
    with pytest.raises(UnknownWorkflowError, match="available"):
        get_workflow("nope")
