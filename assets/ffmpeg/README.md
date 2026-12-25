# ffmpeg para Android (opcional)

Si aquí se coloca un archivo llamado exactamente **`ffmpeg`** que sea un
binario estático de ffmpeg para **Android arm64-v8a**, el workflow de
GitHub Actions lo copiará a `src/assets/ffmpeg/ffmpeg` antes de compilar
el APK, y la app intentará usarlo para convertir a MP3 en el móvil.

Si este archivo **no** está (situación actual), el paso del workflow se
salta sin fallar y la app Android funciona con el respaldo: descarga el
audio y lo guarda en su **formato original** (m4a/webm), avisándolo en
pantalla, en lugar de convertirlo a MP3.

Nota honesta: aunque el binario viaje dentro del APK, Android puede
impedir ejecutar binarios que no estén en el directorio de librerías
nativas de la app, así que este mecanismo no está garantizado; hay que
probarlo en un móvil real.
