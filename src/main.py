"""
main.py — Interfaz gráfica Flet de SegoviaTubeMP3.

La MISMA interfaz sirve para Windows, macOS y móvil (Android):
Flet renderiza la misma app en las tres plataformas.

Toda la lógica de descarga vive en downloader.py; aquí solo hay UI.

Diseño defensivo (v1.2.0): la UI se construye dentro de main() con las
importaciones pesadas hechas DESPUÉS de pintar un primer texto, y todo
el arranque va envuelto en try/except: si algo falla al inicio, el error
se muestra COMO TEXTO en la pantalla en vez de dejar la app en negro o
sin ventana (que es lo que pasaba en Android y en el .exe de Windows).
"""

from __future__ import annotations

import threading
import traceback
from pathlib import Path

import flet as ft

APP_NAME = "SegoviaTubeMP3"
LEGAL_FOOTER = (
    "Usa esta app solo con contenido sobre el que tengas derechos: "
    "tus propios vídeos, Creative Commons o dominio público. "
    "Segovia Softworks."
)


def _show_startup_error(page: ft.Page, exc: BaseException) -> None:
    """Muestra el error de arranque como texto visible (nunca pantalla negra)."""
    detail = "".join(
        traceback.format_exception(type(exc), exc, exc.__traceback__)
    )
    try:
        page.clean()
        page.add(
            ft.Text("SegoviaTubeMP3 no pudo arrancar.", size=18,
                    weight=ft.FontWeight.BOLD),
            ft.Text("Este es el error exacto (hazle una foto y mándasela "
                    "a Segovia Softworks):", size=13),
            ft.Text(detail, size=11, selectable=True),
        )
        page.update()
    except Exception:
        # Ni siquiera se pudo pintar el error: no hay nada más que hacer.
        pass


def _build_ui(page: ft.Page) -> None:
    # Importación diferida a propósito: si downloader (o algo suyo) falla
    # al importar, el error se captura y se muestra en pantalla.
    from downloader import (
        QUALITIES,
        DEFAULT_QUALITY,
        DownloadError,
        default_output_dir,
        download,
    )

    page.title = APP_NAME
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 20
    page.scroll = ft.ScrollMode.AUTO

    url_field = ft.TextField(
        label="URL de YouTube",
        hint_text="Pega aquí el enlace del vídeo o de la playlist…",
        expand=True,
    )

    quality_dropdown = ft.Dropdown(
        label="Calidad MP3",
        value=DEFAULT_QUALITY,
        options=[ft.dropdown.Option(q, f"{q} kbps") for q in QUALITIES],
        width=160,
    )

    playlist_switch = ft.Switch(label="Descargar playlist completa", value=False)

    folder_field = ft.TextField(
        label="Carpeta de salida",
        value=str(default_output_dir()),
        expand=True,
    )

    progress_bar = ft.ProgressBar(value=0, visible=False)
    status_text = ft.Text("Listo.")
    log_list = ft.ListView(expand=True, spacing=4, auto_scroll=True, height=220)

    def log(message: str) -> None:
        log_list.controls.append(ft.Text(message, size=12))
        page.update()

    def on_progress(state: str, percent, text: str) -> None:
        # Este callback llega desde el hilo de descarga: solo actualiza la UI.
        if percent is not None:
            progress_bar.value = percent / 100.0
        else:
            progress_bar.value = None  # modo indeterminado (convirtiendo…)
        status_text.value = text
        log(text)
        page.update()

    download_button = ft.ElevatedButton("Descargar MP3")

    def run_download(_event) -> None:
        url = (url_field.value or "").strip()
        folder_text = (folder_field.value or "").strip()
        output_dir = Path(folder_text) if folder_text else default_output_dir()

        download_button.disabled = True
        progress_bar.visible = True
        progress_bar.value = 0
        status_text.value = "Empezando…"
        page.update()

        def worker() -> None:
            try:
                result = download(
                    url=url,
                    output_dir=output_dir,
                    quality=quality_dropdown.value or DEFAULT_QUALITY,
                    download_playlist=bool(playlist_switch.value),
                    on_progress=on_progress,
                )
                if getattr(result, "converted_to_mp3", True):
                    status_text.value = "✅ Descarga completada."
                else:
                    # Android sin ffmpeg: se guardó el audio tal cual
                    # (m4a/webm), NO un MP3. Hay que decirlo claramente.
                    note = (
                        getattr(result, "format_note", "")
                        or "Sin ffmpeg en el móvil: guardado en formato original."
                    )
                    status_text.value = f"✅ {note}"
                    log(note)
                log(f"Guardado en: {result.output_dir}")
                for file_path in result.files:
                    log(f"• {Path(file_path).name}")
                if not result.files:
                    log("No se anotó ningún archivo; revisa la carpeta de salida.")
            except DownloadError as exc:
                status_text.value = "⚠️ No se pudo descargar."
                log(f"Error: {exc}")
            except Exception as exc:  # red de seguridad de la UI
                status_text.value = "⚠️ Error inesperado."
                log(f"Error inesperado: {exc}")
            finally:
                progress_bar.visible = False
                download_button.disabled = False
                page.update()

        # La descarga va en otro hilo para no congelar la interfaz.
        threading.Thread(target=worker, daemon=True).start()

    download_button.on_click = run_download

    page.clean()
    page.add(
        ft.Text(APP_NAME, size=26, weight=ft.FontWeight.BOLD),
        ft.Text("Descarga audio de YouTube en MP3", size=14),
        ft.Row([url_field]),
        ft.Row([quality_dropdown, playlist_switch]),
        ft.Row([folder_field]),
        download_button,
        progress_bar,
        status_text,
        ft.Divider(),
        ft.Text("Registro", size=16, weight=ft.FontWeight.BOLD),
        log_list,
        ft.Divider(),
        ft.Text(LEGAL_FOOTER, size=11, italic=True),
    )


def main(page: ft.Page) -> None:
    # Primer pintado inmediato: pase lo que pase después, la pantalla
    # nunca se queda en negro sin explicación.
    try:
        page.title = APP_NAME
        page.theme_mode = ft.ThemeMode.DARK
        page.add(ft.Text("Cargando SegoviaTubeMP3…", size=16))
        page.update()
    except Exception:
        pass
    try:
        _build_ui(page)
    except Exception as exc:
        _show_startup_error(page, exc)


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    _app_fn = getattr(ft, "app", None)
    if _app_fn is not None:
        _app_fn(target=main)
    else:
        ft.run(main)
