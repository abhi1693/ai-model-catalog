"""Exercise the logo importer using a real stream and a temporary checkout."""

import io
import runpy
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sync-provider-icons.py"
LOGO = b'<svg xmlns="http://www.w3.org/2000/svg"><use href="#brand"/></svg>'


def import_logos(
    monkeypatch: pytest.MonkeyPatch, root: Path, files: dict[str, bytes]
) -> Path:
    monkeypatch.chdir(root)
    public = root / "frontend" / "public"
    public.mkdir(parents=True)
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, svg in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(svg)
            archive.addfile(info, io.BytesIO(svg))
    stream.seek(0)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(stream))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT)])
    runpy.run_path(str(SCRIPT), run_name="__main__")
    return public / "logos"


def test_import_reviewed_icons_from_stdin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    logos = import_logos(
        monkeypatch,
        tmp_path,
        {
            "source/providers/ok/logo.svg": LOGO,
            "source/providers/../logo.svg": LOGO,
            "source/providers/huge/logo.svg": b"x" * 250001,
            "source/providers/other/wordmark.svg": LOGO,
        },
    )
    assert list(logos.iterdir()) == [logos / "ok.svg"]
    assert (logos / "ok.svg").read_bytes() == LOGO


@pytest.mark.parametrize(
    "svg",
    [
        b"<html/>",
        LOGO.replace(b"use", b"script"),
        LOGO.replace(b"href", b"onclick"),
        LOGO.replace(b"#brand", b"https://example.org"),
    ],
)
def test_reject_active_or_remote_icons(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, svg: bytes
) -> None:
    with pytest.raises(ValueError, match="source/providers/invalid/logo.svg"):
        import_logos(monkeypatch, tmp_path, {"source/providers/invalid/logo.svg": svg})
    assert not (tmp_path / "frontend/public/logos/invalid.svg").exists()
