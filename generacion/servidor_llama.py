"""Modelo de lenguaje vía el llama-server OFICIAL de llama.cpp (proceso aparte, HTTP local).

Por qué: el paquete precompilado de llama-cpp-python para Windows se compila con AVX-512 y en
procesadores sin esa extensión (ej. i5 de 10.ª generación) muere con 0xc000001d "instrucción
ilegal". Los binarios oficiales traen una librería por familia de procesador (sse42, haswell,
zen4...) y eligen sola la que corresponde al arrancar: funcionan en cualquier PC.

El objeto imita la parte de llama_cpp.Llama que usa el asistente (create_chat_completion en
modo stream), así el resto del código no cambia. Si Quibar se cierra, el servidor muere con él.
"""
from __future__ import annotations

import atexit
import json
import logging
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from config import BASE, CFG, RUNTIME

log = logging.getLogger('obv.llm')
CARPETA = BASE / 'motor_llm'


def binario() -> Path | None:
    """llama-server del proyecto (motor_llm/) o el indicado en la configuración."""
    propio = (CFG.get('llm_servidor') or '').strip()
    candidatos = [Path(propio)] if propio else []
    candidatos += [CARPETA / ('llama-server.exe' if os.name == 'nt' else 'llama-server')]
    candidatos += list(CARPETA.glob('*/llama-server.exe' if os.name == 'nt' else '*/llama-server'))
    return next((c for c in candidatos if c.is_file()), None)


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _atar_al_padre(proc: subprocess.Popen):
    """Windows: Job Object con KILL_ON_JOB_CLOSE. Si Quibar se cierra o se cae, el servidor muere."""
    if os.name != 'nt':
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in ('a', 'b', 'c', 'd', 'e', 'f')]

        class BASICA(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                        ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                        ('SchedulingClass', wintypes.DWORD)]

        class EXTENDIDA(ctypes.Structure):
            _fields_ = [('Basic', BASICA), ('Io', IO), ('ProcessMemoryLimit', ctypes.c_size_t),
                        ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                        ('PeakJobMemoryUsed', ctypes.c_size_t)]

        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        trabajo = k32.CreateJobObjectW(None, None)
        info = EXTENDIDA()
        info.Basic.LimitFlags = 0x2000                     # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(wintypes.HANDLE(trabajo), 9, ctypes.byref(info), ctypes.sizeof(info))
        k32.AssignProcessToJobObject(wintypes.HANDLE(trabajo), wintypes.HANDLE(int(proc._handle)))
        return trabajo                                     # se guarda: si se libera, el job se cierra
    except Exception as exc:  # noqa: BLE001
        log.info('No se pudo atar llama-server al proceso padre: %s', exc)
        return None


class ServidorLlama:
    def __init__(self, exe: Path | None = None, url: str | None = None):
        self.exe = exe
        self.url = url
        self.proc: subprocess.Popen | None = None
        self._trabajo = None
        self.version = ''

    @property
    def usa_gpu(self) -> bool:
        return bool(self.exe and any(self.exe.parent.glob('ggml-cuda*')))

    def iniciar(self, modelo: str, hilos: int, capas_gpu: int, contexto: int = 2048, espera_s: float = 120):
        puerto = _puerto_libre()
        self.url = f'http://127.0.0.1:{puerto}'
        # Un .py se lanza con este mismo Python (lo usan las pruebas en Windows, que no ejecuta scripts directo).
        cmd = ([sys.executable] if self.exe.suffix == '.py' else []) + [str(self.exe), '-m', modelo, '--host', '127.0.0.1', '--port', str(puerto),
               '-c', str(contexto), '-t', str(hilos), '-np', '1']      # una conversación a la vez: menos RAM
        if self.usa_gpu and capas_gpu != 0:
            cmd += ['-ngl', str(999 if capas_gpu < 0 else capas_gpu)]
        RUNTIME.mkdir(parents=True, exist_ok=True)
        self._log = open(RUNTIME / 'llama_server.log', 'w', encoding='utf-8', errors='replace')
        opciones = {'creationflags': 0x08000000} if os.name == 'nt' else {}   # CREATE_NO_WINDOW
        if os.name != 'nt':
            def _morir_con_padre():
                try:
                    import ctypes
                    import signal
                    ctypes.CDLL('libc.so.6').prctl(1, signal.SIGTERM)      # PR_SET_PDEATHSIG
                except Exception:  # noqa: BLE001
                    pass
            opciones['preexec_fn'] = _morir_con_padre
        try:
            self.proc = subprocess.Popen(cmd, cwd=str(self.exe.parent), stdout=self._log, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, **opciones)
        except OSError:
            self._log.close()
            raise
        self._trabajo = _atar_al_padre(self.proc)
        atexit.register(self.detener)
        limite = time.monotonic() + espera_s
        while time.monotonic() < limite:
            if self.proc.poll() is not None:
                motivo = f'llama-server se cerró (código {self.proc.returncode}): {self._cola_log()}'
                self.detener()                             # cierra el log: en Windows un archivo abierto no se puede borrar
                raise RuntimeError(motivo)
            try:
                with urllib.request.urlopen(self.url + '/health', timeout=2) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.4)
        self.detener()
        raise RuntimeError('llama-server no respondió a tiempo: ' + self._cola_log())

    @property
    def vivo(self) -> bool:
        return self.proc is None or self.proc.poll() is None     # sin proceso propio (url externa): se asume vivo

    def _cola_log(self) -> str:
        try:
            self._log.flush()
            lineas = (RUNTIME / 'llama_server.log').read_text(encoding='utf-8', errors='replace').strip().splitlines()
            return ' | '.join(lineas[-3:])[-300:]
        except OSError:
            return ''

    def create_chat_completion(self, messages, max_tokens=170, temperature=0.2, top_p=0.9,
                               repeat_penalty=1.1, stream=True, top_k=40, stop=None, timeout=30, **_):
        """Mismo formato de salida que llama_cpp: {'choices': [{'delta': {'content': ...}}]}."""
        cuerpo = json.dumps({'messages': messages, 'max_tokens': max_tokens, 'temperature': temperature,
                             'top_p': top_p, 'top_k': top_k, 'repeat_penalty': repeat_penalty,
                             'stop': list(stop or []), 'stream': True}).encode('utf-8')
        req = urllib.request.Request(self.url + '/v1/chat/completions', data=cuerpo,
                                     headers={'Content-Type': 'application/json'})
        # timeout = espera máxima entre datos: si el servidor se cuelga, la respuesta cae al respaldo.
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for crudo in resp:
                linea = crudo.decode('utf-8', 'replace').strip()
                if not linea.startswith('data:'):
                    continue
                dato = linea[5:].strip()
                if dato == '[DONE]':
                    break
                try:
                    trozo = json.loads(dato)
                except ValueError:
                    continue
                for opcion in trozo.get('choices') or []:
                    texto = (opcion.get('delta') or {}).get('content') or ''
                    if texto:
                        yield {'choices': [{'delta': {'content': texto}}]}

    def detener(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        if getattr(self, '_log', None) is not None and not self._log.closed:
            self._log.close()
