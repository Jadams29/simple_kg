# tests/conftest.py
"""Shared fixtures: synthetic PDFs generated in code (no real documents)."""

from collections.abc import Callable
from pathlib import Path

import pymupdf
import pytest

MakePdf = Callable[..., Path]


@pytest.fixture
def make_pdf(tmp_path: Path) -> MakePdf:
    """Return a factory that writes a PDF with one text block per page."""

    def _make(
        name: str,
        pages: list[str],
        *,
        title: str = "",
        author: str = "",
        created: str = "",
        modified: str = "",
        password: str | None = None,
        directory: Path | None = None,
    ) -> Path:
        target_dir = directory or tmp_path
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / name
        doc = pymupdf.open()
        for text in pages:
            page = doc.new_page()
            page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=10)
        doc.set_metadata(
            {"title": title, "author": author, "creationDate": created, "modDate": modified}
        )
        if password:
            doc.save(
                path,
                encryption=pymupdf.PDF_ENCRYPT_AES_256,  # type: ignore[attr-defined]  # missing from stubs
                user_pw=password,
                owner_pw=password + "-owner",
            )
        else:
            doc.save(path)
        doc.close()
        return path

    return _make
