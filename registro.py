"""Registro anónimo de turnos (persistencia y monitoreo de ObreVision Voice).

Cada respuesta de Quibar agrega UNA línea a runtime/turnos.jsonl con datos técnicos:
fecha, vía (voz/texto), tipo y ruta de la respuesta, especies, campo, latencias por etapa y la versión
de los modelos que la produjeron.

NO se guarda el texto de la pregunta, la respuesta ni el audio: la política de privacidad
del kiosco (el audio se descarta, la conversación se borra) se mantiene. Con este archivo se
calculan las métricas de monitoreo: python evaluacion/monitoreo.py

El archivo rota al pasar de MAX_BYTES (turnos.jsonl -> turnos.1.jsonl) para no llenar el disco.
Si algo falla al escribir, se ignora: el registro nunca debe interrumpir una conversación.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from config import CFG, RUNTIME, VERSION

log = logging.getLogger('obv.registro')
ARCHIVO = 'turnos.jsonl'
MAX_BYTES = 5 * 1024 * 1024
_lock = threading.Lock()


def _ruta() -> Path:
    return RUNTIME / ARCHIVO


def anotar_turno(via: str, tipo: str, ruta: str, especies: list, campo: str = '',
                 ms_total: int | None = None, ms_stt: int | None = None, motivo: str = '',
                 ms_tts: int | None = None, ms_primer_audio: int | None = None) -> dict | None:
    """ms_total = Whisper + respuesta; ms_tts = síntesis de la primera frase; ms_primer_audio (solo voz) = desde
    que el visitante dejó de hablar hasta el primer audio, silencio de cierre incluido (la meta del preinforme)."""
    if not CFG.get('registro_turnos', True):
        return None
    fila = {
        'cuando': time.strftime('%Y-%m-%d %H:%M:%S'),
        'version': VERSION,
        'via': via,
        'tipo': tipo,
        'ruta': ruta,
        'especies': list(especies or []),
        'campo': campo or '',
        'ms_total': ms_total,
        'ms_stt': ms_stt,
        'ms_tts': ms_tts,
        'ms_primer_audio': ms_primer_audio,
        'motivo': motivo or '',
        'llm': CFG.get('llm_modelo', ''),
        'stt': CFG.get('whisper_modelo', ''),
    }
    try:
        with _lock:
            archivo = _ruta()
            archivo.parent.mkdir(parents=True, exist_ok=True)
            if archivo.is_file() and archivo.stat().st_size > MAX_BYTES:
                archivo.replace(archivo.with_name('turnos.1.jsonl'))
            with open(archivo, 'a', encoding='utf-8') as f:
                f.write(json.dumps(fila, ensure_ascii=False) + '\n')
        return fila
    except OSError:
        log.exception('No se pudo escribir el registro de turnos')
        return None


def leer(desde: str = '') -> list[dict]:
    """Filas del registro (la rotada primero). 'desde' = 'AAAA-MM-DD' para filtrar por fecha."""
    filas = []
    for nombre in ('turnos.1.jsonl', ARCHIVO):
        archivo = RUNTIME / nombre
        if not archivo.is_file():
            continue
        for linea in archivo.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                fila = json.loads(linea)
            except ValueError:
                continue
            if not desde or fila.get('cuando', '') >= desde:
                filas.append(fila)
    return filas
