"""Assemble the offline Windows x64 payload from approved, pinned archives."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
CPYTHON_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def add_archive(target: ZipFile, source: Path, prefix: str = "") -> None:
    with ZipFile(source) as archive:
        for info in archive.infolist():
            path = PurePosixPath(info.filename)
            if info.is_dir():
                continue
            if path.is_absolute() or ".." in path.parts or "\\" in info.filename:
                raise ValueError(f"Unexpected archive member in {source.name}: {info.filename}")
            if not prefix and path.name == "python314._pth":
                continue
            target.writestr(prefix + info.filename, archive.read(info))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cpython", type=Path)
    parser.add_argument("wheels", type=Path)
    args = parser.parse_args()
    if digest(args.cpython) != CPYTHON_SHA256:
        raise ValueError("Embedded Python SHA-256 mismatch")
    pinned = json.loads((HERE / "wheels-win-x64.json").read_text())
    for name, expected in pinned.items():
        if digest(args.wheels / name) != expected:
            raise ValueError(f"Wheel SHA-256 mismatch: {name}")
    source = HERE.parents[1] / "src" / "medical_learning_system"
    with ZipFile(HERE / "runtime.zip", "w", ZIP_DEFLATED, compresslevel=4) as target:
        add_archive(target, args.cpython)
        target.writestr("python314._pth", "python314.zip\n.\npackages\napp\n")
        for name in pinned:
            add_archive(target, args.wheels / name, "packages/")
        for path in sorted(source.rglob("*")):
            if path.is_file() and path.suffix in {".py", ".html", ".js"}:
                name = (Path("app") / path.relative_to(source.parent)).as_posix()
                target.write(path, name)


if __name__ == "__main__":
    main()
