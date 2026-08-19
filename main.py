import pathlib
import sys
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from leoclean.core import autostart, health
from leoclean.core.cleaner import JunkScanner, empty_trash, trash_file
from leoclean.core.scanner import (
    CATEGORIES,
    DiskScanner,
    LargeFile,
    ScanReport,
    mime_category,
)

CSS = """
window.background {
    background-color: #1e1e2e;
}

.card {
    border-radius: 12px;
    background-color: #2a2a3c;
    border: 1px solid #3a3a4c;
    padding: 12px;
}

.card .title-2 {
    color: #cdd6f4;
}

.preferences-group {
    background-color: #2a2a3c;
    border-radius: 12px;
}

.scan-button {
    border-radius: 9999px;
    min-width: 120px;
    min-height: 120px;
    background-image: none;
    background-color: #7c3aed;
    color: #ffffff;
    border: none;
}

.scan-button:hover {
    background-color: #8b4af0;
}

.scan-button:active {
    background-color: #6b2bd3;
}

.scan-button:hover:disabled {
    background-color: #3a3a4c;
}

.scan-button label {
    font-weight: bold;
    font-size: 16px;
}

.scan-button.small {
    min-width: 110px;
    min-height: 44px;
    border-radius: 9999px;
}

.scan-button.small label {
    font-size: 14px;
}
"""


class FilesView(Gtk.ScrolledWindow):
    def __init__(self, on_scan=None) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)

        scan_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, halign=Gtk.Align.CENTER)
        scan_button = Gtk.Button(label="ESCANEAR")
        scan_button.add_css_class("scan-button")
        if on_scan is not None:
            scan_button.connect("clicked", lambda _b: on_scan())
        scan_holder.append(scan_button)
        box.append(scan_holder)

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
        for _f, row in self._rows:
            self.group.remove(row)
        self._rows.clear()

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


class CleanupView(Gtk.ScrolledWindow):
    __gsignals__ = {
        "cleanup-progress": (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        "cleanup-finished": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, on_confirm_clean=None) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)

        button_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, halign=Gtk.Align.CENTER)
        self.clean_button = Gtk.Button(label="LIMPIAR TODO")
        self.clean_button.add_css_class("scan-button")
        if on_confirm_clean is not None:
            self.clean_button.connect("clicked", lambda _b: on_confirm_clean())
        button_holder.append(self.clean_button)
        box.append(button_holder)

        self.status_label = Gtk.Label(label="Listo para limpiar", xalign=0.0)
        self.status_label.add_css_class("dim-label")
        box.append(self.status_label)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_show_text(True)
        self.progress_bar.set_fraction(0.0)
        self.progress_bar.set_visible(False)
        box.append(self.progress_bar)

        self.group = Adw.PreferencesGroup(title="Categorías de limpieza", description="")
        box.append(self.group)
        self._rows: list[Adw.ActionRow] = []

        clamp = Adw.Clamp(maximum_size=900)
        clamp.set_child(box)
        self.set_child(clamp)

    def clear_rows(self) -> None:
        for row in self._rows:
            self.group.remove(row)
        self._rows.clear()

    def populate(self, junk_scanner: JunkScanner) -> None:
        self.clear_rows()
        for cat in junk_scanner.categories:
            row = Adw.ActionRow(title=cat.name)
            row.set_subtitle(f"{len(cat.files)} archivos")
            row.add_prefix(Gtk.Image.new_from_icon_name(cat.icon))

            size_label = Gtk.Label(label=f"{cat.size_mb:.2f} MB")
            size_label.add_css_class("dim-label")
            row.add_suffix(size_label)
            self.group.add(row)
            self._rows.append(row)

    def set_status(self, text: str) -> None:
        self.status_label.set_label(text)

    def set_cleaning(self, active: bool) -> None:
        self.clean_button.set_sensitive(not active)
        if active:
            self.set_status("Limpiando…")
            self.progress_bar.set_visible(True)
            self.progress_bar.set_fraction(0.0)
        else:
            self.progress_bar.set_visible(False)


def collect_health() -> dict[str, str]:
    data: dict[str, str] = {}

    usage = health.disk_usage()
    root = usage.get("/")
    home = usage.get("/home")
    for key, entry in (("Disco /", root), ("Disco /home", home)):
        if entry is None:
            data[key] = "No disponible"
        else:
            data[key] = (
                f"{entry['used_gb']:.1f} de {entry['total_gb']:.1f} GB usados"
                f" ({entry['percent']:.0f}%)"
            )

    mem = health.mem_info()
    if mem is None:
        data["Memoria"] = "No disponible"
    else:
        data["Memoria"] = (
            f"{mem['available_gb']:.1f} GB libres de {mem['total_gb']:.1f} GB"
        )

    temp = health.cpu_temp()
    data["CPU"] = f"{temp:.1f} °C" if temp is not None else "No disponible"

    level = health.battery()
    data["Batería"] = f"{level}%" if level is not None else "Sin batería"

    return data


class HealthView(Gtk.ScrolledWindow):
    def __init__(self, on_refresh=None) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)

        button_holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, halign=Gtk.Align.CENTER)
        refresh_button = Gtk.Button(label="ACTUALIZAR")
        refresh_button.add_css_class("scan-button")
        refresh_button.add_css_class("small")
        if on_refresh is not None:
            refresh_button.connect("clicked", lambda _b: on_refresh())
        button_holder.append(refresh_button)
        box.append(button_holder)

        self.status_label = Gtk.Label(label="…", xalign=0.0)
        self.status_label.add_css_class("dim-label")
        box.append(self.status_label)

        self._cards: dict[str, Gtk.Label] = {}

        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        for title in ("Disco /", "Disco /home", "Memoria"):
            row1.append(self._make_card(title))
        for title in ("CPU", "Batería"):
            row2.append(self._make_card(title))
        box.append(row1)
        box.append(row2)

        clamp = Adw.Clamp(maximum_size=900)
        clamp.set_child(box)
        self.set_child(clamp)

    def _make_card(self, title: str) -> Gtk.Widget:
        value_label = Gtk.Label(label="—", xalign=0.0)
        value_label.add_css_class("title-2")
        title_label = Gtk.Label(label=title, xalign=0.0)
        title_label.add_css_class("dim-label")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.append(value_label)
        card.append(title_label)
        card.set_hexpand(True)
        card.add_css_class("card")
        self._cards[title] = value_label
        return card

    def update(self, data: dict[str, str]) -> None:
        for title, value in data.items():
            if title in self._cards:
                self._cards[title].set_label(value)
        self.status_label.set_label(f"Actualizado a las {time.strftime('%H:%M:%S')}")


class AutostartView(Gtk.ScrolledWindow):
    def __init__(self, on_toggle=None) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)

        self.status_label = Gtk.Label(label="…", xalign=0.0)
        self.status_label.add_css_class("dim-label")
        box.append(self.status_label)

        self.group = Adw.PreferencesGroup(title="Programas de inicio", description="")
        box.append(self.group)
        self._rows: list[Adw.ActionRow] = []
        self._on_toggle = on_toggle

        clamp = Adw.Clamp(maximum_size=900)
        clamp.set_child(box)
        self.set_child(clamp)

    def clear_rows(self) -> None:
        for row in self._rows:
            self.group.remove(row)
        self._rows.clear()

    def _on_switch_state(self, switch: Gtk.Switch, state: bool, entry: dict) -> bool:
        if self._on_toggle is not None:
            self._on_toggle(entry, state)
        return True

    def populate(self, entries: list[dict]) -> None:
        self.clear_rows()
        for entry in entries:
            row = Adw.ActionRow(title=entry["name"])
            subtitle = entry["comment"] or "Sin descripción"
            row.set_subtitle(f"{subtitle} · {entry['origin']}")

            switch = Gtk.Switch()
            switch.set_active(entry["enabled"])
            switch.connect("state-set", self._on_switch_state, entry)
            row.set_activatable_widget(switch)
            row.add_suffix(switch)

            self.group.add(row)
            self._rows.append(row)
        self.status_label.set_label(f"{len(entries)} programas de inicio")


def _placeholder_view(text: str) -> Gtk.Widget:
    label = Gtk.Label(label="Próximamente", hexpand=True, vexpand=True)
    label.add_css_class("title-1")
    label.add_css_class("dim-label")
    return label


class MainWindow(Adw.ApplicationWindow):
    MODULES = (
        ("Limpieza", "user-trash-symbolic", "limpieza"),
        ("Archivos Grandes", "folder-open-symbolic", "archivos"),
        ("Salud", "emblem-important-symbolic", "salud"),
        ("Arranque", "system-run-symbolic", "arranque"),
    )

    def __init__(self, app: Adw.Application, default_path: str) -> None:
        super().__init__(application=app)
        self.set_default_size(980, 640)
        self.scanner = DiskScanner(default_path, top_n=100)
        self._current_path = default_path
        self.junk = JunkScanner()
        self._cleaning = False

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

        self.files_view = FilesView(on_scan=self._start_scan)
        self.files_view.set_vexpand(True)
        self.files_view.set_hexpand(True)

        self.cleanup_view = CleanupView(on_confirm_clean=self._confirm_clean)
        self.cleanup_view.set_vexpand(True)
        self.cleanup_view.set_hexpand(True)
        self.cleanup_view.connect("cleanup-progress", self._on_cleanup_progress)
        self.cleanup_view.connect("cleanup-finished", self._on_cleanup_finished)

        self.health_view = HealthView(on_refresh=self._refresh_health)
        self.health_view.set_vexpand(True)
        self.health_view.set_hexpand(True)

        self.autostart_view = AutostartView(on_toggle=self._on_autostart_toggle)
        self.autostart_view.set_vexpand(True)
        self.autostart_view.set_hexpand(True)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(self.files_view, "archivos")
        self.stack.add_named(self.cleanup_view, "limpieza")
        self.stack.add_named(self.health_view, "salud")
        self.stack.add_named(self.autostart_view, "arranque")
        for name, _icon, key in self.MODULES:
            if key not in ("archivos", "limpieza", "salud", "arranque"):
                self.stack.add_named(_placeholder_view(name), key)
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        content.append(self._build_sidebar())
        content.append(self.stack)

        toolbar.set_content(content)
        self.set_content(toolbar)

        self.stack.set_visible_child_name("archivos")
        self._start_scan()
        self._refresh_cleanup_panel()
        self._refresh_health()
        self._refresh_autostart()

    def _build_sidebar(self) -> Gtk.Widget:
        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        for name, icon, _key in self.MODULES:
            row = Adw.ActionRow(title=name)
            row.add_prefix(Gtk.Image.new_from_icon_name(icon))
            listbox.append(row)
        listbox.connect("row-selected", self._on_module_selected)
        listbox.select_row(listbox.get_row_at_index(1))

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(listbox)
        scroller.set_size_request(220, -1)
        scroller.add_css_class("navigation-sidebar")
        return scroller

    def _on_module_selected(self, listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        _name, _icon, key = self.MODULES[row.get_index()]
        self.stack.set_visible_child_name(key)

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

    def _refresh_cleanup_panel(self) -> None:
        thread = threading.Thread(target=self._cleanup_refresh_worker, daemon=True)
        thread.start()

    def _cleanup_refresh_worker(self) -> None:
        self.junk.refresh()
        GLib.idle_add(self.cleanup_view.populate, self.junk)

    def _refresh_health(self) -> None:
        thread = threading.Thread(target=self._health_worker, daemon=True)
        thread.start()

    def _health_worker(self) -> None:
        data = collect_health()
        GLib.idle_add(self.health_view.update, data)

    def _refresh_autostart(self) -> None:
        thread = threading.Thread(target=self._autostart_worker, daemon=True)
        thread.start()

    def _autostart_worker(self) -> None:
        entries = autostart.list_entries()
        GLib.idle_add(self.autostart_view.populate, entries)

    def _on_autostart_toggle(self, entry: dict, enabled: bool) -> None:
        autostart.set_enabled(entry, enabled)

    def _confirm_clean(self) -> None:
        total = self.junk.total_files()
        if total == 0:
            self.cleanup_view.set_status("Sin basura detectable para limpiar")
            return
        size = self.junk.total_size_mb()
        message = f"¿Enviar a la Papelera {total} archivos ({size:.2f} MB)?"

        if hasattr(Adw, "MessageDialog"):
            dialog = Adw.MessageDialog(
                transient_for=self, heading="Limpiar todo", body=message
            )
            dialog.add_response("cancel", "Cancelar")
            dialog.add_response("clean", "Limpiar")
            dialog.set_default_response("cancel")
            dialog.connect("response", self._on_clean_response_new)
            dialog.present()
            return

        dialog = Gtk.Dialog(title="Limpiar todo", transient_for=self, modal=True)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Limpiar", Gtk.ResponseType.ACCEPT)
        label = Gtk.Label(label=message)
        label.set_margin_top(18)
        label.set_margin_bottom(18)
        label.set_margin_start(18)
        label.set_margin_end(18)
        dialog.get_content_area().append(label)
        dialog.connect("response", self._on_clean_response_legacy)
        dialog.present()

    def _on_clean_response_new(self, dialog: Adw.MessageDialog, response: str) -> None:
        dialog.destroy()
        if response == "clean":
            self._begin_cleanup()

    def _on_clean_response_legacy(self, dialog: Gtk.Dialog, response: int) -> None:
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT:
            self._begin_cleanup()

    def _begin_cleanup(self) -> None:
        if self._cleaning:
            return
        self._cleaning = True
        self.cleanup_view.set_cleaning(True)
        thread = threading.Thread(target=self._cleanup_worker, daemon=True)
        thread.start()

    def _cleanup_worker(self) -> None:
        self.junk.refresh()
        total = self.junk.total_files()
        done = 0
        for cat in self.junk.categories:
            if getattr(cat, "empty", False):
                empty_trash()
                done += len(cat.files)
                GLib.idle_add(self.cleanup_view.emit, "cleanup-progress", done, total)
            else:
                for file_path in cat.files:
                    trash_file(file_path)
                    done += 1
                    if done == total or done % 10 == 0:
                        GLib.idle_add(
                            self.cleanup_view.emit, "cleanup-progress", done, total
                        )
        self.junk.refresh()
        GLib.idle_add(self.cleanup_view.emit, "cleanup-finished")

    def _on_cleanup_progress(self, _view, done: int, total: int) -> None:
        fraction = 1.0 if total <= 0 else min(done / total, 1.0)
        self.cleanup_view.progress_bar.set_fraction(fraction)
        self.cleanup_view.progress_bar.set_text(f"{done} / {total}")

    def _on_cleanup_finished(self, _view) -> None:
        self._cleaning = False
        self.cleanup_view.set_cleaning(False)
        self.cleanup_view.populate(self.junk)
        self.cleanup_view.set_status(
            f"Limpieza completada — {self.junk.total_files()} archivos restantes"
        )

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

        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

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