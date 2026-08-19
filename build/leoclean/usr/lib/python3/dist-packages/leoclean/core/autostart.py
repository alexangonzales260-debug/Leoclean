from pathlib import Path

SYSTEM_AUTOSTART = Path("/etc/xdg/autostart")


def _parse_desktop(path: Path) -> dict | None:
    result = {
        "name": path.stem,
        "comment": "",
        "hidden": False,
        "x_gnome_autostart_enabled": None,
        "nodisplay": False,
    }
    section = None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if stripped.startswith("[") and stripped.endswith("]"):
                    section = stripped[1:-1].strip()
                    continue
                if section != "Desktop Entry" or "=" not in stripped:
                    continue
                key, _, value = stripped.partition("=")
                key = key.strip()
                value = value.strip()
                if key == "Name":
                    result["name"] = value
                elif key == "Comment":
                    result["comment"] = value
                elif key == "Hidden":
                    result["hidden"] = value.lower() == "true"
                elif key == "X-GNOME-Autostart-enabled":
                    result["x_gnome_autostart_enabled"] = value.lower() == "true"
                elif key == "NoDisplay":
                    result["nodisplay"] = value.lower() == "true"
    except OSError:
        return None
    return result


def list_entries() -> list[dict]:
    parsed_map: dict[str, dict] = {}
    user_dir = Path.home() / ".config/autostart"

    for directory, origin in ((SYSTEM_AUTOSTART, "sistema"), (user_dir, "usuario")):
        try:
            files = sorted(directory.glob("*.desktop"))
        except OSError:
            continue
        for path in files:
            parsed = _parse_desktop(path)
            if parsed is None:
                continue
            parsed["origin"] = origin
            parsed["path"] = str(path)
            parsed_map[path.stem] = parsed

    entries = []
    for stem, parsed in parsed_map.items():
        if parsed["nodisplay"]:
            continue
        parsed["enabled"] = not parsed["hidden"] and (
            parsed["x_gnome_autostart_enabled"] is None
            or parsed["x_gnome_autostart_enabled"]
        )
        parsed["name"] = parsed["name"] or stem
        entries.append(parsed)
    entries.sort(key=lambda e: e["name"].lower())
    return entries


def _rewrite_flag(path: Path, hidden: bool, x_enabled: bool) -> bool:
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return False

    section = None
    out: list[str] = []
    hidden_written = x_written = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
            out.append(line)
            continue
        if section != "Desktop Entry":
            out.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key == "Hidden":
            out.append(f"Hidden={'true' if hidden else 'false'}")
            hidden_written = True
        elif key == "X-GNOME-Autostart-enabled":
            out.append(f"X-GNOME-Autostart-enabled={'true' if x_enabled else 'false'}")
            x_written = True
        else:
            out.append(line)

    insert_at = 0
    for i, line in enumerate(out):
        if line.strip().startswith("[Desktop Entry]"):
            insert_at = i + 1
            break
    additions = []
    if not hidden_written:
        additions.append(f"Hidden={'true' if hidden else 'false'}")
    if not x_written:
        additions.append(f"X-GNOME-Autostart-enabled={'true' if x_enabled else 'false'}")
    out = out[:insert_at] + additions + out[insert_at:]

    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n")
    except OSError:
        return False
    return True


def set_enabled(entry: dict, enabled: bool) -> bool:
    if entry["origin"] == "usuario":
        return _rewrite_flag(Path(entry["path"]), hidden=not enabled, x_enabled=enabled)

    stem = Path(entry["path"]).stem
    user_dir = Path.home() / ".config/autostart"
    override = user_dir / f"{stem}.desktop"
    if enabled:
        try:
            override.unlink(missing_ok=True)
        except OSError:
            return False
        return True
    try:
        user_dir.mkdir(parents=True, exist_ok=True)
        override.write_text(
            f"[Desktop Entry]\nType=Application\nName={entry['name']}\nHidden=true\n",
            encoding="utf-8",
        )
    except OSError:
        return False
    return True