"""Descarga el llama-server OFICIAL de llama.cpp para Windows en motor_llm/.

  python descargar_motor.py          versión CPU (funciona en cualquier procesador x64)
  python descargar_motor.py --cuda   versión para GPU NVIDIA (CUDA 12), con su runtime

Por qué no llama-cpp-python en Windows: su paquete precompilado usa AVX-512 y en procesadores sin
esa extensión (i5/i7 de 10.ª gen y muchos Ryzen) falla con "0xc000001d instrucción ilegal".
La versión oficial trae una librería por familia de procesador y elige sola al arrancar.
En la Jetson no se usa: allá el instalador compila llama.cpp para ese equipo.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
DESTINO = BASE / 'motor_llm'
API = 'https://api.github.com/repos/ggml-org/llama.cpp/releases/latest'
PAGINA = 'https://github.com/ggml-org/llama.cpp/releases/latest'
UA = {'User-Agent': 'ObreVision-Voice/1.0'}


def _texto(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read().decode('utf-8', 'replace')


def _archivos_de(etiqueta: str) -> dict[str, str]:
    """Archivos de una entrega concreta (API); si la API está limitada, los nombres conocidos."""
    try:
        d = json.loads(_texto(f'https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{etiqueta}'))
        archivos = {a['name']: a['browser_download_url'] for a in d.get('assets', [])}
        if archivos:
            return archivos
    except Exception:  # noqa: BLE001
        pass
    base = f'https://github.com/ggml-org/llama.cpp/releases/download/{etiqueta}/'
    nombres = [f'llama-{etiqueta}-bin-win-cpu-x64.zip', f'llama-{etiqueta}-bin-win-cuda-12.4-x64.zip',
               'cudart-llama-bin-win-cuda-12.4-x64.zip']
    return {n: base + n for n in nombres}


def ultima_version() -> tuple[str, dict[str, str]]:
    """(etiqueta, {nombre_archivo: url}) de la última versión estable con binarios para Windows.

    llama.cpp publica en dos canales: versiones numeradas (v0.7.0...) y compilaciones nocturnas
    (b10566...). La versión numerada que GitHub marca como "última" solo trae nightly-tag.txt, que
    indica qué compilación nocturna le corresponde: los zips de Windows están en esa."""
    try:
        d = json.loads(_texto(API))
        etiqueta, archivos = d['tag_name'], {a['name']: a['browser_download_url'] for a in d.get('assets', [])}
    except Exception as exc:  # noqa: BLE001
        print(f'  (API de GitHub no disponible: {exc}; se usa la página de versiones)')
        with urllib.request.urlopen(urllib.request.Request(PAGINA, headers=UA), timeout=30) as r:
            etiqueta = r.geturl().rstrip('/').rsplit('/', 1)[-1]          # .../releases/tag/v0.7.0
        archivos = {'nightly-tag.txt': f'https://github.com/ggml-org/llama.cpp/releases/download/{etiqueta}/nightly-tag.txt'}
    if not any(re.search(r'-bin-win-', n) for n in archivos):
        if 'nightly-tag.txt' in archivos:
            nocturna = _texto(archivos['nightly-tag.txt']).strip().split()[0]
            if not re.fullmatch(r'b\d+', nocturna):
                raise SystemExit(f'nightly-tag.txt trae algo inesperado: {nocturna[:40]!r}')
            print(f'  Versión {etiqueta} -> compilación {nocturna}')
            return nocturna, _archivos_de(nocturna)
        if re.fullmatch(r'b\d+', etiqueta):
            return etiqueta, _archivos_de(etiqueta)
    return etiqueta, archivos


def elegir(archivos: dict[str, str], cuda: bool) -> list[tuple[str, str]]:
    if cuda:
        motor = sorted(n for n in archivos if re.fullmatch(r'llama-b\d+-bin-win-cuda-12\.\d+-x64\.zip', n))
        if motor:
            version = re.search(r'cuda-(12\.\d+)', motor[-1]).group(1)
            runtime = [n for n in archivos if n == f'cudart-llama-bin-win-cuda-{version}-x64.zip']
            return [(n, archivos[n]) for n in [motor[-1]] + runtime]
        print('  No encontré la versión CUDA 12 en esta entrega; se usa la de CPU.')
    cpu = [n for n in archivos if re.fullmatch(r'llama-b\d+-bin-win-cpu-x64\.zip', n)]
    if not cpu:
        raise SystemExit('No encontré la versión de CPU para Windows x64 en la última entrega de llama.cpp.')
    return [(cpu[0], archivos[cpu[0]])]


def bajar(url: str, destino: Path):
    for intento in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r, open(destino, 'wb') as f:
                total, hecho, ultimo = int(r.headers.get('Content-Length') or 0), 0, 0.0
                while bloque := r.read(1 << 20):
                    f.write(bloque); hecho += len(bloque)
                    if time.monotonic() - ultimo > 0.5:
                        pct = f'{hecho * 100 // total:3d} %' if total else ''
                        print(f'\r  {destino.name[:46]:46s} {pct} {hecho / 1e6:7.1f} MB', end='', flush=True)
                        ultimo = time.monotonic()
            print()
            return
        except Exception as exc:  # noqa: BLE001
            print(f'\n  Error descargando ({exc}), intento {intento + 1}/3')
            time.sleep(3)
    raise SystemExit(f'No se pudo descargar {url}')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--cuda', action='store_true')
    a = ap.parse_args()
    if os.name != 'nt':
        print('descargar_motor.py es solo para Windows (en la Jetson el instalador compila llama.cpp).')
        return 0
    print('Buscando la última versión oficial de llama.cpp...')
    etiqueta, archivos = ultima_version()
    elegidos = elegir(archivos, a.cuda)
    print(f'  Versión {etiqueta}: ' + ', '.join(n for n, _ in elegidos))
    temporal = BASE / 'motor_llm.nuevo'
    shutil.rmtree(temporal, ignore_errors=True); temporal.mkdir()
    for nombre, url in elegidos:
        zip_local = temporal / nombre
        bajar(url, zip_local)
        with zipfile.ZipFile(zip_local) as z:
            z.extractall(temporal)
        zip_local.unlink()
    exe = next(temporal.rglob('llama-server.exe'), None)
    if not exe:
        raise SystemExit('El paquete descargado no trae llama-server.exe.')
    if exe.parent != temporal:                     # aplanar si venía dentro de una carpeta
        for x in exe.parent.iterdir():
            shutil.move(str(x), temporal / x.name)
        exe = temporal / 'llama-server.exe'
    prueba = subprocess.run([str(exe), '--version'], capture_output=True, text=True, timeout=60,
                            cwd=str(temporal), creationflags=0x08000000)
    salida = (prueba.stdout + prueba.stderr).strip().splitlines()
    if prueba.returncode != 0:
        raise SystemExit(f'llama-server no arranca en este equipo (código {prueba.returncode}): {" ".join(salida[-2:])}')
    shutil.rmtree(DESTINO, ignore_errors=True)
    temporal.rename(DESTINO)
    print(f'  [OK] llama-server listo en motor_llm\\  ({salida[0] if salida else etiqueta})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
