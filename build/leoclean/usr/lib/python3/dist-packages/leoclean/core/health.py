import glob
import os
from pathlib import Path


def disk_usage() -> dict:
    """Uso de disco de / y ~. Devuelve {path: {total_gb, used_gb, free_gb, percent}}."""
    result = {}
    for label, path in (("/", "/"), ("/home", str(Path.home()))):
        try:
            vfs = os.statvfs(path)
            total = vfs.f_blocks * vfs.f_frsize
            free = vfs.f_bavail * vfs.f_frsize
            used = total - free
            result[label] = {
                "total_gb": total / (1024**3),
                "used_gb": used / (1024**3),
                "free_gb": free / (1024**3),
                "percent": (used / total * 100) if total else 0.0,
            }
        except (OSError, ValueError):
            result[label] = None
    return result


def mem_info() -> dict | None:
    """RAM total y disponible en GB desde /proc/meminfo. None si no está disponible."""
    try:
        values = {}
        with open("/proc/meminfo") as fh:
            for line in fh:
                if ":" not in line:
                    continue
                key, rest = line.split(":", 1)
                try:
                    values[key.strip()] = float(rest.strip().split()[0])
                except (ValueError, IndexError):
                    continue
        total_kb = values.get("MemTotal")
        available_kb = values.get("MemAvailable")
        if total_kb is None or available_kb is None:
            return None
        return {
            "total_gb": total_kb / (1024 * 1024),
            "available_gb": available_kb / (1024 * 1024),
        }
    except (OSError, ValueError):
        return None


def cpu_temp() -> float | None:
    """Temperatura media de las zonas térmicas en °C. None si no existen."""
    temps = []
    try:
        zones = sorted(glob.glob("/sys/class/thermal/thermal_zone*"))
    except OSError:
        return None
    for zone in zones:
        try:
            with open(f"{zone}/temp") as fh:
                raw = int(fh.read().strip())
            temps.append(raw / 1000.0)
        except (OSError, ValueError):
            continue
    if not temps:
        return None
    return sum(temps) / len(temps)


def battery() -> int | None:
    """Nivel de batería en % de la primera BAT* disponible. None si no hay batería."""
    try:
        batteries = sorted(glob.glob("/sys/class/power_supply/BAT*"))
    except OSError:
        return None
    for battery_dir in batteries:
        try:
            with open(f"{battery_dir}/capacity") as fh:
                return int(fh.read().strip())
        except (OSError, ValueError):
            continue
    return None