"""Captura de un turno de voz con cierre por silencio (contrato §4).

escuchar(token, max_s=7.0, silencio_s=1.1, sin_habla_s=4.5) -> Captura
  - Cierra por silencio final (no por tope absoluto, salvo max_s como seguridad).
  - Si nadie habla en sin_habla_s, devuelve hubo_habla=False.
Motores: sounddevice (Windows y Linux) o arecord (Linux) como respaldo.
El audio queda solo en memoria y se descarta después de transcribirlo.
"""
from __future__ import annotations

import array
import math
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass

from . import token as tok

TASA = 16000
BLOQUE = 480            # 30 ms
_cancelar = threading.Event()
_ocupado = threading.Lock()
_estado = {'motor': None, 'detalle': '', 'escuchando': False}


class MicOcupado(Exception):
    pass


class MicNoDisponible(Exception):
    pass


@dataclass
class Captura:
    pcm: bytes
    hubo_habla: bool
    duracion_s: float


def _rms(bloque: bytes) -> float:
    a = array.array('h', bloque)
    if not a:
        return 0.0
    return math.sqrt(sum(x * x for x in a) / len(a))


def _fuente():
    """Generador de bloques PCM 16 bits mono 16 kHz, y una función para cerrarlo."""
    try:
        import sounddevice as sd
        stream = sd.RawInputStream(samplerate=TASA, channels=1, dtype='int16', blocksize=BLOQUE)
        stream.start()
        _estado.update(motor='sounddevice', detalle='')

        def leer():
            while True:
                datos, _ = stream.read(BLOQUE)
                yield bytes(datos)
        return leer(), lambda: (stream.stop(), stream.close())
    except Exception as exc:  # noqa: BLE001
        detalle = f'sounddevice: {type(exc).__name__}'
    exe = shutil.which('arecord')
    if exe:
        import os
        disp = os.environ.get('OBREVISION_MIC', '').strip()
        cmd = [exe, '-q', '-t', 'raw', '-f', 'S16_LE', '-r', str(TASA), '-c', '1'] + (['-D', disp] if disp else [])
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        _estado.update(motor='arecord', detalle='')

        def leer():
            while True:
                b = p.stdout.read(BLOQUE * 2)
                if not b:
                    return
                yield b
        return leer(), lambda: (p.terminate(), p.wait(2))
    _estado.update(motor=None, detalle=detalle + '; sin arecord')
    raise MicNoDisponible(_estado['detalle'])


def escuchar(token: str, max_s: float = 7.0, silencio_s: float = 1.1, sin_habla_s: float = 4.5) -> Captura:
    if not tok.valido(token):
        raise MicOcupado('token inválido o vencido')
    if not _ocupado.acquire(blocking=False):
        raise MicOcupado('ya hay una escucha en curso')
    _cancelar.clear()
    _estado['escuchando'] = True
    cerrar = None
    try:
        bloques, cerrar = _fuente()
        piso, calibrando = [], 10           # 300 ms para estimar el ruido de la sala
        voz, habla, silencio, inicio = [], False, 0.0, time.monotonic()
        previo: list[bytes] = []            # 300 ms antes de la voz, para no cortar la primera sílaba
        for b in bloques:
            if _cancelar.is_set() or not tok.valido(token, renovar=False):
                return Captura(b'', False, 0.0)
            ahora = time.monotonic() - inicio
            nivel = _rms(b)
            if calibrando:
                piso.append(nivel); calibrando -= 1
                continue
            umbral = max(350.0, 3.2 * (sorted(piso)[len(piso) // 2] if piso else 100.0))
            if nivel > umbral:
                if not habla:
                    voz.extend(previo)
                habla, silencio = True, 0.0
                voz.append(b)
            elif habla:
                voz.append(b)
                silencio += BLOQUE / TASA
                if silencio >= silencio_s:
                    break
            else:
                previo = (previo + [b])[-10:]
                if ahora >= sin_habla_s:
                    return Captura(b'', False, ahora)
            if ahora >= max_s:
                break
        pcm = b''.join(voz)
        return Captura(pcm, habla, len(pcm) / 2 / TASA)
    finally:
        _estado['escuchando'] = False
        if cerrar:
            try:
                cerrar()
            except Exception:  # noqa: BLE001
                pass
        _ocupado.release()


def cancelar(token: str | None = None) -> bool:
    """Cierra el micrófono de inmediato (lo usa 'detener')."""
    _cancelar.set()
    return True


def estado() -> dict:
    return dict(_estado)
