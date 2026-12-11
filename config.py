"""ObreVision Voice — configuración central (compartida por todos los módulos).

Cada valor se puede cambiar con una variable de entorno OBV_<NOMBRE> o en datos/config.json.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

VERSION = '1.0.0'     # versión de la aplicación (se anota en cada turno del registro)

BASE = Path(__file__).resolve().parent
DATOS = BASE / 'datos'
MODELOS = Path(os.environ.get('OBV_MODELOS', BASE / 'modelos'))
RUNTIME = Path(os.environ.get('OBV_RUNTIME', BASE / 'runtime'))

_DEFECTO = {
    # Servidor local
    'host': '127.0.0.1',
    'puerto': 8770,
    # Catálogo: carpeta con catalogo_local.json e imágenes (la del panel interactivo, si está al lado)
    'contenido': '',
    # MySQL (solo lectura). Si no conecta, se usa la copia local de las fichas.
    'mysql_host': '127.0.0.1',
    'mysql_puerto': 3306,
    'mysql_base': 'obrevision_db',
    'mysql_usuario': '',
    'mysql_clave': '',
    # Modelos
    'whisper_modelo': 'ggml-base.bin',
    'llm_modelo': 'qwen2.5-1.5b-instruct-q4_k_m.gguf',
    'llm_capas_gpu': -1,          # -1 = todas las que quepan si llama.cpp tiene CUDA; 0 = solo CPU
    'llm_hilos': 0,               # 0 = automático
    # Presupuesto de redacción por turno (incluye el reintento). Pasado ese tiempo se usa lo ya redactado hasta
    # la última oración completa o, si no alcanza, la respuesta de las fichas. Con 5 s, el p95 por voz (silencio 1,1 s +
    # Whisper ~0,6 s + respuesta + primera frase ~0,4 s) queda bajo la meta de 8 s.
    'llm_tiempo_max': 5,
    # Preguntas simples con dato exacto en la ficha (qué come, dónde vive, conservación, actividad...): plantilla, sin Qwen.
    'plantilla_preguntas_simples': True,
    'piper_voz': 'es_MX-ald-medium.onnx',
    # Voz de Quibar sobre Piper: tono > 1 la hace más aguda y juvenil (1.0 = voz original).
    # 1.10-1.18 suena a personaje sin volverse caricatura. No agrega modelos ni peso.
    'voz_tono': 1.14,
    'voz_velocidad': 1.04,
    'precargar': True,            # carga los modelos en segundo plano al abrir
    # Diálogo
    'idioma': 'es',
    'turnos_contexto': 3,
    'inactividad_s': 90,          # sin uso: se borra la sesión
    # Captura (valores del contrato; calibrados en el modo por voz actual)
    'captura_max_s': 7.0,
    'captura_silencio_s': 1.1,
    'captura_sin_habla_s': 4.5,
    # Interfaz
    'url_volver': '',             # "Volver al observatorio": URL del panel interactivo (vacío = pantalla de inicio)
    'pantalla_completa': True,
    # Evaluación: guarda el texto de las preguntas marcadas "No era lo que pregunté" (solo en pruebas)
    'registro_evaluacion': False,
    # Registro anónimo de cada turno en runtime/turnos.jsonl (sin texto ni audio): persistencia y monitoreo
    'registro_turnos': True,
}


def _cargar() -> dict:
    cfg = dict(_DEFECTO)
    archivo = DATOS / 'config.json'
    if archivo.is_file():
        try:
            cfg.update(json.loads(archivo.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            pass
    for clave, valor in list(cfg.items()):
        env = os.environ.get('OBV_' + clave.upper())
        if env is None:
            continue
        if isinstance(valor, bool):
            cfg[clave] = env.strip().lower() in ('1', 'true', 'si', 'sí', 'yes')
        elif isinstance(valor, int):
            cfg[clave] = int(env)
        elif isinstance(valor, float):
            cfg[clave] = float(env)
        else:
            cfg[clave] = env
    return cfg


CFG = _cargar()


def contenido_dir() -> Path:
    """Carpeta del catálogo: la indicada, la del panel interactivo vecino o la copia propia."""
    if CFG['contenido']:
        return Path(CFG['contenido'])
    for cand in (BASE.parent / 'panel_interactivo' / 'contenido', DATOS / 'catalogo'):
        if (cand / 'catalogo_local.json').is_file():
            return cand
    return DATOS / 'catalogo'


def ruta_nativa(p) -> str:
    """Ruta que entienden las librerías en C (whisper.cpp, Vosk, llama.cpp, espeak de Piper).

    En Windows esas librerías suelen fallar con tildes en la ruta (C:\\Users\\Sebastián\\...).
    Se usa el nombre corto 8.3 de Windows, que es solo ASCII; si no existe, el archivo se enlaza
    o copia una vez a C:\\Users\\Public\\ObreVision (ruta sin tildes). En Linux no cambia nada."""
    s = str(p)
    if os.name != 'nt' or s.isascii():
        return s
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetShortPathNameW(s, buf, len(buf)) and buf.value.isascii():
            return buf.value
    except Exception:  # noqa: BLE001
        pass
    import shutil
    origen = Path(s)
    destino = Path(os.environ.get('PUBLIC', r'C:\Users\Public')) / 'ObreVision' / origen.name
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        if origen.is_dir():
            shutil.copytree(origen, destino, dirs_exist_ok=True)
        elif not destino.is_file() or destino.stat().st_size != origen.stat().st_size:
            try:
                os.link(origen, destino)          # mismo disco: sin copiar
            except OSError:
                shutil.copy2(origen, destino)
        return str(destino)
    except OSError:
        return s
