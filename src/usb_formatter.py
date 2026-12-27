"""
usb_formatter.py — Formateo de memorias USB con un clic (solo Windows).

Pensado para usuarios sin conocimientos técnicos: lista SOLO las
unidades extraíbles USB y las formatea con Format-Volume de PowerShell.

Seguridad (doble):
- La lista excluye por construcción cualquier disco de sistema o de
  arranque (IsSystem / IsBoot) y, en el lado de Python, la letra C:
  jamás aparece como opción.
- format_usb() valida la letra (una sola, distinta de C), vuelve a
  comprobar justo antes de formatear que la unidad sigue siendo un
  USB extraíble, y solo entonces formatea.

En macOS y Android no hace nada: lista vacía y error controlado.
"""

from __future__ import annotations

import json
import platform
import subprocess

SUPPORTED_FS = ("FAT32", "exFAT", "NTFS")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_supported() -> bool:
    """El formateo USB solo está disponible en Windows."""
    return platform.system() == "Windows"


def sanitize_label(label: str) -> str:
    """Deja solo letras, números, espacios, guiones y guiones bajos."""
    cleaned = "".join(
        c for c in (label or "") if c.isalnum() or c in " -_"
    )
    cleaned = " ".join(cleaned.split())
    return cleaned[:32] if cleaned else "USB"


def _run_powershell(script: str, timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive",
         "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, timeout=timeout,
        creationflags=_NO_WINDOW,
    )


_LIST_SCRIPT = r"""
$out = @()
$disks = Get-Disk | Where-Object {
    $_.BusType -eq 'USB' -and -not $_.IsSystem -and -not $_.IsBoot
}
foreach ($disk in $disks) {
    $parts = Get-Partition -DiskNumber $disk.Number |
        Where-Object { $_.DriveLetter }
    foreach ($part in $parts) {
        $vol = Get-Volume -DriveLetter $part.DriveLetter -ErrorAction SilentlyContinue
        if ($vol) {
            $out += [PSCustomObject]@{
                letter     = [string]$part.DriveLetter
                label      = [string]$vol.FileSystemLabel
                size_gb    = [math]::Round($vol.Size / 1GB)
                filesystem = [string]$vol.FileSystem
            }
        }
    }
}
$out | ConvertTo-Json -Compress
"""


def list_removable_drives() -> list[dict]:
    """
    Unidades USB extraíbles conectadas, sin C: ni discos de sistema.

    Devuelve dicts {letter, label, size_gb, filesystem}. En sistemas
    que no sean Windows, o si algo falla, devuelve la lista vacía.
    """
    if not is_supported():
        return []
    try:
        result = _run_powershell(_LIST_SCRIPT, timeout=30)
        raw = (result.stdout or "").strip()
        if result.returncode != 0 or not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, dict):
            data = [data]
    except Exception:
        return []

    drives = []
    for item in data if isinstance(data, list) else []:
        try:
            letter = str(item.get("letter") or "").strip().upper()
            if len(letter) != 1 or not letter.isalpha() or letter == "C":
                continue
            label = str(item.get("label") or "").strip() or "Sin nombre"
            filesystem = str(item.get("filesystem") or "").strip() or "Sin formato"
            drives.append({
                "letter": letter,
                "label": label,
                "size_gb": int(round(float(item.get("size_gb") or 0))),
                "filesystem": filesystem,
            })
        except Exception:
            continue
    return sorted(drives, key=lambda d: d["letter"])


def _format_script(letter: str, filesystem: str, label: str) -> str:
    return (
        f'Format-Volume -DriveLetter {letter} -FileSystem {filesystem} '
        f'-NewFileSystemLabel "{label}" -Confirm:$false -Force'
    )


def _readable_error(stderr: str) -> str:
    text = (stderr or "").strip()
    low = text.lower()
    if "access" in low and "denied" in low or "denegado" in low or "0x80070005" in low:
        return ("Windows no ha dado permiso para formatear. Cierra "
                "cualquier ventana que esté usando el USB y, si sigue "
                "fallando, abre TubeAudio como administrador.")
    if "in use" in low or "being used" in low or "en uso" in low:
        return ("El USB está en uso por otro programa. Ciérralo todo "
                "y vuelve a intentarlo.")
    first_line = text.splitlines()[0].strip() if text else ""
    if first_line:
        return f"No se pudo formatear el USB: {first_line}"
    return "No se pudo formatear el USB. Inténtalo de nuevo."


def format_usb(letter: str, label: str = "USB",
               fs: str = "FAT32") -> tuple[bool, str]:
    """
    Formatea rápidamente el USB de la letra dada.

    Devuelve (True, mensaje) o (False, error legible). Si el volumen
    supera los 32 GB y se pidió FAT32, usa exFAT automáticamente
    (límite nativo de Windows) y lo dice en el mensaje.
    """
    if not is_supported():
        return False, "Formatear USB solo está disponible en Windows."

    letter = (letter or "").strip().upper()
    if len(letter) != 1 or not letter.isalpha():
        return False, "La letra de la unidad no es válida."
    if letter == "C":
        return False, "Por seguridad, la unidad C: nunca se formatea."
    if fs not in SUPPORTED_FS:
        return False, "Ese formato no está permitido."

    # Segunda comprobación, justo antes de formatear: la unidad tiene
    # que seguir conectada y seguir siendo un USB extraíble.
    drives = list_removable_drives()
    drive = next((d for d in drives if d["letter"] == letter), None)
    if drive is None:
        return False, ("Ese USB ya no está conectado o ya no se detecta "
                       "como unidad extraíble. No se ha formateado nada.")

    used_fs = fs
    switched = False
    if fs == "FAT32" and drive["size_gb"] > 32:
        used_fs = "exFAT"
        switched = True

    clean_label = sanitize_label(label)
    if used_fs == "FAT32":
        clean_label = clean_label[:11]

    try:
        result = _run_powershell(
            _format_script(letter, used_fs, clean_label), timeout=180
        )
    except subprocess.TimeoutExpired:
        return False, ("El formateo está tardando demasiado. Espera un "
                       "poco y comprueba el USB antes de reintentar.")
    except FileNotFoundError:
        return False, "No se encontró PowerShell en este equipo."
    except Exception as exc:
        return False, f"No se pudo formatear el USB: {exc}"

    if result.returncode != 0:
        return False, _readable_error(result.stderr or "")

    if switched:
        return True, ("USB formateado correctamente. Como es mayor de "
                      "32 GB se ha usado exFAT en vez de FAT32 "
                      "(Windows no permite FAT32 en USB tan grandes).")
    return True, "USB formateado correctamente."
