"""
updater.py — Auto-actualización de TubeAudio desde GitHub Releases.

Solo biblioteca estándar. Comprueba la última Release del repo, compara
versiones y, si hay una más nueva, descarga el .zip de la plataforma,
lo deja en una carpeta temporal y lanza un script desacoplado
(PowerShell en Windows, .sh en macOS) que espera a que el proceso
actual desaparezca del todo, sustituye los archivos de la
instalación, relanza la app y se borra a sí mismo.

Nunca toca ~/.tubeaudio/ (ni settings.json ni el ffmpeg descargado):
solo sustituye la carpeta de instalación del programa.

En Android no se sobrescribe nada: la UI abre la URL del APK en el
navegador y el usuario lo instala encima, como cualquier APK.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

VERSION = "3.0.6"
REPO = "hectorsdelfa-jpg/TubeAudio"
_API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"

ASSET_NAMES = {
    "windows": "TubeAudio-Windows.zip",
    "macos": "TubeAudio-macOS.zip",
    "android": "app-release.apk",
}


class UpdateError(Exception):
    """Error controlado de actualización (mensaje listo para mostrar)."""


def parse_version(v: str) -> tuple[int, ...]:
    """'v1.10.0' -> (1, 10, 0). Comparar tuplas ordena bien las versiones."""
    text = (v or "").strip().lstrip("vV")
    parts = []
    for chunk in text.split("."):
        digits = "".join(c for c in chunk if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) if parts else (0,)


def _is_android() -> bool:
    return (
        sys.platform == "android"
        or hasattr(sys, "getandroidapilevel")
        or bool(os.environ.get("ANDROID_ARGUMENT"))
    )


def platform_key() -> str:
    """'windows' | 'macos' | 'android' | 'other'."""
    if _is_android():
        return "android"
    system = platform.system()
    if system == "Windows":
        return "windows"
    if system == "Darwin":
        return "macos"
    return "other"


def check_for_update() -> dict | None:
    """
    Consulta la última Release de GitHub.

    Devuelve un dict {version, download_url, asset_name, html_url, size}
    si hay una versión más nueva que VERSION con el asset de esta
    plataforma; None si ya está al día, si no hay asset aplicable o si
    la red falla (la comprobación silenciosa nunca molesta con errores).
    """
    key = platform_key()
    asset_name = ASSET_NAMES.get(key)
    if asset_name is None:
        return None
    try:
        request = urllib.request.Request(
            _API_URL,
            headers={"User-Agent": "TubeAudio-Updater",
                     "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None

    tag = str(data.get("tag_name") or "")
    if parse_version(tag) <= parse_version(VERSION):
        return None
    for asset in data.get("assets") or []:
        if asset.get("name") == asset_name:
            return {
                "version": tag.lstrip("vV"),
                "download_url": str(asset.get("browser_download_url") or ""),
                "asset_name": asset_name,
                "html_url": str(data.get("html_url") or ""),
                "size": int(asset.get("size") or 0),
            }
    return None


def _download(url: str, dest: Path, expected_size: int, progress_cb) -> None:
    """Descarga url a dest reportando el porcentaje (0-100) o None."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "TubeAudio-Updater"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        total = int(response.headers.get("Content-Length") or expected_size or 0)
        done = 0
        with open(dest, "wb") as fh:
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress_cb is not None:
                    progress_cb(done * 100.0 / total if total else None)
    if progress_cb is not None:
        progress_cb(100.0)


def _find_root_with_file(folder: Path, filename: str) -> Path | None:
    """La carpeta (dentro de folder) que contiene filename, o None."""
    direct = folder / filename
    if direct.is_file():
        return folder
    for path in folder.rglob(filename):
        if path.is_file():
            return path.parent
    return None


def _find_app_bundle(folder: Path) -> Path | None:
    """El primer paquete .app dentro de folder, o None."""
    if folder.suffix == ".app":
        return folder
    for path in folder.rglob("*.app"):
        if path.is_dir():
            return path
    return None


def _current_app_bundle() -> Path | None:
    """El .app en ejecución (buscando hacia arriba desde sys.executable)."""
    current = Path(sys.executable).resolve()
    for parent in current.parents:
        if parent.suffix == ".app":
            return parent
    return None


def update_cache_dir() -> Path:
    """Carpeta temporal interna para el APK de actualización."""
    return Path(tempfile.gettempdir()) / "tubeaudio_updates"


def cleanup_update_cache() -> None:
    """
    Borra los APK temporales que quedaran de actualizaciones
    anteriores. En Android la actualización se sigue haciendo con el
    navegador (Flet 0.28.3 no puede lanzar el instalador sobre un APK
    en la caché interna: no hay puente con FileProvider), así que
    esta carpeta es el punto donde una futura vía nativa descargaría;
    mantenerla limpia evita que se acumule basura si algún día se usa.
    Nunca lanza: cualquier fallo se ignora.
    """
    try:
        folder = update_cache_dir()
        if folder.is_dir():
            for item in folder.glob("*.apk"):
                try:
                    item.unlink()
                except OSError:
                    pass
    except Exception:
        pass


def can_self_update() -> bool:
    """
    True solo si la app empaquetada puede sustituirse a sí misma:
    Windows con TubeAudio.exe presente, o macOS dentro de un .app.
    En modo desarrollo y en Android, False (toca avisar y que el
    usuario abra la descarga).
    """
    key = platform_key()
    if key == "windows":
        install_dir = Path(os.path.dirname(os.path.abspath(sys.executable)))
        exe_name = Path(sys.executable).name.lower()
        return (
            not exe_name.startswith("python")
            and (install_dir / "TubeAudio.exe").is_file()
        )
    if key == "macos":
        return _current_app_bundle() is not None
    return False


def _launcher_flags() -> int:
    """Flags para lanzar el .cmd SIN ligarlo a esta app.

    Nada de DETACHED_PROCESS (v3.0.2): lanzando powershell.exe
    desacoplado y saliendo al instante con os._exit(0), el
    ayudante moría con el proceso padre antes de arrancar (el
    salto v3.0.0 → v3.0.1 ni siquiera creó el registro). El
    .cmd intermedio, abierto con os.startfile (ShellExecute) o
    con `cmd /c start`, queda fuera del árbol de la app y
    sobrevive a su cierre. Los valores literales son los de la
    API de Windows, iguales en cualquier plataforma.
    """
    flags = 0
    flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return flags


POWERSHELL_FULL_PATH = (
    r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
)


def _launch_update_launcher(cmd_path: Path) -> None:
    """Abre el .cmd lanzador de forma totalmente independiente.

    Primero os.startfile (ShellExecute: el .cmd nace fuera del
    árbol de procesos de la app); si no está disponible, el
    clásico `cmd.exe /c start "" /min` con grupo nuevo y sin
    ventana.
    """
    startfile = getattr(os, "startfile", None)
    if startfile is not None:
        startfile(str(cmd_path))
        return
    subprocess.Popen(
        ["cmd.exe", "/c", "start", "", "/min", str(cmd_path)],
        creationflags=_launcher_flags(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        cwd=tempfile.gettempdir(),
    )


def _windows_ps1(
    extract_dir: Path, install_dir: Path, work_dir: Path, pid: int
) -> str:
    """Ayudante de actualización para Windows (PowerShell).

    Lecciones de la actualización v2.0.3 → v3.0.0 (el .exe no se
    sobrescribía y la app vieja se relanzaba en silencio):

    - El PID que se espera es el del proceso Python, pero el
      TubeAudio.exe que hay que sustituir lo tiene bloqueado el
      proceso anfitrión (Flutter) y cualquier hijo que corra
      desde la carpeta de instalación (ERROR 32). Por eso, tras
      la espera, se cierra TODO proceso cuya ruta viva en la
      carpeta destino antes de copiar.
    - La copia ya no se silencia: su salida entera y su código
      de salida van a %TEMP%\\tubeaudio_update.log (en robocopy,
      < 8 es éxito y >= 8 es error).
    - La raíz de la copia se localiza dentro de la propia
      carpeta extraída buscando TubeAudio.exe, sin asumir el
      primer nivel.
    - Si la copia falla (>= 8), no se borra nada ni se relanza
      la versión vieja en silencio: MessageBox claro con la ruta
      del registro y salida sin tocar la instalación.
    - El relanzado usa la carpeta de trabajo explícita y, si
      falla, recurre a explorer.exe; hora y resultado quedan en
      el registro. La limpieza (carpeta temporal y este script)
      solo ocurre cuando la copia terminó bien.
    """
    exe = install_dir / "TubeAudio.exe"
    return "\r\n".join([
        "$ErrorActionPreference = 'SilentlyContinue'",
        "$LogPath = Join-Path $env:TEMP 'tubeaudio_update.log'",
        "function Write-UpdateLog($Msg) { Add-Content -Path "
        "$LogPath -Value ((Get-Date -Format "
        "'yyyy-MM-dd HH:mm:ss') + ' ' + $Msg) }",
        f"Write-UpdateLog '=== Inicio: PID esperado {pid}, "
        f"origen {extract_dir}, destino {install_dir} ==='",
        f"while (Get-Process -Id {pid} -ErrorAction "
        "SilentlyContinue) { Start-Sleep -Milliseconds 500 }",
        "Write-UpdateLog 'El proceso principal ya se cerró.'",
        "Get-CimInstance Win32_Process | Where-Object { "
        "$_.ExecutablePath -and $_.ExecutablePath.StartsWith("
        f'"{install_dir}", [System.StringComparison]::'
        "OrdinalIgnoreCase) } | ForEach-Object { "
        "Write-UpdateLog ('Cerrando el proceso ' + "
        "$_.ProcessId + ' (' + $_.Name + '), que corría desde "
        "la carpeta de instalación.'); Stop-Process -Id "
        "$_.ProcessId -Force -ErrorAction SilentlyContinue }",
        "Start-Sleep -Milliseconds 800",
        # Aunque los procesos mueran, el ejecutable puede seguir
        # bloqueado unos instantes (antivirus, handles): se
        # espera a poder abrirlo en exclusiva antes de copiar.
        f"$DestExe = \"{install_dir}\\TubeAudio.exe\"",
        "if (Test-Path $DestExe) {",
        "    $Unlocked = $false",
        "    for ($i = 0; $i -lt 30 -and -not $Unlocked; $i++) {",
        "        try {",
        "            $Probe = [System.IO.File]::Open($DestExe, "
        "'Open', 'ReadWrite', 'None')",
        "            $Probe.Close()",
        "            $Unlocked = $true",
        "        } catch {",
        "            Start-Sleep -Milliseconds 500",
        "        }",
        "    }",
        "    if ($Unlocked) {",
        "        Write-UpdateLog 'El ejecutable de destino ya "
        "está libre.'",
        "    } else {",
        "        Write-UpdateLog 'AVISO: el ejecutable siguió "
        "bloqueado 15 s; se intenta la copia igualmente.'",
        "    }",
        "}",
        "$ExeItem = Get-ChildItem -Path "
        f'"{extract_dir}" -Filter \'TubeAudio.exe\' -Recurse '
        "-File -ErrorAction SilentlyContinue | "
        "Select-Object -First 1",
        "if (-not $ExeItem) {",
        "    Write-UpdateLog 'ERROR: no se encontró "
        "TubeAudio.exe dentro de la carpeta extraída.'",
        "    Add-Type -AssemblyName System.Windows.Forms",
        "    [System.Windows.Forms.MessageBox]::Show("
        "'La actualización de TubeAudio falló: no se encontró "
        "el ejecutable nuevo en la descarga. Se mantiene la "
        "versión anterior. Registro: ' + $LogPath, "
        "'TubeAudio - Actualización fallida', 'OK', 'Error') "
        "| Out-Null",
        "    exit 1",
        "}",
        "$SourceRoot = $ExeItem.Directory.FullName",
        "Write-UpdateLog ('Carpeta origen de la copia: ' + "
        "$SourceRoot)",
        f'$RcOutput = robocopy "$SourceRoot" "{install_dir}" '
        "/E /IS /IT /R:3 /W:2 /NP",
        "$RcCode = $LASTEXITCODE",
        "$RcOutput | ForEach-Object { Write-UpdateLog $_ }",
        "Write-UpdateLog ('La copia terminó con código ' + "
        "$RcCode)",
        "if ($RcCode -ge 8) {",
        "    Write-UpdateLog 'ERROR: la copia falló; no se "
        "relanza la versión vieja ni se limpia nada.'",
        "    Add-Type -AssemblyName System.Windows.Forms",
        "    [System.Windows.Forms.MessageBox]::Show("
        "'La actualización de TubeAudio falló al copiar los "
        "archivos (código ' + $RcCode + '). Se mantiene la "
        "versión anterior. Registro: ' + $LogPath, "
        "'TubeAudio - Actualización fallida', 'OK', 'Error') "
        "| Out-Null",
        "    exit 1",
        "}",
        # Reinicio garantizado (v3.0.2): 5 s de margen para
        # que Windows suelte todos los manejadores, arranque
        # con la carpeta de trabajo y comprobación a los 2 s
        # con respaldo de explorer.exe si no arrancó.
        "Start-Sleep -Seconds 5",
        "try {",
        f'    $NewProc = Start-Process -FilePath "{exe}" '
        f'-WorkingDirectory "{install_dir}" -PassThru '
        "-ErrorAction Stop",
        "    Write-UpdateLog ('App relanzada a las ' + "
        "(Get-Date -Format 'HH:mm:ss') + ' con PID ' + "
        "$NewProc.Id + '.')",
        "} catch {",
        "    Write-UpdateLog ('El relanzado directo falló: ' "
        "+ $_.Exception.Message)",
        "}",
        "Start-Sleep -Seconds 2",
        "$Running = Get-CimInstance Win32_Process | "
        "Where-Object { $_.ExecutablePath -eq "
        f'"{exe}" }}',
        "if ($Running) {",
        "    Write-UpdateLog 'Comprobado: la app está en "
        "marcha de nuevo.'",
        "} else {",
        "    Write-UpdateLog 'La app no arrancó sola; se "
        "relanza con explorer.exe.'",
        f'    & explorer.exe "{exe}"',
        "    Write-UpdateLog ('Relanzada con explorer.exe a "
        "las ' + (Get-Date -Format 'HH:mm:ss') + '.')",
        "}",
        "Remove-Item -Force (Join-Path $env:TEMP "
        "'launch_tubeaudio_update.cmd')",
        f'Remove-Item -Recurse -Force "{work_dir}"',
        "Remove-Item -Force $MyInvocation.MyCommand.Path",
        "Write-UpdateLog '=== Actualización aplicada y "
        "limpieza hecha ==='",
        "",
    ])


def _mac_sh(
    new_app: Path, current_app: Path, work_dir: Path, pid: int
) -> str:
    return "\n".join([
        "#!/bin/sh",
        # Esperar a que el proceso actual muera del todo antes
        # de sustituir el .app y relanzarlo (misma lección que
        # en Windows: nunca dos instancias a la vez).
        f"while kill -0 {pid} 2>/dev/null; do sleep 1; done",
        f'rm -rf "{current_app}"',
        f'ditto "{new_app}" "{current_app}"',
        f'open "{current_app}"',
        f'rm -rf "{work_dir}"',
        'rm -f "$0"',
        "",
    ])


def download_and_apply_update(asset_info: dict, progress_cb=None):
    """
    Descarga la actualización y deja lanzado el script que la aplica.

    - Windows/macOS: al volver, el script ya está en marcha y esta
      función cierra la app con os._exit(0) para que el script pueda
      sustituir los archivos.
    - En modo desarrollo (ejecutable python, sin build empaquetada) no
      se toca nada: devuelve la html_url de la Release para que la UI
      la abra en el navegador.
    - En Android no hace nada: la UI abre download_url directamente.

    Lanza UpdateError con un mensaje comprensible si algo falla.
    """
    key = platform_key()
    if key == "android":
        return None
    if key not in ("windows", "macos"):
        raise UpdateError("Las actualizaciones automáticas no están "
                          "disponibles en este sistema.")

    url = str(asset_info.get("download_url") or "")
    if not url:
        raise UpdateError("La actualización no trae enlace de descarga.")

    if not can_self_update():
        return str(asset_info.get("html_url") or "") or None
    if key == "windows":
        install_dir = Path(os.path.dirname(os.path.abspath(sys.executable)))
    else:
        current_app = _current_app_bundle()

    work_dir = Path(tempfile.mkdtemp(prefix="tubeaudio-update-"))
    try:
        zip_path = work_dir / str(asset_info.get("asset_name") or "update.zip")
        _download(url, zip_path, int(asset_info.get("size") or 0), progress_cb)

        if key == "windows":
            extract_dir = work_dir / "extract"
            extract_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(zip_path) as archive:
                archive.extractall(extract_dir)
            staging_root = _find_root_with_file(extract_dir, "TubeAudio.exe")
            if staging_root is None:
                raise UpdateError("El archivo descargado no contiene "
                                  "TubeAudio.exe; no se ha tocado nada.")
            ps1_path = (
                Path(tempfile.gettempdir()) / "update_tubeaudio.ps1"
            )
            ps1_path.write_text(
                _windows_ps1(
                    extract_dir, install_dir, work_dir, os.getpid()
                ),
                encoding="utf-8",
            )
            # Lanzador intermedio (v3.0.2): el .ps1 ya no se
            # abre desacoplado desde aquí (moría con la app al
            # salir); lo abre un .cmd independiente que llama a
            # PowerShell por su ruta completa.
            cmd_path = (
                Path(tempfile.gettempdir())
                / "launch_tubeaudio_update.cmd"
            )
            cmd_path.write_text(
                "@echo off\r\n"
                f'"{POWERSHELL_FULL_PATH}" -NoProfile '
                "-ExecutionPolicy Bypass -WindowStyle Hidden "
                f'-File "{ps1_path}"\r\n',
                encoding="utf-8",
            )
            # Constancia del lanzamiento, escrita por Python
            # antes de cerrar (si este registro existe y el de
            # la actualización no, el problema está en el .cmd).
            try:
                launcher_log = (
                    Path(tempfile.gettempdir())
                    / "tubeaudio_launcher.log"
                )
                with launcher_log.open(
                    "a", encoding="utf-8"
                ) as handle:
                    handle.write(
                        f"{time.strftime('%Y-%m-%d %H:%M:%S')} "
                        f"Lanzador abierto: {cmd_path} "
                        f"(ayudante: {ps1_path})\n"
                    )
            except OSError:
                pass
            _launch_update_launcher(cmd_path)
        else:
            extract_dir = work_dir / "extract"
            extract_dir.mkdir(parents=True, exist_ok=True)
            result = subprocess.run(
                ["ditto", "-x", "-k", str(zip_path), str(extract_dir)],
                capture_output=True, text=True,
            )
            if result.returncode != 0:
                raise UpdateError("No se pudo descomprimir la "
                                  "actualización descargada.")
            new_app = _find_app_bundle(extract_dir)
            if new_app is None:
                raise UpdateError("El archivo descargado no contiene la "
                                  "app; no se ha tocado nada.")
            sh_path = Path(tempfile.gettempdir()) / "update_tubeaudio.sh"
            sh_path.write_text(
                _mac_sh(new_app, current_app, work_dir, os.getpid()),
                encoding="utf-8",
            )
            sh_path.chmod(0o755)
            subprocess.Popen(["/bin/sh", str(sh_path)], start_new_session=True)
    except UpdateError:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise UpdateError(f"No se pudo preparar la actualización: {exc}") from exc

    # El lanzador ya está abierto y el ayudante espera a que
    # este proceso desaparezca: 1,5 s de margen real para que
    # Windows arranque el .cmd/PowerShell (v3.0.2; con 0,5 s y
    # el lanzamiento desacoplado el ayudante ni nacía) y
    # salimos del todo (cerrando la ventana, los puertos y los
    # bloqueos de archivos) para que pueda sustituir la
    # instalación y relanzar la app nueva.
    time.sleep(1.5)
    os._exit(0)
