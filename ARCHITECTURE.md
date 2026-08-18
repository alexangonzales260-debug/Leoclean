# Leoclean — Plano Arquitectónico

App de limpieza y análisis de disco para Linux GNOME (estilo CleanMyMac).
**Stack:** Python 3.12+ · GTK4 · Libadwaita 1.4+ · Build con Meson.

---

## 1. Estructura de carpetas

```
leoclean/
├── pyproject.toml                  # metadatos, deps de dev (pytest)
├── meson.build                     # build + tests + instalación
├── ARCHITECTURE.md
├── README.md
├── LICENSE
├── debian/                         # → §3
├── data/
│   ├── meson.build
│   ├── io.github.leoclean.gschema.xml   # ajustes (GSettings)
│   ├── io.github.leoclean.desktop.in    # entrada de menú GNOME
│   ├── ui/                              # Blueprints GTK4 (GtkBuilder)
│   │   ├── home.ui
│   │   ├── storage.ui
│   │   ├── files.ui
│   │   └── categories.ui
│   └── icons/leoclean.svg
├── leoclean/
│   ├── __init__.py
│   ├── __main__.py                      # `python -m leoclean` (CLI debug)
│   ├── application.py                   # Gtk.Application (GAction, ventana única)
│   ├── window.py                        # Adw.ApplicationWindow
│   ├── core/                            # SIN dependencia de GTK → testeable puro
│   │   ├── __init__.py
│   │   ├── model.py                     # dataclasses: NodeEntry, Cleanable, Category
│   │   ├── scanner.py                   # escaneo recursivo multihilo + sumas de tamaño
│   │   └── categorizer.py               # clasifica archivos por tipo de limpieza
│   └── ui/
│       ├── __init__.py
│       ├── home.py                      # resumen de disco (barras, total usado)
│       ├── storage.py                   # árbol de carpetas por peso
│       ├── files.py                     # top-N archivos más pesados
│       ├── categories.py                # categorías limpiables (cachés, papelera, ...)
│       └── widgets/                     # widgets reutilizables (ej. barra de uso)
├── tests/
│   ├── conftest.py                      # fixtures en /tmp
│   ├── test_model.py
│   ├── test_scanner.py
│   └── test_categorizer.py
└── po/                                  # traducciones (gettext) — opcional, fase 4
```

**Regla de capas:** `core/` nunca importa GTK (puro Python + stdlib), `ui/` consume `core/` vía callbacks `GLib.idle_add`. Escaneo en hilos → la UI nunca se bloquea.

**Regla de empaquetado:** Todo módulo nuevo en `leoclean/core/` debe ser empaquetado por `build.sh` (`build.sh` copia todos los `*.py` de `leoclean/core/` al `.deb`, excluyendo `__pycache__`).

**Regla de papelera:** Nunca aplicar `trash_file` a rutas dentro de `~/.local/share/Trash`: la papelera se vacía (`empty_trash()`), no se envía a sí misma.

**Regla de limpieza de vistas:** `clear_rows` debe filtrar con `isinstance(child, Adw.ActionRow)` y eliminar solo filas, nunca el GtkBox interno de un `Adw.PreferencesGroup`.

---

## 2. Librerías (3) para escaneo y cálculo de tamaños

| Librería | Uso concreto |
|---|---|
| **scandir** | Traversal recursivo C-acelerado. `scandir()` devuelve `DirEntry` y permite leer `stat_size` sin stat extra → Tamaño de cada **carpeta** = suma acumulada de `entry.stat().st_size` en un árbol de nodos en memoria; lista a la vez de **archivos pesados**. |
| **humanize** | Formateo de bytes (`B/KB/MB/GB`) y fechas en la UI, y para el corte de "archivos pesados" (>100 MB). |
| **filetype** | Detección real por magic bytes (imagen, vídeo, documento, ejecutable, caché) para agrupar elementos limpiables por categoría sin fiarnos solo de la extensión. |

**Descartado:** `os.walk` (lento, hace stat duplicado), `pathlib.rglob` (mismo problema, sin `DirEntry`).

---

## 3. Empaquetado Debian

```
debian/
├── control               # metadatos + Depends: python3, python3-gi, gir1.2-gtk-4.0,
│                         # gir1.2-adw-1, python3-scandir, python3-humanize, python3-filetype
├── rules                 # Meson backend: `dh $@ --buildsystem=meson`
├── changelog             # historial de versiones
├── copyright             # licencia + upstream
├── compat                # 13 (debhelper)
├── source/
│   └── format            # "3.0 (quilt)"
├── install               # leoclean.install: mapea /usr/bin/leoclean, /usr/share/...
│                         # (gschema, .desktop, icons, .ui, resources)
└── postinst              # glib-compile-schemas + gtk-update-icon-cache + update-desktop-database
```

La entrada `.desktop`, el esquema GSettings y los iconos viven en `data/` y **se instalan** vía `debian/install` (no se duplican en `debian/`).

---

## 4. Plan de implementación en 4 fases atómicas

**Fase 1 — Esqueleto GTK4/Libadwaita**
- Estructura de carpetas + `pyproject.toml` + `meson.build` base.
- `application.py` + `window.py`: `Adw.ApplicationWindow` con header bar y vista Home vacía.
- Entrada ejecutable `leoclean` funcional.
- ✔ Criterio: `leoclean` abre una ventana Libadwaita mínima.

**Fase 2 — Motor de escaneo (core/)**
- `model.py` (dataclasses) + `scanner.py` + `categorizer.py`.
- Escaneo asíncrono: hilos + `GTask`, actualización incremental vía `GLib.idle_add`.
- Cálculo de tamaños de carpeta, top-N pesados y categorización con `scandir`/`filetype`.
- Tests `pytest` contra fixtures temporales.
- ✔ Criterio: `python -m leoclean --scan <dir>` imprime tamaños correctos en CLI.

**Fase 3 — UI funcional**
- Vista Storage: árbol de carpetas con barras de porcentaje.
- Vista Files: top-N archivos pesados, ordenable.
- Vista Categories: cachés/papelera/etc. con acción de limpieza → **mover a Papelera** (nunca `rm`).
- Progreso en vivo y cancelación del escaneo.
- ✔ Criterio: escaneo de `/` con UI fluida; borrado con confirmación.

**Fase 4 — Empaquetado y release**
- `gschema.xml`, `.desktop`, iconos, GSResources de Blueprints.
- `debian/` completo (control, rules, install, postinst, changelog…).
- i18n con `po/` (gettext).
- ✔ Criterio: `dpkg-buildpackage -us -uc` produce un `.deb` que se instala, abre la app y aparece en el menú de GNOME.