"""Bounded, local filesystem access for a static scan."""

import os
import stat
from pathlib import Path

MAX_DEPTH = 32
MAX_ENTRIES = 20_000
MAX_FILE_BYTES = 512 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024

EXCLUDED_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        ".env",
        ".tox",
        ".nox",
        "__pycache__",
        ".cache",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".hypothesis",
        ".ipynb_checkpoints",
        ".uv-cache",
        "build",
        "dist",
        "site-packages",
        "node_modules",
        "vendor",
        "__pypackages__",
        ".eggs",
        "htmlcov",
    }
)


class ScanError(Exception):
    """A scan could not produce a complete report under the supported rules."""


def is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def is_virtualenv(directory: Path) -> bool:
    try:
        marker = (directory / "pyvenv.cfg").lstat()
    except FileNotFoundError:
        return False
    return not is_link(marker) and stat.S_ISREG(marker.st_mode)


class RepositoryFiles:
    def __init__(self, path: Path):
        try:
            absolute = path.absolute()
            if absolute.drive.startswith("\\\\"):
                raise ScanError("Scan path must use a local drive, such as C:.")
            for component in (*reversed(absolute.parents), absolute):
                info = component.lstat()
                if is_link(info):
                    raise ScanError("Scan path cannot itself be a link or pass through one.")
                if not stat.S_ISDIR(info.st_mode):
                    raise ScanError("Scan path must be a directory.")
            self.root = absolute.resolve(strict=True)
        except (OSError, ValueError) as exc:
            raise ScanError(
                "Scan path does not exist or cannot be accessed as a directory."
            ) from exc
        self.sizes = self._index()
        self.bytes_read = 0

    def _index(self) -> dict[str, int]:
        files = {}
        entries_seen = 0
        directories = [(self.root, 0)]
        while directories:
            directory, depth = directories.pop()
            try:
                if depth and is_virtualenv(directory):
                    continue
                with os.scandir(directory) as entries:
                    for entry in entries:
                        entries_seen += 1
                        if entries_seen > MAX_ENTRIES:
                            raise ScanError(f"Scan exceeded the {MAX_ENTRIES:,}-entry limit.")
                        name = entry.name.casefold()
                        if name in EXCLUDED_NAMES or name.endswith((".egg-info", ".dist-info")):
                            continue
                        info = entry.stat(follow_symlinks=False)
                        if is_link(info):
                            continue
                        path = directory / entry.name
                        if stat.S_ISDIR(info.st_mode):
                            if depth >= MAX_DEPTH:
                                raise ScanError(
                                    f"Scan exceeded the {MAX_DEPTH}-directory depth limit."
                                )
                            directories.append((path, depth + 1))
                        elif stat.S_ISREG(info.st_mode):
                            files[path.relative_to(self.root).as_posix()] = info.st_size
            except OSError as exc:
                relative = directory.relative_to(self.root).as_posix()
                raise ScanError(f"Cannot inspect directory {relative!r}.") from exc
        return files

    def read(self, relative: str) -> bytes:
        limit = min(MAX_FILE_BYTES, MAX_TOTAL_BYTES - self.bytes_read)
        if self.sizes[relative] > limit:
            raise ScanError(f"Read limit exceeded at {relative!r} ({limit:,} bytes available).")
        path = self.root / relative
        try:
            before = path.lstat()
            if is_link(before) or not stat.S_ISREG(before.st_mode):
                raise ScanError(f"File changed during the scan at {relative!r}.")
            with path.open("rb") as stream:
                opened = os.fstat(stream.fileno())
                if not os.path.samestat(before, opened) or opened.st_size != self.sizes[relative]:
                    raise ScanError(f"File changed during the scan at {relative!r}.")
                data = stream.read(limit + 1)
                after = os.fstat(stream.fileno())
            if len(data) > limit:
                raise ScanError(f"Read limit exceeded at {relative!r} ({limit:,} bytes available).")
            if len(data) != opened.st_size or opened.st_mtime_ns != after.st_mtime_ns:
                raise ScanError(f"File changed during the scan at {relative!r}.")
        except OSError as exc:
            raise ScanError(f"Cannot read {relative!r}.") from exc
        self.bytes_read += len(data)
        return data

    def read_utf8(self, relative: str) -> str:
        try:
            return self.read(relative).decode("utf-8-sig")
        except UnicodeError as exc:
            raise ScanError(f"Expected UTF-8 text in {relative!r}.") from exc
