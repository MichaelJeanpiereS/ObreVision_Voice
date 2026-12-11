"""Modelo de lenguaje local (Qwen2.5-1.5B-Instruct Q4_K_M con llama.cpp).

Se carga en segundo plano. Si no está instalado o falla, el asistente responde por plantilla
y con extractos de las fuentes: nunca se queda sin responder por falta del modelo.
"""
from __future__ import annotations

import logging
import os
import threading
import time

from config import CFG, MODELOS, ruta_nativa

log = logging.getLogger('obv.llm')

from . import prompts as PR

# Compatibilidad: el prompt vive en generacion/prompts.py
SISTEMA = PR.sistema()
SISTEMA_GUIA = SISTEMA

_lock = threading.Lock()
_modelo = None
_estado = {'estado': 'sin_cargar', 'detalle': '', 'segundos': None}
_reinicios = 0
MAX_REINICIOS = 2            # si llama-server se cae, se levanta de nuevo como mucho dos veces por sesión
INSTRUCCION_ILEGAL = ('0xc000001d', '-1073741795', 'illegal instruction')


def tiempo_max() -> float:
    """Segundos máximos para redactar una respuesta; pasado eso se usa el respaldo de las fichas."""
    return float(CFG.get('llm_tiempo_max') or 30)


def explicar_error(exc: BaseException) -> str:
    """Detalle para el registro (runtime/voice.log), con la causa probable de los errores conocidos."""
    texto = f'{type(exc).__name__}: {exc}'
    if any(c in texto.lower() for c in INSTRUCCION_ILEGAL):
        return ('Instrucción ilegal (0xc000001d): este llama-cpp-python se compiló con instrucciones (AVX-512/AVX2) '
                'que el procesador no tiene. En Windows usa el motor oficial: python descargar_motor.py. '
                'En la Jetson, compila llama-cpp-python en el mismo equipo (instalar_jetson.sh).')
    return texto[:240]


def ruta_modelo():
    p = MODELOS / CFG['llm_modelo']
    return p if p.is_file() else None


def estado() -> dict:
    return dict(_estado, modelo=CFG['llm_modelo'])


def _cargar_servidor(exe, ruta, hilos) -> bool:
    """llama-server oficial (Windows): funciona en cualquier procesador."""
    global _modelo
    from .servidor_llama import ServidorLlama
    _estado.update(estado='cargando', detalle='', motor='llama-server')
    t0 = time.monotonic()
    servidor = ServidorLlama(exe)
    try:
        servidor.iniciar(ruta_nativa(ruta), hilos, int(CFG['llm_capas_gpu']))
        for _ in servidor.create_chat_completion([{'role': 'user', 'content': 'Hola'}], max_tokens=1):
            pass                                          # calentamiento
    except Exception as exc:  # noqa: BLE001
        servidor.detener()
        _estado.update(estado='error', detalle=f'llama-server: {explicar_error(exc)}'[:240])
        log.warning('No se pudo iniciar llama-server: %s', exc)
        return False
    _modelo = servidor
    _estado.update(estado='listo', detalle='GPU' if servidor.usa_gpu else 'CPU', segundos=round(time.monotonic() - t0, 1))
    return True


def cargar() -> bool:
    global _modelo
    with _lock:
        if _modelo is not None:
            return True
        ruta = ruta_modelo()
        if not ruta:
            _estado.update(estado='no_disponible', detalle=f'falta modelos/{CFG["llm_modelo"]}')
            return False
        hilos = int(CFG['llm_hilos']) or max(2, (os.cpu_count() or 4) - 1)
        from .servidor_llama import binario
        exe = binario()
        if exe:
            return _cargar_servidor(exe, ruta, hilos)
        try:
            from llama_cpp import Llama
        except ImportError:
            _estado.update(estado='no_disponible', detalle='falta llama-cpp-python')
            return False
        except Exception as exc:  # noqa: BLE001  OSError 0xc000001d al iniciar el backend, DLL faltante...
            _estado.update(estado='error', detalle=explicar_error(exc))
            log.warning('No se pudo importar llama-cpp-python: %s', explicar_error(exc))
            return False
        _estado.update(estado='cargando', detalle='')
        t0 = time.monotonic()
        _estado['motor'] = 'llama-cpp-python'
        try:
            # chat_format='chatml' = plantilla de chat de Qwen2.5 (explícita, no depende de los metadatos).
            _modelo = Llama(model_path=ruta_nativa(ruta), n_ctx=2048, n_threads=hilos, chat_format='chatml',
                            n_gpu_layers=int(CFG['llm_capas_gpu']), verbose=False)
            # Calentamiento corto: la primera respuesta real no paga la inicialización.
            _modelo.create_chat_completion(messages=[{'role': 'user', 'content': 'Hola'}], max_tokens=1)
        except Exception as exc:  # noqa: BLE001
            _modelo = None
            _estado.update(estado='error', detalle=explicar_error(exc))
            log.warning('No se pudo cargar el modelo: %s', explicar_error(exc))
            return False
        _estado.update(estado='listo', detalle='', segundos=round(time.monotonic() - t0, 1))
        return True


def _cargar_seguro() -> bool:
    try:
        return cargar()
    except Exception as exc:  # noqa: BLE001   el hilo de carga nunca debe morir dejando 'cargando'
        _estado.update(estado='error', detalle=explicar_error(exc))
        log.exception('Carga del modelo')
        return False


def precargar_en_fondo():
    threading.Thread(target=_cargar_seguro, name='carga-llm', daemon=True).start()


def _servidor_caido() -> None:
    """llama-server se cerró solo: se libera y se intenta levantar en segundo plano (las respuestas siguen por fichas)."""
    global _modelo, _reinicios
    caido, _modelo = _modelo, None
    if caido is not None and hasattr(caido, 'detener'):
        caido.detener()
    if _reinicios >= MAX_REINICIOS:
        _estado.update(estado='error', detalle='llama-server se cerró varias veces; se responde con las fichas')
        return
    _reinicios += 1
    log.warning('llama-server se cerró; reintento %d de %d', _reinicios, MAX_REINICIOS)
    precargar_en_fondo()


def disponible() -> bool:
    return _modelo is not None


def _hasta_ultima_oracion(texto: str, minimo: int = 40) -> str:
    """Lo redactado hasta la última oración completa ('' si no alcanza 'minimo' caracteres)."""
    corte = max(texto.rfind(c) for c in '.!?')
    texto = texto[:corte + 1].strip() if corte >= 0 else ''
    return texto if len(texto) >= minimo else ''


def chat(mensajes: list[dict], max_tokens: int = 140, temperatura: float = PR.TEMPERATURA,
         cancelado=lambda: False, limite_s: float | None = None) -> str | None:
    """Llama al modelo con mensajes ya armados (generacion/prompts.py).
    None = no hay modelo o se canceló; '' = el modelo falló (se usa el respaldo).
    limite_s = segundos para esta llamada (por defecto tiempo_max()). Si se acaba el tiempo, se devuelve lo
    redactado hasta la última oración completa: la respuesta sale a tiempo sin perder lo que ya escribió Qwen."""
    if _modelo is None:
        return None
    trozos = []
    limite = time.monotonic() + (tiempo_max() if limite_s is None else limite_s)
    if not _lock.acquire(timeout=5):                 # otro turno sigue generando: no se encola
        log.warning('El modelo está ocupado; se usa el respaldo')
        return ''
    try:
        extra = {'timeout': tiempo_max()} if hasattr(_modelo, 'vivo') else {}
        for parte in _modelo.create_chat_completion(messages=mensajes, max_tokens=max_tokens, temperature=temperatura,
                                                    top_p=PR.TOP_P, top_k=PR.TOP_K, repeat_penalty=PR.PENALIZACION_REPETICION,
                                                    stop=PR.DETENCION, stream=True, **extra):
            if cancelado():
                return None
            trozos.append(parte['choices'][0].get('delta', {}).get('content') or '')
            if time.monotonic() > limite:
                parcial = _hasta_ultima_oracion(''.join(trozos))
                log.warning('El modelo superó su tiempo; %s', 'se usa lo redactado hasta ahí' if parcial else 'se usa el respaldo')
                return parcial
    except Exception as exc:  # noqa: BLE001
        log.warning('El modelo falló al generar: %s', explicar_error(exc))
        if not getattr(_modelo, 'vivo', True):
            _servidor_caido()
        return ''
    finally:
        _lock.release()
    return ''.join(trozos).strip()


def generar(pregunta: str, fuentes: str, historial: list[tuple[str, str]] | None = None,
            max_tokens: int = 170, cancelado=lambda: False, sistema: str | None = None,
            tarea: str = 'Responde la pregunta del visitante.', contexto: str = '', largo: str = 'normal') -> str | None:
    """Compatibilidad: arma los mensajes con prompts.py y llama a chat()."""
    return chat(PR.mensajes(tarea, pregunta, fuentes, contexto, largo), max_tokens, cancelado=cancelado)


def detener():
    if _modelo is not None and hasattr(_modelo, 'detener'):
        _modelo.detener()
