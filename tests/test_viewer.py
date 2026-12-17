# tests/test_viewer.py
"""Tests for the graph viewer in docs/specs/viewer.md."""

import hashlib
from importlib.resources import files

import pytest

LIBRARIES = [
    (
        "force-graph.min.js",
        "// Version 1.52.1 force-graph",
        "dd7ed6871d5d715c1bf3d06281a652c9c77e613f445f31a48778e6ec07f46173",
    ),
    (
        "3d-force-graph.min.js",
        "// Version 1.81.0 3d-force-graph",
        "3e0376d80761f15157840d08f7d2c76a2e4a2b5564f6b6bb8bb0770206d9e176",
    ),
]


@pytest.mark.parametrize(("name", "header", "sha256"), LIBRARIES)
def test_libraries_ship_byte_exact(name: str, header: str, sha256: str) -> None:
    data = files("simple_kg").joinpath("viewer", "assets", name).read_bytes()
    assert data.startswith(header.encode())
    assert hashlib.sha256(data).hexdigest() == sha256


def test_licences_ship_with_libraries() -> None:
    assets = files("simple_kg").joinpath("viewer", "assets")
    for name in ("LICENSE-force-graph.txt", "LICENSE-3d-force-graph.txt", "THIRD_PARTY_NOTICES.md"):
        assert "MIT" in assets.joinpath(name).read_text(encoding="utf-8")
