"""Propiedad exclusiva de micrófono y altavoces (contrato §1): un solo dueño a la vez, con token.

Precedencia: 'determinista' (modo accesible actual) puede expropiar a 'asistente'; el asistente
nunca expropia al determinista; 'panel' cede ante ambos. Arriendo de 30 s renovable.
"""
from __future__ import annotations

import threading
import time
import uuid

ARRIENDO_S = 30.0
PRIORIDAD = {'determinista': 3, 'asistente': 2, 'panel': 1}


class Ocupado(Exception):
    def __init__(self, dueno_actual):
        super().__init__(dueno_actual)
        self.dueno_actual = dueno_actual


_lock = threading.Lock()
_actual: dict | None = None        # {dueno, token, vence}
_al_expropiar: list = []           # callbacks(dueno_saliente, dueno_nuevo)


def _vigente():
    global _actual
    if _actual and _actual['vence'] < time.monotonic():
        _actual = None
    return _actual


def tomar(dueno: str) -> dict:
    global _actual
    if dueno not in PRIORIDAD:
        raise ValueError('dueño desconocido')
    with _lock:
        a = _vigente()
        if a and a['dueno'] != dueno:
            if PRIORIDAD[dueno] <= PRIORIDAD[a['dueno']]:
                raise Ocupado(a['dueno'])
            saliente = a['dueno']
            for cb in list(_al_expropiar):
                try:
                    cb(saliente, dueno)
                except Exception:  # noqa: BLE001
                    pass
        _actual = {'dueno': dueno, 'token': str(uuid.uuid4()), 'vence': time.monotonic() + ARRIENDO_S}
        return {'token': _actual['token'], 'expira_en_s': ARRIENDO_S}


def valido(token: str, renovar: bool = True) -> bool:
    with _lock:
        a = _vigente()
        if not a or a['token'] != token:
            return False
        if renovar:
            a['vence'] = time.monotonic() + ARRIENDO_S
        return True


def soltar(token: str) -> None:
    global _actual
    with _lock:
        if _actual and _actual['token'] == token:
            _actual = None


def estado() -> dict:
    with _lock:
        a = _vigente()
        return {'dueno_actual': a['dueno'] if a else None,
                'expira_en_s': round(a['vence'] - time.monotonic(), 1) if a else 0}


def al_expropiar(cb) -> None:
    _al_expropiar.append(cb)
