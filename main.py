import pathlib
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, GLib, Gtk

from leoclean.core.scanner import (
    CATEGORIES,
    DiskScanner,
    LargeFile,
    ScanReport,
    mime_category,
)


class FilesView(Gtk.ScrolledWindow):
    def __init__(self) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)

        self._rows: list[tuple[LargeFile, Adw.ActionRow]] = []
        self._current_category = "Todo"

        self.stats_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.append(self.stats_box)

        self.status_label = Gtk.Label(label="Listo para escanear", xalign=0.0)
        self.status_label.add_css_class("dim-label")
        box.append(self.status_label)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Buscar archivos por nombre…")
        self.search.connect("search-changed", lambda _s: self._apply_filter())
        box.append(self.search)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_fraction(0.0)
        self.progress_bar.set_visible(False)
        box.append(self.progress_bar)

        self.group = Adw.PreferencesGroup(title="Archivos más grandes", description="")
        box.append(self.group)

        clamp = Adw.Clamp(maximum_size=900)
        clamp.set_child(box)
        self.set_child(clamp)

        self._pulse_id: int | None = None

    def _stat_card(self, title: str, value: str) -> Gtk.Widget:
        value_label = Gtk.Label(label=value, xalign=0.0)
        value_label.add_css_class("title-2")
        title_label = Gtk.Label(label=title, xalign=0.0)
        title_label.add_css_class("dim-label")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.append(value_label)
        card.append(title_label)
        card.set_hexpand(True)
        card.add_css_class("card")
        return card

    def _build_stats(self, report: ScanReport | None) -> None:
        child = self.stats_box.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self.stats_box.remove(child)
            child = next_child

        if report is None:
            return

        self.stats_box.append(self._stat_card("Archivos", f"{report.total_files:,}"))
        self.stats_box.append(
            self._stat_card("Tamaño total", f"{report.total_size_mb:.2f} MB")
        )
        lines = "\n".join(
            f"{name}: {info.size_mb:.2f} MB · {info.n_files} f"
            for name, info in report.categories.items()
        )
        self.stats_box.append(self._stat_card("Por categoría", lines))

    def _add_row(self, f: LargeFile) -> None:
        row = Adw.ActionRow(title=pathlib.Path(f.path).name)
        row.set_subtitle(f.path)

        size_label = Gtk.Label(label=f"{f.size_mb:.2f} MB")
        size_label.add_css_class("dim-label")
        row.add_suffix(size_label)

        try:
            image = Gtk.Image.new_from_gicon(Gio.content_type_get_icon(f.mime_type))
        except Exception:
            image = Gtk.Image.new_from_icon_name("text-x-generic-symbolic")
        row.add_prefix(image)
        self.group.add(row)
        self._rows.append((f, row))

    def clear_rows(self) -> None:
        child = self.group.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self.group.remove(child)
            child = next_child

    def set_scanning(self, folder: str) -> None:
        self._rows = []
        self.clear_rows()
        self.status_label.set_label(f"Escaneando {folder}…")
        self.progress_bar.set_visible(True)
        self.progress_bar.pulse()
        self._pulse_id = GLib.timeout_add(100, self._on_tick)

    def _on_tick(self) -> bool:
        self.progress_bar.pulse()
        return True

    def show_results(self, report: ScanReport | None, folder: str, error: str = "") -> None:
        if self._pulse_id is not None:
            GLib.source_remove(self._pulse_id)
            self._pulse_id = None
        self.progress_bar.set_visible(False)

        self._rows = []
        self.clear_rows()
        self._build_stats(report)

        if error:
            self.status_label.set_label(f"Error al escanear: {error}")
            return

        if report is None:
            self.status_label.set_label("Sin resultados")
            return

        for f in report.largest:
            self._add_row(f)
        self.status_label.set_label(f"{folder} — {len(report.largest)} archivos más grandes")
        self._apply_filter()

    def set_category(self, category: str) -> None:
        self._current_category = category
        self._apply_filter()

    def _apply_filter(self) -> None:
        if not self._rows:
            return
        text = self.search.get_text().strip().lower()
        shown = 0
        for f, row in self._rows:
            ok_cat = (
                self._current_category == "Todo"
                or mime_category(f.mime_type) == self._current_category
            )
            name = pathlib.Path(f.path).name.lower()
            ok_search = text in name if text else True
            visible = ok_cat and ok_search
            row.set_visible(visible)
            if visible:
                shown += 1
        self.status_label.set_label(f"Mostrando {shown} de {len(self._rows)} archivos")


class MainWindow(Adw.ApplicationWindow):
    CATEGORY_ITEMS = ("Todo",) + CATEGORIES
    CATEGORY_ICONS = {
        "Todo": "view-list-symbolic",
        "Videos": "video-x-generic-symbolic",
        "Imágenes": "image-x-generic-symbolic",
        "Documentos": "x-office-document-symbolic",
        "Comprimidos": "package-x-generic-symbolic",
    }

    def __init__(self, app: Adw.Application, default_path: str) -> None:
        super().__init__(application=app)
        self.set_default_size(980, 640)
        self.scanner = DiskScanner(default_path, top_n=100)
        self._current_path = default_path

        headerbar = Adw.HeaderBar()
        self.title_widget = Adw.WindowTitle(title="Leoclean", subtitle=default_path)
        headerbar.set_title_widget(self.title_widget)

        scan_button = Gtk.Button(icon_name="folder-open-symbolic")
        scan_button.set_tooltip_text("Seleccionar carpeta y escanear")
        scan_button.add_css_class("flat")
        scan_button.connect("clicked", self._on_select_folder)
        headerbar.pack_start(scan_button)

        refresh_button = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_button.set_tooltip_text("Reescanear")
        refresh_button.add_css_class("flat")
        refresh_button.connect("clicked", lambda _b: self._start_scan())
        headerbar.pack_start(refresh_button)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(headerbar)

        self.files_view = FilesView()
        self.files_view.set_vexpand(True)
        self.files_view.set_hexpand(True)

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        content.append(self._build_sidebar())
        content.append(self.files_view)

        toolbar.set_content(content)
        self.set_content(toolbar)

        self._start_scan()

    def _build_sidebar(self) -> Gtk.Widget:
        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        for name in self.CATEGORY_ITEMS:
            row = Adw.ActionRow(title=name)
            row.add_prefix(
                Gtk.Image.new_from_icon_name(self.CATEGORY_ICONS[name])
            )
            listbox.append(row)
        listbox.connect("row-selected", self._on_category_selected)
        listbox.select_row(listbox.get_row_at_index(0))

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(listbox)
        scroller.set_size_request(220, -1)
        scroller.add_css_class("navigation-sidebar")
        return scroller

    def _on_category_selected(self, listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        self.files_view.set_category(self.CATEGORY_ITEMS[row.get_index()])

    def _set_folder(self, path: str) -> None:
        self._current_path = path
        self.title_widget.set_subtitle(path)
        self.scanner = DiskScanner(path, top_n=100)
        self._start_scan()

    def _start_scan(self) -> None:
        self.files_view.set_scanning(self._current_path)
        thread = threading.Thread(target=self._scan_worker, daemon=True)
        thread.start()

    def _scan_worker(self) -> None:
        try:
            report: ScanReport = self.scanner.scan()
            error = ""
        except Exception as exc:  # noqa: BLE001
            report = None
            error = str(exc)
        GLib.idle_add(self.files_view.show_results, report, self._current_path, error)

    def _on_select_folder(self, _button: Gtk.Button) -> None:
        if hasattr(Gtk, "FileDialog"):
            dialog = Gtk.FileDialog()
            dialog.select_folder(callback=self._on_folder_selected)
            return

        chooser = Gtk.FileChooserNative(
            title="Seleccionar carpeta",
            transient_for=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        chooser.connect("response", self._on_chooser_response)
        chooser.show()

    def _on_folder_selected(self, dialog: Gtk.FileDialog, result: Gio.Task) -> None:
        try:
            folder = dialog.select_folder_finish(result).get_path()
        except GLib.Error:
            return
        self._set_folder(folder)

    def _on_chooser_response(self, chooser: Gtk.FileChooserNative, response: int) -> None:
        if response == Gtk.ResponseType.ACCEPT:
            file = chooser.get_file()
            if file is not None:
                self._set_folder(file.get_path())
        chooser.unref()


class LeocleanApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id="io.github.leoclean")
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        self.connect("activate", self.on_activate)

    def on_activate(self, app: Adw.Application) -> None:
        win = self.props.active_window
        if win is None:
            args = [a for a in sys.argv[1:] if not a.startswith("-")]
            default_path = args[0] if args else str(pathlib.Path.home())
            win = MainWindow(app, default_path)
        win.present()


def main() -> None:
    app = LeocleanApp()
    app.run(sys.argv)


if __name__ == "__main__":
    main()