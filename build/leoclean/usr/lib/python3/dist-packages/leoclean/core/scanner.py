import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path

import filetype

MB = 1024 * 1024


@dataclass(frozen=True)
class LargeFile:
    path: str
    size_mb: float
    mime_type: str


class DiskScanner:
    def __init__(self, path: str | os.PathLike | None = None, top_n: int = 100) -> None:
        self.root: Path = Path(path) if path else Path.home()
        self.top_n: int = top_n

    @staticmethod
    def _mime_of(entry: os.DirEntry) -> str:
        kind = filetype.guess(entry.path)
        if kind is not None:
            return kind.mime
        mime, _ = mimetypes.guess_type(entry.name)
        return mime or "application/octet-stream"

    def _walk(self) -> list[os.DirEntry]:
        files: list[os.DirEntry] = []
        stack = [self.root]
        while stack:
            try:
                entries = list(os.scandir(stack.pop()))
            except OSError:
                continue
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry)
                    elif entry.is_file(follow_symlinks=False):
                        files.append(entry)
                except OSError:
                    continue
        return files

    def largest_files(self) -> list[LargeFile]:
        candidates: list[tuple[int, os.DirEntry]] = []
        for entry in self._walk():
            try:
                size = entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue
            if size > 0:
                candidates.append((size, entry))
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        return [
            LargeFile(
                path=entry.path, size_mb=size / MB, mime_type=self._mime_of(entry)
            )
            for size, entry in candidates[: self.top_n]
        ]