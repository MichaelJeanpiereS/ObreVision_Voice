"""Reconocimiento de voz (contrato §4): Whisper.cpp Base multilingüe; Vosk como respaldo.

transcribir(pcm, idioma=None, sesgo=None) -> {texto, idioma, confianza}
'sesgo' (nombres de especies) se entrega a Whisper como contexto inicial para que acierte
"huala", "huairavo" o "becacina" en vez de palabras parecidas.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

from config import CFG, MODELOS, ruta_nativa

log = logging.getLogger('obv.stt')
_lock = threading.Lock()
_motor = None            # ('whisper', Model) | ('vosk', Model)
_estado = {'estado': 'sin_cargar', 'motor': '', 'detalle': ''}


class SttNoDisponible(Exception):
    pass


def _vosk_dir():
    for base in (MODELOS, MODELOS.parent.parent / 'panel_interactivo' / 'modelos'):
        if base.is_dir():
            for p in sorted(base.glob('vosk-model*')):
                if (p / 'am').is_dir() or (p / 'conf').is_dir():
                    return p
    return None


def cargar() -> None:
    global _motor
    with _lock:
        if _motor is not None:
            return
        _estado.update(estado='cargando')
        ruta = MODELOS / CFG['whisper_modelo']
        if ruta.is_file():
            try:
                from pywhispercpp.model import Model
                hilos = max(2, min(8, (os.cpu_count() or 4) - 1))
                _motor = ('whisper', Model(ruta_nativa(ruta), n_threads=hilos, print_progress=False, print_realtime=False,
                                           redirect_whispercpp_logs_to=None))
                _estado.update(estado='listo', motor='whisper', detalle=ruta.name)
                return
            except Exception as exc:  # noqa: BLE001
                _estado['detalle'] = f'whisper: {type(exc).__name__}: {exc}'[:160]
                log.warning('Whisper no disponible: %s', exc)
        else:
            _estado['detalle'] = f'falta modelos/{ruta.name}'
        vdir = _vosk_dir()
        if vdir:
            try:
                from vosk import Model, SetLogLevel
                SetLogLevel(-1)
                _motor = ('vosk', Model(ruta_nativa(vdir)))
                _estado.update(estado='listo', motor='vosk', detalle=vdir.name + ' (respaldo)')
                return
            except Exception as exc:  # noqa: BLE001
                _estado['detalle'] += f' | vosk: {type(exc).__name__}'
        _estado.update(estado='no_disponible')


def precargar_en_fondo() -> None:
    threading.Thread(target=cargar, name='carga-stt', daemon=True).start()


def estado() -> dict:
    return dict(_estado)


def transcribir(pcm: bytes, idioma: str | None = None, sesgo: list[str] | None = None) -> dict:
    cargar()
    if _motor is None:
        raise SttNoDisponible(_estado['detalle'] or 'sin motor de reconocimiento')
    t0 = time.monotonic()
    tipo, modelo = _motor
    if tipo == 'whisper':
        import numpy as np
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        prompt = ('Preguntas sobre aves del embalse Angostura: ' + ', '.join(sesgo)) if sesgo else ''
        with _lock:
            segmentos = modelo.transcribe(audio, language=idioma or CFG['idioma'], initial_prompt=prompt,
                                          no_context=True, single_segment=True)
        texto = ' '.join(s.text for s in segmentos).strip()
        res = {'texto': texto, 'idioma': idioma or CFG['idioma'], 'confianza': None}
    else:
        from vosk import KaldiRecognizer
        rec = KaldiRecognizer(modelo, 16000)
        with _lock:
            rec.AcceptWaveform(pcm)
            texto = json.loads(rec.FinalResult()).get('text', '')
        res = {'texto': texto, 'idioma': 'es', 'confianza': None}
    res['ms'] = int((time.monotonic() - t0) * 1000)
    res['motor'] = tipo
    # Whisper a veces "alucina" frases típicas con silencio o ruido: se descartan.
    if res['texto'].lower().strip(' .!¿?') in ('gracias', 'gracias por ver el video', 'subtítulos realizados por la comunidad de amara.org',
                                               'suscríbete', 'música', '[música]', '...'):
        res['texto'] = ''
    return res
