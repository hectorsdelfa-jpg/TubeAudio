# Changelog

## [1.1.0] - 2026-12-25

### Added
- **ffmpeg incluido en las builds de escritorio**: el workflow descarga
  un ffmpeg estático (BtbN en Windows, evermeet.cx en macOS) y lo
  empaqueta dentro del .exe/.app con PyInstaller. Ya no hay que instalar
  ffmpeg para usar la app en Windows/macOS.
- **Descargas fáciles por GitHub Releases**: al publicar un tag, cada
  job adjunta su archivo (Windows .zip, macOS .zip, Android .apk) a la
  Release, además de los artifacts de siempre en Actions.
- Descubrimiento robusto de ffmpeg en `downloader.py`: ruta explícita,
  binario empaquetado junto a la app (`sys._MEIPASS`, carpeta del
  ejecutable, `ffmpeg/`, `assets/ffmpeg/`) y por último el PATH.

### Changed
- **Android sin ffmpeg**: en lugar de detenerse con un error, la app
  guarda el audio en su formato original (m4a/webm) y lo avisa en
  pantalla («Sin ffmpeg en el móvil: guardado en formato original…»).
  El workflow incluye un paso condicional que empaquetará un ffmpeg
  estático arm64 si algún día se añade en `assets/ffmpeg/ffmpeg`.

## [1.0.0] - 2026-12-25

### Added
- Cross-platform Flet UI (same codebase for Windows, macOS and Android).
- YouTube audio download to MP3 via yt-dlp + ffmpeg (128/192/320 kbps).
- Playlist support, progress bar, embedded thumbnail and metadata.
- GitHub Actions workflow building Windows (.exe), macOS (.app) and Android (APK) on every push to main.
