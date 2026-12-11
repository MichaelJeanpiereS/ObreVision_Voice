"""Descarga los modelos de ObreVision Voice en modelos/ (se ejecuta una vez, con Internet).

  python descargar_modelos.py            descarga lo que falte
  python descargar_modelos.py --lista    muestra qué hay y qué falta
  python descargar_modelos.py --destino E:\\modelos   (p. ej. a un pendrive para la Jetson)

Reanuda descargas cortadas. Para la Jetson sin Internet: descárgalos en Windows y copia la
carpeta modelos/ completa junto a la app.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
import urllib.request
from pathlib import Path

HF = 'https://huggingface.co'
PIPER = f'{HF}/rhasspy/piper-voices/resolve/main'
# Voces de Piper en español (locales, sin internet al usarlas). La de Quibar se elige en config.py ('piper_voz')
# o en datos/config.json; probar_voces.py las descarga y genera una muestra de cada una para escucharlas.
VOCES = {
    'es_MX-ald-medium': ('es/es_MX/ald/medium', 'México · ald · calidad media (la original)'),
    'es_MX-claude-high': ('es/es_MX/claude/high', 'México · claude · calidad alta'),
    'es_AR-daniela-high': ('es/es_AR/daniela/high', 'Argentina · daniela · calidad alta'),
    'es_ES-davefx-medium': ('es/es_ES/davefx/medium', 'España · davefx · calidad media'),
}


def archivos_voz(nombre: str) -> list[tuple[str, str, float, str]]:
    """Los dos archivos de una voz (.onnx y .onnx.json) con el formato de MODELOS."""
    ruta, desc = VOCES[nombre]
    return [(f'{nombre}.onnx', f'{PIPER}/{ruta}/{nombre}.onnx', 50, f'Voz Piper {desc}'),
            (f'{nombre}.onnx.json', f'{PIPER}/{ruta}/{nombre}.onnx.json', 0.001, 'Configuración de la voz')]


def voz_elegida() -> str:
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from config import CFG
        nombre = Path(CFG.get('piper_voz') or '').name.removesuffix('.onnx')
    except Exception:  # noqa: BLE001
        nombre = ''
    return nombre if nombre in VOCES else 'es_MX-ald-medium'


MODELOS = [
    # (archivo, url, tamaño mínimo en MB, descripción)
    ('ggml-base.bin', f'{HF}/ggerganov/whisper.cpp/resolve/main/ggml-base.bin', 140, 'Whisper Base multilingüe (reconocimiento de voz)'),
    ('qwen2.5-1.5b-instruct-q4_k_m.gguf', f'{HF}/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf', 900,
     'Qwen2.5 1.5B Instruct Q4_K_M (respuestas abiertas)'),
] + archivos_voz(voz_elegida())
MAGIA = {'.gguf': b'GGUF', '.bin': b'lmgg'}


def valido(ruta: Path, minimo_mb: float) -> bool:
    if not ruta.is_file() or ruta.stat().st_size < minimo_mb * 1e6:
        return False
    magia = MAGIA.get(ruta.suffix)
    if magia:
        with open(ruta, 'rb') as f:
            return f.read(4) == magia
    return True


def descargar(url: str, destino: Path, desc: str):
    parcial = destino.with_name(destino.name + '.parcial')
    hecho = parcial.stat().st_size if parcial.exists() else 0
    req = urllib.request.Request(url, headers={'User-Agent': 'ObreVision-Voice/1.0', **({'Range': f'bytes={hecho}-'} if hecho else {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        if hecho and r.status != 206:
            hecho = 0                      # el servidor no reanuda: empezar de nuevo
        total = hecho + int(r.headers.get('Content-Length') or 0)
        t0, ultimo = time.monotonic(), 0.0
        with open(parcial, 'ab' if hecho else 'wb') as f:
            while True:
                bloque = r.read(1 << 20)
                if not bloque:
                    break
                f.write(bloque); hecho += len(bloque)
                ahora = time.monotonic()
                if ahora - ultimo > 0.5:
                    vel = hecho / max(ahora - t0, 0.1) / 1e6
                    pct = f'{hecho * 100 // total:3d} %' if total else ''
                    print(f'\r  {desc[:40]:40s} {pct} {hecho / 1e6:7.1f} MB  {vel:5.1f} MB/s', end='', flush=True)
                    ultimo = ahora
    print()
    os.replace(parcial, destino)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--destino', default=str(Path(__file__).resolve().parent / 'modelos'))
    ap.add_argument('--lista', action='store_true')
    a = ap.parse_args()
    dest = Path(a.destino); dest.mkdir(parents=True, exist_ok=True)
    libre = shutil.disk_usage(dest).free / 1e9
    faltan = [m for m in MODELOS if not valido(dest / m[0], m[2])]
    for nombre, _, minimo, desc in MODELOS:
        print(f"  {'OK   ' if (dest / nombre).is_file() and valido(dest / nombre, minimo) else 'FALTA'} {nombre:40s} {desc}")
    if a.lista or not faltan:
        print('Todo listo.' if not faltan else f'Faltan {len(faltan)} archivo(s).')
        return 0
    if libre < 2.0:
        print(f'Poco espacio libre ({libre:.1f} GB); se necesitan unos 1,4 GB.'); return 1
    errores = 0
    for nombre, url, minimo, desc in faltan:
        for intento in range(3):
            try:
                descargar(url, dest / nombre, desc)
                if valido(dest / nombre, minimo):
                    break
                print(f'  {nombre}: archivo incompleto o dañado, se reintenta.')
                (dest / nombre).unlink(missing_ok=True)
            except Exception as exc:  # noqa: BLE001
                print(f'\n  Error descargando {nombre}: {exc} (intento {intento + 1}/3)')
                time.sleep(3)
        else:
            errores += 1
    print('Modelos listos.' if not errores else f'{errores} modelo(s) no se pudieron descargar. Vuelve a ejecutar para reanudar.')
    return 1 if errores else 0


if __name__ == '__main__':
    sys.exit(main())
