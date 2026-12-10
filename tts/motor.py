"""Síntesis de voz (contrato §4): Piper Medium; espeak-ng o la voz del sistema como respaldo.

La reproducción ocurre en la interfaz (WebView): hablar() sintetiza, guarda el WAV en una cola
breve y devuelve un id que la interfaz pide en /api/tts/<id>. detener() vacía la cola.
Si no hay motor local, la interfaz usa la voz del sistema (speechSynthesis).
"""
from __future__ import annotations

import io
import logging
import shutil
import subprocess
import threading
import uuid
import wave
from collections import OrderedDict

from config import CFG, MODELOS, ruta_nativa

log = logging.getLogger('obv.tts')
_lock = threading.Lock()
_motor = None          # ('piper', PiperVoice) | ('espeak', exe)
_estado = {'estado': 'sin_cargar', 'motor': '', 'detalle': ''}
_cola: 'OrderedDict[str, bytes]' = OrderedDict()
_cache: 'OrderedDict[str, bytes]' = OrderedDict()
MAX_COLA = 24
MAX_CACHE = 64

# Conversión de voz opcional después de Piper (p. ej. un futuro RVC). Hoy no hay ninguna registrada:
# registrar_conversor(fn) recibe una función WAV bytes -> WAV bytes. Si falla, se usa la voz de Piper.
_conversor = None


def registrar_conversor(fn) -> None:
    global _conversor
    _conversor = fn
    _cache.clear()


class TtsNoDisponible(Exception):
    pass


def _clase_piper(nombre):
    """piper-tts >= 1.9 se renombró a piper_tts; se prueba el nombre nuevo y luego el antiguo."""
    import importlib
    import warnings
    for mod in ('piper_tts', 'piper'):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', DeprecationWarning)
                return getattr(importlib.import_module(mod), nombre)
        except (ImportError, AttributeError):
            continue
    raise ImportError(nombre)


def _cargar_piper(PiperVoice, voz):
    """Carga la voz. Si piper trae su propio espeak-ng-data, se le pasa por una ruta sin tildes."""
    import inspect
    from pathlib import Path as _P
    kw = {}
    try:
        if 'espeak_data_dir' in inspect.signature(PiperVoice.load).parameters:
            import sys
            paquete = sys.modules[PiperVoice.__module__.split('.')[0]]
            datos = _P(paquete.__file__).parent / 'espeak-ng-data'
            if datos.is_dir():
                kw['espeak_data_dir'] = ruta_nativa(datos)
    except (TypeError, ValueError, KeyError, AttributeError):
        pass
    config = voz.parent / (voz.name + '.json')
    return PiperVoice.load(ruta_nativa(voz), config_path=ruta_nativa(config), **kw)


def cargar(idioma: str = 'es') -> None:
    global _motor
    with _lock:
        if _motor is not None:
            return
        voz = MODELOS / CFG['piper_voz']
        if voz.is_file() and (voz.parent / (voz.name + '.json')).is_file():
            try:
                PiperVoice = _clase_piper('PiperVoice')
                _motor = ('piper', _cargar_piper(PiperVoice, voz))
                _estado.update(estado='listo', motor='piper', detalle=voz.stem)
                return
            except Exception as exc:  # noqa: BLE001
                _estado['detalle'] = f'piper: {type(exc).__name__}'
        else:
            _estado['detalle'] = f'falta modelos/{voz.name}'
        exe = shutil.which('espeak-ng') or shutil.which('espeak')
        if exe:
            _motor = ('espeak', exe)
            _estado.update(estado='listo', motor='espeak', detalle='espeak-ng (respaldo)')
            return
        _estado.update(estado='no_disponible', motor='navegador')


def precargar_en_fondo() -> None:
    def calentar():
        cargar()
        if _motor:
            for frase in ('¡Bienvenido a mi refugio! Soy Quibar, tu guía en Angostura.', 'Te escucho.'):
                try:
                    sintetizar(frase)
                except Exception:  # noqa: BLE001
                    break
    threading.Thread(target=calentar, name='carga-tts', daemon=True).start()


def estado() -> dict:
    return dict(_estado)


def _piper_wav(voz, texto, velocidad, wav):
    escala = 1.0 / velocidad
    if hasattr(voz, 'synthesize_wav'):              # piper-tts >= 1.3
        try:
            SynthesisConfig = _clase_piper('SynthesisConfig')
            voz.synthesize_wav(texto, wav, syn_config=SynthesisConfig(length_scale=escala))
        except ImportError:
            voz.synthesize_wav(texto, wav)
    else:                                           # piper-tts 1.2
        voz.synthesize(texto, wav, length_scale=escala)


def subir_tono(datos: bytes, factor: float) -> bytes:
    """Sube el tono de un WAV PCM 16 bits mono en 'factor' (1.14 ≈ 2,3 semitonos).

    Remuestrea con un filtro antialias (FIR de 63 coeficientes) y numpy: no usa modelos ni GPU.
    Acorta la duración en el mismo factor, por eso Piper sintetiza antes un poco más lento."""
    if abs(factor - 1.0) < 0.01:
        return datos
    import numpy as np
    with wave.open(io.BytesIO(datos), 'rb') as w:
        canales, ancho, tasa = w.getnchannels(), w.getsampwidth(), w.getframerate()
        crudo = w.readframes(w.getnframes())
    if canales != 1 or ancho != 2 or not crudo:
        return datos
    x = np.frombuffer(crudo, dtype=np.int16).astype(np.float32)
    corte = 0.46 / factor                                   # ciclos por muestra (0,5 = Nyquist)
    n = np.arange(63) - 31
    h = 2 * corte * np.sinc(2 * corte * n) * np.hamming(63)
    x = np.convolve(x, h / h.sum(), mode='same')
    y = np.interp(np.arange(0, len(x) - 1, factor), np.arange(len(x)), x)
    salida = io.BytesIO()
    with wave.open(salida, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(tasa)
        w.writeframes(np.clip(y, -32768, 32767).astype(np.int16).tobytes())
    return salida.getvalue()


def sintetizar(texto: str, idioma: str = 'es', velocidad: float = 1.0) -> bytes:
    cargar(idioma)
    if _motor is None:
        raise TtsNoDisponible('sin motor local')
    texto = ' '.join((texto or '').split())[:600]
    tono = float(CFG.get('voz_tono') or 1.0)
    velocidad = velocidad * float(CFG.get('voz_velocidad') or 1.0)
    clave = f'{_motor[0]}|{velocidad:.2f}|{tono:.2f}|{texto}'
    with _lock:
        if clave in _cache:
            _cache.move_to_end(clave)
            return _cache[clave]
        if _motor[0] == 'piper':
            buf = io.BytesIO()
            with wave.open(buf, 'wb') as w:
                # Se sintetiza 'tono' veces más lento; al subir el tono la duración vuelve a la normal.
                _piper_wav(_motor[1], texto, velocidad / tono, w)
            datos = subir_tono(buf.getvalue(), tono)
            if _conversor is not None:
                try:
                    datos = _conversor(datos)
                except Exception:  # noqa: BLE001
                    log.exception('La conversión de voz falló; se usa la voz de Piper')
        else:
            tono_espeak = str(max(0, min(99, int(50 + (tono - 1) * 150))))
            p = subprocess.run([_motor[1], '-v', 'es-419', '-s', str(int(160 * velocidad)), '-p', tono_espeak,
                                '--stdout', texto], capture_output=True, timeout=20)
            if p.returncode != 0 or p.stdout[:4] != b'RIFF':
                raise TtsNoDisponible('espeak no generó audio')
            datos = p.stdout
        _cache[clave] = datos
        while len(_cache) > MAX_CACHE:
            _cache.popitem(last=False)
        return datos


def hablar(token: str, texto: str, idioma: str = 'es', interrumpible: bool = True) -> str | None:
    """Encola un fragmento y devuelve su id (None si no hay motor local: la interfaz usa la voz del sistema)."""
    try:
        datos = sintetizar(texto, idioma)
    except TtsNoDisponible:
        return None
    ident = uuid.uuid4().hex[:16]
    with _lock:
        _cola[ident] = datos
        while len(_cola) > MAX_COLA:
            _cola.popitem(last=False)
    return ident


def tomar_audio(ident: str) -> bytes | None:
    with _lock:
        return _cola.pop(ident, None)


def detener(token: str | None = None) -> None:
    with _lock:
        _cola.clear()
