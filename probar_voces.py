"""Escucha las voces de Piper en español y elige la de Quibar.

  python probar_voces.py                       baja las voces que falten y genera una muestra de cada una
  python probar_voces.py --elegir es_AR-daniela-high --tono 1.0
                                               deja esa voz configurada (datos/config.json)

Las muestras quedan en runtime/muestras_voz/ como WAV: ábrelas con doble clic. Cada voz se graba con su tono
original (1.0) y, la actual, también con el tono subido que usa hoy Quibar. Junto a cada muestra se muestra
cuánto tardó en generarse: es parte de la latencia por voz (la primera frase de cada respuesta).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(errors='replace')   # consola de Windows sin UTF-8

import descargar_modelos as dm  # noqa: E402
from config import CFG, DATOS, MODELOS, RUNTIME  # noqa: E402

FRASE = ('¡Hola! Soy Quibar, tu guía en Angostura. La huala es un ave buceadora: caza peces pequeños y cangrejos. '
         '¿Quieres saber dónde vive?')


def bajar(nombre: str) -> bool:
    ok = True
    for archivo, url, minimo, desc in dm.archivos_voz(nombre):
        destino = MODELOS / archivo
        if dm.valido(destino, minimo):
            continue
        try:
            dm.descargar(url, destino, desc)
        except Exception as exc:  # noqa: BLE001
            print(f'  No se pudo bajar {archivo}: {exc}')
            ok = False
    return ok


def muestra(nombre: str, tono: float, frase: str, carpeta: Path) -> None:
    from tts import motor as tts
    tts._motor = None
    tts._cache.clear()
    CFG['piper_voz'], CFG['voz_tono'] = f'{nombre}.onnx', tono
    tts.cargar()
    if tts.estado().get('motor') != 'piper':
        print(f'  {nombre}: no cargó ({tts.estado().get("detalle")})')
        return
    tts.sintetizar('Hola.')                                  # la primera síntesis carga el modelo: no se mide
    t0 = time.perf_counter()
    datos = tts.sintetizar(frase)
    ms = (time.perf_counter() - t0) * 1000
    archivo = carpeta / f'{nombre}_tono{tono:.2f}.wav'
    archivo.write_bytes(datos)
    print(f'  {archivo.name:42s} generada en {ms:5.0f} ms   {dm.VOCES[nombre][1]}')


def elegir(nombre: str, tono: float) -> int:
    if nombre not in dm.VOCES:
        print('Voz desconocida. Opciones:', ', '.join(dm.VOCES)); return 1
    if not bajar(nombre):
        return 1
    archivo = DATOS / 'config.json'
    cfg = {}
    if archivo.is_file():
        try:
            cfg = json.loads(archivo.read_text(encoding='utf-8'))
        except ValueError:
            print(f'{archivo} no es JSON válido: corrígelo a mano.'); return 1
    cfg.update(piper_voz=f'{nombre}.onnx', voz_tono=tono)
    archivo.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'Listo: Quibar usará {nombre} con tono {tono} (guardado en {archivo}). Reinicia Quibar.')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--elegir', metavar='VOZ', help='deja esta voz configurada: ' + ', '.join(dm.VOCES))
    ap.add_argument('--tono', type=float, default=1.0, help='con --elegir: 1.0 = voz original (por defecto)')
    ap.add_argument('--frase', default=FRASE)
    a = ap.parse_args()
    if a.elegir:
        return elegir(a.elegir, a.tono)
    actual, tono_actual = Path(CFG['piper_voz']).name.removesuffix('.onnx'), float(CFG.get('voz_tono') or 1.0)
    carpeta = RUNTIME / 'muestras_voz'
    carpeta.mkdir(parents=True, exist_ok=True)
    print('Bajando las voces que falten (unos 60 a 110 MB cada una)...')
    disponibles = [n for n in dm.VOCES if bajar(n)]
    print(f'\nGenerando muestras en {carpeta}:')
    for nombre in disponibles:
        muestra(nombre, 1.0, a.frase, carpeta)
        if nombre == actual and abs(tono_actual - 1.0) > 0.01:
            muestra(nombre, tono_actual, a.frase, carpeta)
    print(f'\nEscúchalas (doble clic en cada WAV) y elige, por ejemplo:\n'
          f'  python probar_voces.py --elegir es_AR-daniela-high --tono 1.0\n'
          f'Tono: 1.0 = voz original; 1.05-1.10 la hace algo más juvenil; sobre 1.15 empieza a sonar artificial.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
