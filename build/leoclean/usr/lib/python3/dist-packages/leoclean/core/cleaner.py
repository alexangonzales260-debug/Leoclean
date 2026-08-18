import os
import shutil
from pathlib import Path

MB = 1024 * 1024

BROWSER_DIRS = ("firefox", "chromium", "google-chrome", "BraveSoftware")
EXCLUDED = ("thumbnails",) + BROWSER_DIRS


class JunkCategory:
    def __init__(
        self,
        name: str,
        icon: str,
        paths: list[Path],
        exclude: tuple[str, ...] = (),
        empty: bool = False,
    ) -> None:
        self.name = name
        self.icon = icon
        self.paths = paths
        self.exclude = exclude
        self.empty = empty
        self.size_mb = 0.0
        self.files: list[Path] = []

    def _walk(self, root: Path) -> None:
        stack = [root]
        while stack:
            try:
                entries = list(os.scandir(stack.pop()))
            except OSError:
                continue
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name in self.exclude:
                            continue
                        stack.append(entry)
                    elif entry.is_file(follow_symlinks=False):
                        size = entry.stat(follow_symlinks=False).st_size
                        if size > 0:
                            self.files.append(Path(entry.path))
                            self.size_mb += size / MB
                except OSError:
                    continue

    def refresh(self) -> None:
        self.files = []
        self.size_mb = 0.0
        for raw in self.paths:
            path = raw.expanduser()
            if not path.exists():
                continue
            if path.is_file():
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                if size > 0:
                    self.files.append(path)
                    self.size_mb += size / MB
            elif path.is_dir():
                self._walk(path)


class JunkScanner:
    def __init__(self, categories: list[JunkCategory] | None = None) -> None:
        self.categories = categories if categories is not None else self.default_categories()

    @staticmethod
    def default_categories() -> list[JunkCategory]:
        home = Path.home()
        cache = home / ".cache"
        return [
            JunkCategory(
                "Papelera",
                "user-trash-symbolic",
                [home / ".local/share/Trash/files", home / ".local/share/Trash/info"],
                empty=True,
            ),
            JunkCategory(
                "Caché de Miniaturas",
                "image-x-generic-symbolic",
                [cache / "thumbnails"],
            ),
            JunkCategory(
                "Caché de Navegadores",
                "applications-internet-symbolic",
                [cache / name for name in BROWSER_DIRS],
            ),
            JunkCategory(
                "Caché del Sistema",
                "drive-harddisk-symbolic",
                [cache],
                exclude=EXCLUDED,
            ),
            JunkCategory(
                "Logs de Usuario",
                "text-x-generic-symbolic",
                [
                    home / ".local/share/recently-used.xbel",
                    home / ".local/share/zeitgeist",
                    home / ".xsession-errors",
                ],
            ),
        ]

    def refresh(self) -> None:
        for category in self.categories:
            category.refresh()

    def total_files(self) -> int:
        return sum(len(c.files) for c in self.categories)

    def total_size_mb(self) -> float:
        return sum(c.size_mb for c in self.categories)


def trash_file(path) -> bool:
    """Envía un archivo a la papelera del sistema vía Gio (nunca os.remove)."""
    if not Path(path).exists():
        return False

    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    try:
        Gio.File.new_for_path(str(path)).trash(None)
    except GLib.Error:
        return False
    return True


def empty_trash() -> None:
    """Vacía la papelera del sistema: borra Trash/files e info y las recrea vacías.

    La papelera nunca se envía a sí misma con trash_file().
    """
    trash_root = Path.home() / ".local/share/Trash"
    for sub in ("files", "info"):
        target = trash_root / sub
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)