"""ObreVision Voice — lanzador de la interfaz única del refugio de Quibar.

  python iniciar.py                 ventana propia (pywebview: WebView2 en Windows, WebKitGTK en Jetson)
  python iniciar.py --navegador     abre el navegador del sistema (desarrollo)
  python iniciar.py --sin-ventana   solo el servidor (pruebas)
  python iniciar.py --diagnostico   muestra qué modelos y datos encontró y sale
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time

# Con pythonw.exe (acceso directo sin consola) sys.stdout/stderr son None y Whisper falla al hacer flush().
if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w', encoding='utf-8')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w', encoding='utf-8')

from config import CFG, MODELOS

from config import RUNTIME  # noqa: E402

RUNTIME.mkdir(parents=True, exist_ok=True)
_manejadores = [logging.FileHandler(RUNTIME / 'voice.log', encoding='utf-8')]
if sys.stderr is not None and getattr(sys.stderr, 'name', '') != os.devnull:   # con pythonw.exe: solo runtime/voice.log
    _manejadores.append(logging.StreamHandler())
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(name)s %(levelname)s %(message)s', datefmt='%H:%M:%S',
                    handlers=_manejadores)
log = logging.getLogger('obv')


def preparar():
    import api
    from orquestador import Orquestador
    from recuperacion.receptor import Receptor
    from generacion import llm
    from stt import motor as stt
    from tts import motor as tts

    orq = Orquestador()
    cerebro = orq.cerebro

    def refrescar_fichas():
        if cerebro.fichas.actualizar_desde_mysql():
            cerebro.recargar()
            log.info('Fichas actualizadas desde MySQL (%d especies).', len(cerebro.fichas.especies))
        else:
            log.info('Sin MySQL: fichas desde %s.', cerebro.fichas.origen)

    def ciclo_fichas():
        while True:
            refrescar_fichas()
            time.sleep(600)

    threading.Thread(target=ciclo_fichas, name='fichas', daemon=True).start()
    receptor = Receptor(al_cambiar=lambda: cerebro.conocimiento.reconstruir())
    receptor.iniciar()
    if CFG['precargar']:
        tts.precargar_en_fondo(); stt.precargar_en_fondo(); llm.precargar_en_fondo()
    api.configurar(orq, receptor)
    return api.app, orq


def servidor(app):
    try:
        from waitress import serve
        threading.Thread(target=serve, args=(app,), kwargs={'host': CFG['host'], 'port': CFG['puerto'], 'threads': 12,
                                                              'channel_timeout': 3600}, daemon=True).start()
    except ImportError:
        threading.Thread(target=lambda: app.run(CFG['host'], CFG['puerto'], threaded=True, use_reloader=False),
                         daemon=True).start()
    url = f"http://{CFG['host']}:{CFG['puerto']}/"
    import urllib.request
    for _ in range(50):
        try:
            urllib.request.urlopen(url + 'api/asistente/estado', timeout=1)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    return url


def diagnostico():
    from generacion import llm
    from recuperacion.fichas import Fichas
    print('Modelos en', MODELOS)
    for nombre in (CFG['whisper_modelo'], CFG['llm_modelo'], CFG['piper_voz']):
        p = MODELOS / nombre
        print(f"  {'OK ' if p.is_file() else 'FALTA'} {nombre} {round(p.stat().st_size / 1e6) if p.is_file() else ''} MB")
    # 'piper|piper_tts': piper-tts 1.3+ se llama piper_tts; el nombre viejo solo da un aviso de obsolescencia.
    for mods in ('pywhispercpp', 'piper_tts|piper', 'sounddevice', 'webview', 'mysql.connector', 'waitress'):
        error = None
        for mod in mods.split('|'):
            try:
                __import__(mod); error = None; break
            except Exception as exc:  # noqa: BLE001
                error = exc
        print('  OK   ' if error is None else '  FALTA', mod, '' if error is None else f'({type(error).__name__})')
    f = Fichas()
    print('Fichas:', len(f.especies), 'especies,', sum(f.tiene_ficha(i) for i in f.especies), 'con ficha -', f.origen)
    print('MySQL:', 'conecta' if f.actualizar_desde_mysql() else 'no conecta (se usa la copia local)')
    from generacion.servidor_llama import binario
    exe = binario()
    if exe:
        gpu = 'GPU' if any(exe.parent.glob('ggml-cuda*')) else 'CPU (elige solo la versión para tu procesador)'
        print(f'Motor del modelo: llama-server oficial en {exe.parent.name}/ - {gpu}')
    else:
        try:
            import llama_cpp
            print('Motor del modelo: llama-cpp-python, GPU:',
                  bool(getattr(llama_cpp, 'llama_supports_gpu_offload', lambda: False)()))
        except Exception:  # noqa: BLE001
            print('Motor del modelo: FALTA (Windows: python descargar_motor.py)')


def ya_abierto() -> bool:
    """True si otra copia de ObreVision Voice ya atiende en el puerto: no se cargan los modelos dos veces."""
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex((CFG['host'] if CFG['host'] not in ('0.0.0.0', '') else '127.0.0.1', int(CFG['puerto']))) != 0:
            return False
    log.warning('El puerto %s ya está en uso: ObreVision Voice parece estar abierto.', CFG['puerto'])
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, 'ObreVision Voice ya está abierto.', 'ObreVision Voice', 0x40)
        except Exception:  # noqa: BLE001
            pass
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--navegador', action='store_true')
    ap.add_argument('--sin-ventana', action='store_true')
    ap.add_argument('--diagnostico', action='store_true')
    a = ap.parse_args()
    if a.diagnostico:
        diagnostico(); return
    if ya_abierto():
        return
    app, orq = preparar()
    from generacion.llm import detener as llm_detener
    url = servidor(app)
    log.info('ObreVision Voice en %s', url)
    if a.sin_ventana:
        threading.Event().wait()
    if not a.navegador:
        try:
            import webview
            webview.create_window('ObreVision Voice · Refugio de Quibar', url, fullscreen=CFG['pantalla_completa'],
                                  min_size=(1024, 600), background_color='#1d2a24')
            webview.start(private_mode=True)
            orq.cerrar_sesion(motivo='salida')
            llm_detener()
            return
        except ImportError:
            log.warning('pywebview no está instalado: se abre el navegador.')
    import webbrowser
    webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        orq.cerrar_sesion(motivo='salida')


if __name__ == '__main__':
    sys.exit(main())
