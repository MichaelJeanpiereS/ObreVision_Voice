"""Servidor local de ObreVision Voice: interfaz única + API del asistente (contrato §3).

Rutas:
  GET  /                              interfaz del refugio
  GET  /api/asistente/estado          modelos, datos, audio, sesión
  POST /api/asistente/sesion          {voz, accesible}  -> {sesion, saludo, audio}
  POST /api/asistente/turno           {sesion}          -> 202; el resultado llega por eventos
  POST /api/asistente/texto           {sesion, texto}   -> respuesta completa
  POST /api/asistente/detener | repetir | fin_audio | cerrar | borrar | reporte
  GET  /api/asistente/recorrido?sesion=
  GET  /api/asistente/eventos         SSE: estado, transcrito, resolucion, fragmento, cancelado, error, latido
  GET  /api/tts/<id>                  WAV de un fragmento   ·  GET /api/tts/frase?texto=  frases de la interfaz
  GET  /media/<ruta>                  imágenes del catálogo ·  GET /api/evaluacion  resultados de la prueba
Solo escucha en 127.0.0.1.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_from_directory

from config import BASE, CFG, contenido_dir
import orquestador as orq_mod
from audio import captura, token as tok
from generacion import llm
from stt import motor as stt
from tts import motor as tts

log = logging.getLogger('obv.api')
ESTATICO = BASE / 'interfaz'
app = Flask(__name__, static_folder=None)
app.config['JSON_AS_ASCII'] = False
_subs: list[queue.Queue] = []
_subs_lock = threading.Lock()
_orq: orq_mod.Orquestador | None = None
_receptor = None


def emitir(evento: str, datos: dict) -> None:
    msg = f'event: {evento}\ndata: {json.dumps(datos, ensure_ascii=False)}\n\n'
    with _subs_lock:
        for q in list(_subs):
            try:
                q.put_nowait(msg)
            except queue.Full:
                _subs.remove(q)


def configurar(orq, receptor=None):
    global _orq, _receptor
    _orq, _receptor = orq, receptor
    orq_mod.conectar_emisor(emitir)


def _json():
    return request.get_json(silent=True) or {}


def _error(codigo, http=400, detalle=''):
    return jsonify({'ok': False, 'codigo': codigo, 'detalle': detalle}), http


@app.after_request
def cabeceras(r):
    r.headers['X-Content-Type-Options'] = 'nosniff'
    r.headers['Cache-Control'] = r.headers.get('Cache-Control', 'no-store')
    return r


# ------------------------------------------------------------------- interfaz
@app.get('/')
def inicio():
    return send_from_directory(ESTATICO, 'index.html')


@app.get('/favicon.ico')
def favicon():
    return send_from_directory(ESTATICO / 'img', 'logo_obrevision.png')


@app.get('/estatico/<path:ruta>')
def estatico(ruta):
    r = send_from_directory(ESTATICO, ruta)
    r.headers['Cache-Control'] = 'max-age=3600'
    return r


@app.get('/media/<path:ruta>')
def media(ruta):
    base = contenido_dir().resolve()
    destino = (base / ruta).resolve()
    if base not in destino.parents or destino.suffix.lower() not in ('.webp', '.png', '.jpg', '.jpeg', '.gif'):
        abort(404)
    r = send_from_directory(base, ruta)
    r.headers['Cache-Control'] = 'max-age=86400'
    return r


# ------------------------------------------------------------------- estado
@app.get('/api/asistente/estado')
def estado():
    f = _orq.cerebro.fichas
    return jsonify({
        'ok': True, **_orq.info(),
        'modelos': {'stt': stt.estado(), 'tts': tts.estado(), 'llm': llm.estado()},
        'datos': {'origen': f.origen, 'especies': len(f.especies), 'con_ficha': sum(f.tiene_ficha(i) for i in f.especies),
                  'pasajes': len(_orq.cerebro.conocimiento.pasajes),
                  'documentos': _orq.cerebro.conocimiento.documentos,
                  'receptor': _receptor.estado if _receptor else None},
        'audio': {'captura': captura.estado(), 'token': tok.estado()},
        'config': {'url_volver': CFG['url_volver'], 'inactividad_s': CFG['inactividad_s']},
        'especies': [{'id': i, 'nombre': e['nombre_comun'], 'imagen_url': f'/media/{f.imagen(i)}' if f.imagen(i) else ''}
                     for i, e in sorted(f.especies.items())],
    })


@app.get('/api/evaluacion')
def evaluacion():
    p = BASE / 'evaluacion' / 'resultados.json'
    if not p.is_file():
        return jsonify({'ok': False, 'codigo': 'sin_resultados'})
    return Response(p.read_text(encoding='utf-8'), mimetype='application/json')


# ------------------------------------------------------------------- sesión y turnos
@app.post('/api/asistente/sesion')
def sesion():
    d = _json()
    return jsonify({'ok': True, **_orq.iniciar_sesion(voz=bool(d.get('voz', True)), accesible=bool(d.get('accesible')), hablar=bool(d.get('hablar', True)))})


def _con_sesion(fn):
    sid = _json().get('sesion') or request.args.get('sesion', '')
    try:
        return fn(sid)
    except LookupError as exc:
        return _error('sesion', 404, str(exc))
    except PermissionError as exc:
        return _error('sin_permiso_voz', 403, str(exc))
    except RuntimeError as exc:
        return _error('ocupado', 409, str(exc))
    except ValueError as exc:
        return _error('entrada', 400, str(exc))


@app.post('/api/asistente/turno')
def turno():
    return _con_sesion(lambda sid: (_orq.turno_voz(sid), (jsonify({'ok': True}), 202))[1])


@app.post('/api/asistente/texto')
def texto():
    return _con_sesion(lambda sid: jsonify({'ok': True, 'respuesta': _orq.turno_texto(sid, _json().get('texto', ''), str(_json().get('cid', '')))}))


@app.post('/api/asistente/detener')
def detener():
    _orq.detener()
    return jsonify({'ok': True})


@app.post('/api/asistente/repetir')
def repetir():
    return _con_sesion(lambda sid: jsonify({'ok': True, **_orq.repetir(sid)}))


@app.post('/api/asistente/fin_audio')
def fin_audio():
    return _con_sesion(lambda sid: (_orq.fin_audio(sid), jsonify({'ok': True}))[1])


@app.post('/api/asistente/cerrar')
def cerrar():
    _orq.cerrar_sesion(motivo=_json().get('motivo', 'usuario'))
    return jsonify({'ok': True})


@app.post('/api/asistente/borrar')
def borrar():
    return _con_sesion(lambda sid: (_orq.borrar_recorrido(sid), jsonify({'ok': True}))[1])


@app.post('/api/asistente/reporte')
def reporte():
    return _con_sesion(lambda sid: (_orq.reportar(sid, int(_json().get('turno', 0))), jsonify({'ok': True}))[1])


@app.get('/api/asistente/recorrido')
def recorrido():
    return _con_sesion(lambda sid: jsonify({'ok': True, 'recorrido': _orq._sesion(sid).recorrido}))


@app.get('/api/asistente/eventos')
def eventos():
    q: queue.Queue = queue.Queue(maxsize=200)
    with _subs_lock:
        _subs.append(q)

    def flujo():
        try:
            yield f'event: estado\ndata: {json.dumps(_orq.info())}\n\n'
            while True:
                try:
                    yield q.get(timeout=15)
                except queue.Empty:
                    yield f'event: latido\ndata: {{"t": {int(time.time())}}}\n\n'
        finally:
            with _subs_lock:
                if q in _subs:
                    _subs.remove(q)
    return Response(flujo(), mimetype='text/event-stream', headers={'X-Accel-Buffering': 'no'})


# ------------------------------------------------------------------- voz de salida
@app.get('/api/tts/frase')
def tts_frase():
    texto = request.args.get('texto', '')[:300]
    try:
        datos = tts.sintetizar(texto)
    except Exception:  # noqa: BLE001
        return '', 204
    return Response(datos, mimetype='audio/wav', headers={'Cache-Control': 'max-age=3600'})


@app.get('/api/tts/<ident>')
def tts_audio(ident):
    datos = tts.tomar_audio(ident)
    if datos is None:
        abort(404)
    return Response(datos, mimetype='audio/wav')
