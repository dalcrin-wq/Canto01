#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
preparar_cancion.py — convierte un mp3 en un "paquete de canción" (.voz) para
el Karaoke de Voz Furiosa.

Qué hace, en este orden:
  1. Separa la voz del resto con Demucs  -> base sin voz + voz original (guía)
  2. Extrae la melodía de la voz original  -> notas con su altura (para puntuar)
  3. Detecta acordes, tempo y tonalidad de la base
  4. Transcribe la letra con tiempos (Whisper), sobre la voz ya aislada
  5. Lo empaqueta todo en un único archivo  cancion.voz  que cargas en la app

Uso:
    python preparar_cancion.py mi_cancion.mp3 --idioma es
    python preparar_cancion.py --comprobar        (mira qué falta por instalar)

Uso personal: no compartas los .voz de canciones con copyright.
"""
import argparse, base64, json, math, os, shutil, subprocess, sys, tempfile, time

VERSION = 1


# ----------------------------------------------------------------- utilidades
def di(msg):
    print(msg, flush=True)


def ffmpeg_ok():
    return shutil.which("ffmpeg") is not None


def comprobar():
    """Diagnóstico para quien no es del oficio: qué está y qué falta."""
    di("Comprobando la instalación...\n")
    di(f"  Python {sys.version.split()[0]}  ({'bien' if (3, 10) <= sys.version_info[:2] <= (3, 13) else 'ojo: mejor 3.11 o 3.12'})")
    faltan = []
    for mod, pip_name in [("numpy", "numpy"), ("soundfile", "soundfile"), ("librosa", "librosa"),
                          ("torch", 'torch==2.8.*'), ("demucs", "demucs"),
                          ("faster_whisper", "faster-whisper")]:
        try:
            m = __import__(mod)
            v = getattr(m, "__version__", "")
            di(f"  [OK]    {mod} {v}")
        except Exception as e:
            kind = "FALTA " if isinstance(e, ImportError) else "ERROR "
            di(f"  [{kind}] {mod}  ->  pip install {pip_name}   ({type(e).__name__})")
            if mod != "faster_whisper":
                faltan.append(mod)
    if ffmpeg_ok():
        di("  [OK]    ffmpeg")
    else:
        di("  [FALTA] ffmpeg  ->  Windows: winget install ffmpeg   |   Mac: brew install ffmpeg")
        faltan.append("ffmpeg")
    try:
        import torch
        di(f"  Tarjeta gráfica (CUDA): {'sí, irá rápido' if torch.cuda.is_available() else 'no, irá con el procesador (más lento, pero funciona)'}")
    except Exception:
        pass
    di("\n" + ("Todo lo imprescindible está. Puedes ejecutar el script con tu mp3." if not faltan
               else "Faltan cosas imprescindibles: " + ", ".join(faltan)))
    di("(La letra con Whisper es opcional: sin faster-whisper se crea la canción sin letra.)")
    return 0 if not faltan else 1


def leer_audio(ruta, sr=44100):
    """mp3 (o lo que sea) -> array float32 (n, 2) a sr Hz, vía ffmpeg. Sin torchaudio."""
    import numpy as np, soundfile as sf
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "in.wav")
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", ruta, "-ac", "2", "-ar", str(sr),
                            "-c:a", "pcm_f32le", wav], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg no pudo leer el archivo: " + r.stderr.strip()[:300])
        y, _ = sf.read(wav, dtype="float32", always_2d=True)
    return y


def codificar_mp3(y, sr, kbps, mono=False):
    """array float32 (n, canales) -> bytes mp3, vía ffmpeg."""
    import numpy as np, soundfile as sf
    if mono and y.ndim == 2 and y.shape[1] > 1:
        y = y.mean(axis=1, keepdims=True)
    pico = float(np.max(np.abs(y))) or 1.0
    if pico > 0.98:
        y = y * (0.98 / pico)
    with tempfile.TemporaryDirectory() as td:
        wav, mp3 = os.path.join(td, "a.wav"), os.path.join(td, "a.mp3")
        sf.write(wav, y, sr, subtype="FLOAT")
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", wav, "-codec:a", "libmp3lame",
                            "-b:a", f"{kbps}k", mp3], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg no pudo crear el mp3: " + r.stderr.strip()[:300])
        with open(mp3, "rb") as f:
            return f.read()


# ------------------------------------------------------------ 1. separación
def separar(y, sr, modelo="htdemucs"):
    """Devuelve (base_sin_voz, voz), ambos (n, 2) float32. Usa la API de Demucs
    directamente para no depender de torchaudio (que en 2.9+ pide torchcodec)."""
    import numpy as np, torch
    from demucs.pretrained import get_model
    from demucs.apply import apply_model

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    di(f"   Cargando modelo {modelo} (la primera vez se descarga, unos 80 MB)...")
    m = get_model(modelo)
    m.eval()
    if m.samplerate != sr:
        raise RuntimeError(f"El modelo espera {m.samplerate} Hz")
    wav = torch.from_numpy(y.T.copy())                      # (2, n)
    ref = wav.mean(0)
    wav_n = (wav - ref.mean()) / (ref.std() + 1e-8)
    di(f"   Separando en {'la tarjeta gráfica' if dev == 'cuda' else 'el procesador'} "
       f"(canción de {y.shape[0] / sr / 60:.1f} min)...")
    with torch.no_grad():
        out = apply_model(m, wav_n[None], device=dev, shifts=0, split=True, overlap=0.25,
                          progress=True, num_workers=0)[0]
    out = out * (ref.std() + 1e-8) + ref.mean()
    nombres = list(m.sources)
    i_voz = nombres.index("vocals")
    voz = out[i_voz]
    base = sum(out[i] for i in range(len(nombres)) if i != i_voz)
    return base.numpy().T.astype("float32"), voz.numpy().T.astype("float32")


# --------------------------------------------------------------- 2. melodía
def melodia(voz_mono, sr):
    """Voz aislada -> lista de notas [t0, t1, midi]."""
    import numpy as np, librosa
    hop = 256
    f0, flag, prob = librosa.pyin(voz_mono, fmin=65.0, fmax=1050.0, sr=sr,
                                  frame_length=2048, hop_length=hop, fill_na=np.nan)
    t = np.arange(len(f0)) * hop / sr
    m = 69.0 + 12.0 * np.log2(np.where(f0 > 0, f0, np.nan) / 440.0)
    m[~flag.astype(bool)] = np.nan
    m[prob < 0.4] = np.nan
    # mediana en tramos sonoros (quita saltos de octava sueltos y ruido)
    m2 = m.copy()
    v = ~np.isnan(m)
    idx = np.where(v)[0]
    if len(idx):
        from scipy.signal import medfilt
        cortes = np.where(np.diff(idx) > 1)[0] + 1
        for tramo in np.split(idx, cortes):
            if len(tramo) >= 5:
                m2[tramo] = medfilt(m[tramo], 5)
    return segmentar(t, m2)


def segmentar(t, m, hueco=0.10, salto=0.8, persist=3, dur_min=0.09):
    import numpy as np
    notas, cur, ct, pend = [], [], [], []
    ult = None

    def cierra():
        nonlocal cur, ct, pend
        if cur and ct[-1] - ct[0] + 0.012 >= dur_min:
            notas.append([float(ct[0]), float(ct[-1] + 0.012), float(np.median(cur))])
        cur, ct, pend = [], [], []

    for ti, mi in zip(t, m):
        if np.isnan(mi):
            if cur and ult is not None and ti - ult > hueco:
                cierra()
            continue
        if cur and ti - ult > hueco:
            cierra()
        if cur:
            ref = float(np.median(cur[-12:]))
            if abs(mi - ref) > salto:
                pend.append((ti, mi))
                if len(pend) >= persist:
                    p = pend
                    cierra()
                    cur, ct = [x[1] for x in p], [x[0] for x in p]
                    ult = ct[-1]
                    continue
                ult = ti
                continue
            cur.extend(x[1] for x in pend); ct.extend(x[0] for x in pend)
            pend = []
        cur.append(mi); ct.append(ti); ult = ti
    cierra()
    # une notas casi iguales y casi pegadas
    fus = []
    for n in notas:
        if fus and n[0] - fus[-1][1] < 0.08 and abs(n[2] - fus[-1][2]) < 0.4:
            d0, d1 = fus[-1][1] - fus[-1][0], n[1] - n[0]
            fus[-1][2] = (fus[-1][2] * d0 + n[2] * d1) / (d0 + d1)
            fus[-1][1] = n[1]
        else:
            fus.append(list(n))
    return [[round(a, 3), round(b, 3), round(c, 2)] for a, b, c in fus]


# ----------------------------------------------------------------- 3. acordes
NOTAS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
KS_MAYOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MENOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def plantillas():
    import numpy as np
    pl, nombres = [], []
    for r in range(12):
        for sufijo, tercera in (("", 4), ("m", 3)):
            v = np.zeros(12)
            v[r], v[(r + tercera) % 12], v[(r + 7) % 12] = 1.0, 0.85, 0.9
            pl.append(v / np.linalg.norm(v))
            nombres.append(NOTAS[r] + sufijo)
    return np.array(pl), nombres


def acordes(base_mono, sr):
    """Base sin voz -> (acordes [[t0,t1,'Am'],...], bpm, tonalidad)."""
    import numpy as np, librosa
    hop = 2048
    yh = librosa.effects.harmonic(base_mono, margin=3.0)
    chroma = librosa.feature.chroma_cqt(y=yh, sr=sr, hop_length=hop)
    tempo, beats = librosa.beat.beat_track(y=base_mono, sr=sr, hop_length=hop)
    bpm = float(np.atleast_1d(tempo)[0])
    n = chroma.shape[1]
    if len(beats) < 8:                                   # sin pulso claro: rejilla de 0.5 s
        paso = max(1, int(0.5 * sr / hop))
        beats = np.arange(0, n, paso)
    beats = np.unique(np.clip(beats, 0, n - 1))
    # el detector de pulso suele arrancar tarde: extiende la rejilla hacia atrás hasta el principio
    if len(beats) > 2:
        paso = float(np.median(np.diff(beats)))
        ext, b = [], beats[0] - paso
        while b > paso * 0.5:
            ext.append(int(round(b))); b -= paso
        beats = np.unique(np.concatenate([ext[::-1], beats]).astype(int)) if ext else beats
    sync = librosa.util.sync(chroma, beats, aggregate=np.median)       # (12, k)
    # tiempos de cada tramo
    lim = np.concatenate([[0], beats, [n]]) if beats[0] != 0 else np.concatenate([beats, [n]])
    lim = np.unique(lim)
    k = min(sync.shape[1], len(lim) - 1)
    sync = sync[:, :k]
    tt = librosa.frames_to_time(lim, sr=sr, hop_length=hop)
    pl, nombres = plantillas()
    x = sync / (np.linalg.norm(sync, axis=0, keepdims=True) + 1e-9)
    sim = pl @ x                                          # (24, k)
    prob = np.exp(sim * 8.0)
    prob /= prob.sum(axis=0, keepdims=True)
    trans = np.full((24, 24), (1 - 0.75) / 23)
    np.fill_diagonal(trans, 0.75)
    path = librosa.sequence.viterbi(prob, trans)
    res = []
    for i, s in enumerate(path):
        a, b = float(tt[i]), float(tt[i + 1])
        if res and res[-1][2] == nombres[s]:
            res[-1][1] = b
        else:
            res.append([a, b, nombres[s]])
    res = [[round(a, 2), round(b, 2), c] for a, b, c in res]
    # tonalidad (Krumhansl-Schmuckler)
    media = chroma.mean(axis=1)
    mejor, tono = -2, ""
    for r in range(12):
        for perfil, suf in ((KS_MAYOR, ""), (KS_MENOR, "m")):
            c = np.corrcoef(media, np.roll(perfil, r))[0, 1]
            if c > mejor:
                mejor, tono = c, NOTAS[r] + suf
    return res, round(bpm), tono


# ------------------------------------------------------------------- 4. letra
def letra(voz_mono, sr, idioma, modelo):
    """Voz aislada -> líneas [{a,b,t,w:[[a,b,palabra]]}]. Opcional."""
    import numpy as np, librosa
    from faster_whisper import WhisperModel
    y16 = librosa.resample(voz_mono, orig_sr=sr, target_sr=16000).astype("float32")
    di(f"   Cargando Whisper '{modelo}' (la primera vez se descarga)...")
    wm = WhisperModel(modelo, device="cpu", compute_type="int8")
    segs, info = wm.transcribe(y16, language=idioma, word_timestamps=True, vad_filter=True,
                               condition_on_previous_text=False, beam_size=5)
    palabras = []
    for s in segs:
        for w in (s.words or []):
            palabras.append([float(w.start), float(w.end), w.word.strip()])
    di(f"   Idioma detectado: {info.language} · {len(palabras)} palabras")
    lineas, cur = [], []

    def cierra():
        nonlocal cur
        if cur:
            lineas.append({"a": round(cur[0][0], 2), "b": round(cur[-1][1], 2),
                           "t": " ".join(w[2] for w in cur),
                           "w": [[round(a, 2), round(b, 2), p] for a, b, p in cur]})
        cur = []

    for w in palabras:
        if cur and (w[0] - cur[-1][1] > 0.7 or len(cur) >= 8 or
                    sum(len(x[2]) + 1 for x in cur) + len(w[2]) > 44):
            cierra()
        cur.append(w)
    cierra()
    return lineas


# ----------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Prepara un mp3 para el Karaoke de Voz Furiosa")
    ap.add_argument("mp3", nargs="?", help="archivo de audio (mp3, wav, m4a...)")
    ap.add_argument("--idioma", default=None, help="idioma de la letra: es, en, ca, fr... (recomendado ponerlo)")
    ap.add_argument("--modelo-letra", default="small", help="tamaño de Whisper: tiny, base, small, medium (def. small)")
    ap.add_argument("--sin-letra", action="store_true", help="no transcribir la letra")
    ap.add_argument("--titulo", default=None)
    ap.add_argument("--salida", default=None, help="ruta del .voz (por defecto junto al mp3)")
    ap.add_argument("--guardar-stems", action="store_true", help="guarda también base.mp3 y voz.mp3 sueltos")
    ap.add_argument("--comprobar", action="store_true", help="comprueba la instalación y sale")
    a = ap.parse_args()

    if a.comprobar:
        sys.exit(comprobar())
    if not a.mp3:
        ap.print_help()
        sys.exit(1)
    if not os.path.isfile(a.mp3):
        di(f"No encuentro el archivo: {a.mp3}")
        sys.exit(1)
    if not ffmpeg_ok():
        di("Falta ffmpeg. Windows: winget install ffmpeg   |   Mac: brew install ffmpeg\n"
           "Luego cierra y abre la ventana de comandos.")
        sys.exit(1)

    import numpy as np
    t0 = time.time()
    SR = 44100
    titulo = a.titulo or os.path.splitext(os.path.basename(a.mp3))[0].replace("_", " ")
    salida = a.salida or os.path.splitext(a.mp3)[0] + ".voz"

    di(f"\n[1/5] Leyendo «{titulo}»...")
    y = leer_audio(a.mp3, SR)
    dur = y.shape[0] / SR
    di(f"   {dur / 60:.1f} min")

    di("[2/5] Separando voz y música (es lo que más tarda)...")
    base, voz = separar(y, SR)

    import librosa
    voz_m = librosa.resample(voz.mean(axis=1), orig_sr=SR, target_sr=22050)
    base_m = librosa.resample(base.mean(axis=1), orig_sr=SR, target_sr=22050)

    di("[3/5] Extrayendo la melodía de la voz original...")
    notas = melodia(voz_m, 22050)
    di(f"   {len(notas)} notas")
    if len(notas) < 10:
        di("   AVISO: casi no se detectó melodía. ¿Es una canción con voz cantada?")

    di("[4/5] Detectando acordes, tempo y tonalidad...")
    try:
        ac, bpm, tono = acordes(base_m, 22050)
        di(f"   {bpm} bpm · tonalidad probable: {tono} · {len(ac)} cambios de acorde")
    except Exception as e:
        di(f"   No se pudieron calcular los acordes ({type(e).__name__}: {e}). Sigo sin ellos.")
        ac, bpm, tono = [], 0, ""

    lt = []
    if a.sin_letra:
        di("[5/5] Letra: omitida (--sin-letra)")
    else:
        di("[5/5] Transcribiendo la letra...")
        try:
            lt = letra(voz_m, 22050, a.idioma, a.modelo_letra)
        except ImportError:
            di("   faster-whisper no está instalado: la canción irá sin letra. (pip install faster-whisper)")
        except Exception as e:
            di(f"   No se pudo transcribir ({type(e).__name__}: {e}). La canción irá sin letra.")

    di("Empaquetando...")
    mp3_base = codificar_mp3(base, SR, 128)
    mp3_voz = codificar_mp3(voz, SR, 64, mono=True)
    if a.guardar_stems:
        stem = os.path.splitext(salida)[0]
        open(stem + "_base.mp3", "wb").write(mp3_base)
        open(stem + "_voz.mp3", "wb").write(mp3_voz)
    paquete = {
        "v": VERSION, "titulo": titulo, "dur": round(dur, 2), "bpm": bpm, "tono": tono,
        "notas": notas, "acordes": ac, "letra": lt,
        "base": base64.b64encode(mp3_base).decode("ascii"),
        "voz": base64.b64encode(mp3_voz).decode("ascii"),
    }
    with open(salida, "w", encoding="utf-8") as f:
        json.dump(paquete, f, ensure_ascii=False, separators=(",", ":"))
    mb = os.path.getsize(salida) / 1e6
    di(f"\nListo en {(time.time() - t0) / 60:.1f} min  ->  {salida}  ({mb:.1f} MB)")
    di("Pasa ese archivo .voz al móvil (Drive, cable, AirDrop...) y ábrelo desde Karaoke en la app.")


if __name__ == "__main__":
    main()
