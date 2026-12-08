# Preparar canciones para el Karaoke de Voz Furiosa

`preparar_cancion.py` convierte un mp3 en un archivo `.voz` que se abre desde
**Karaoke** en la app. Hace cinco cosas:

1. Separa la voz de la música (Demucs) → base sin voz + voz original de guía.
2. Saca la melodía de la voz original → es lo que se usa para puntuar tu afinación.
3. Estima los acordes y la tonalidad de la base (orientativo).
4. Transcribe la letra con tiempos (Whisper). Es opcional y hay que revisarla.
5. Lo empaqueta todo en un único archivo `.voz`.

Solo para uso personal. No compartas los `.voz` de canciones con copyright.

## Atajo en Windows (sin escribir comandos)

Con los tres archivos juntos en una carpeta (`preparar_cancion.py`, `1_Instalar_Karaoke.bat`
y `2_Preparar_cancion.bat`):

1. Doble clic en `1_Instalar_Karaoke.bat` (una sola vez; instala Python, ffmpeg y las librerías).
2. Para cada canción, **arrastra el mp3 encima** de `2_Preparar_cancion.bat`.

## Instalación (una sola vez)

### Windows
1. **Python 3.12**: descárgalo de https://www.python.org/downloads/ . En la primera
   pantalla del instalador, **marca «Add Python to PATH»**. Es lo que más falla.
2. **ffmpeg**: abre «Símbolo del sistema» y escribe `winget install ffmpeg`.
   Cierra la ventana y abre otra.
3. Crea una carpeta (por ejemplo `karaoke`) y mete dentro `preparar_cancion.py` y tus mp3.
4. En esa carpeta, haz clic en la barra de direcciones del Explorador, escribe `cmd` y pulsa Intro.
5. Escribe, una línea cada vez:
   ```
   python -m venv entorno
   entorno\Scripts\activate
   pip install demucs librosa soundfile faster-whisper
   ```
   Tarda un buen rato y descarga unos GB. Es normal.
6. Comprueba que todo está: `python preparar_cancion.py --comprobar`

### Mac
1. Python 3.12 desde python.org, y ffmpeg con `brew install ffmpeg` (necesita Homebrew, brew.sh).
2. En Terminal, dentro de la carpeta del script:
   ```
   python3 -m venv entorno
   source entorno/bin/activate
   pip install demucs librosa soundfile faster-whisper
   python3 preparar_cancion.py --comprobar
   ```

## Cada canción

Con el entorno activado (`entorno\Scripts\activate` en Windows, `source entorno/bin/activate` en Mac):

```
python preparar_cancion.py micancion.mp3 --idioma es
```

- `--idioma es` (o `en`, `ca`, `fr`…): ponlo siempre; Whisper lo adivina mal cantando.
- `--sin-letra`: salta la letra (más rápido).
- `--modelo-letra base`: Whisper más pequeño y rápido, con letra peor. Por defecto es `small`.
- `--guardar-stems`: guarda también la base y la voz como mp3 sueltos.

La primera vez se descargan los modelos (unos cientos de MB). Una canción de 4 minutos
tarda unos minutos con el procesador; con tarjeta gráfica NVIDIA, bastante menos.

Sale `micancion.voz` junto al mp3. Pásalo al móvil (Drive, cable, AirDrop) y en la app:
**Karaoke → Añadir canción**.

## Si algo falla

- `python` no se reconoce → reinstala Python marcando «Add Python to PATH».
- Error mencionando `torchaudio` o `torchcodec` → `pip install "torch<2.9" "torchaudio<2.9"` y repite.
- Cualquier otro: ejecuta `python preparar_cancion.py --comprobar` y copia lo que sale.

## Qué esperar

- La melodía sale bien en canciones con una voz principal clara. Con coros muy presentes
  o voces dobles puede dudar.
- Los acordes son orientativos: bien en pop sencillo, flojos con acordes raros.
- La letra cantada se transcribe peor que la hablada. En la app, ⋯ → *Editar letra*.
- Se puntúa la **altura** de cada nota, en cualquier octava. No el ritmo ni la letra.
- Usa **auriculares**: sin ellos el micro oye la base y confunde la medición.
