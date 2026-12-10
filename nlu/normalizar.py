"""Normalización de texto para comparar sin tildes, mayúsculas ni signos."""
from __future__ import annotations

import re
import unicodedata

_NO_ALNUM = re.compile(r'[^a-z0-9ñ ]+')
_ESPACIOS = re.compile(r'\s+')


def sin_tildes(texto: str) -> str:
    # La ñ se conserva (año ≠ ano); el resto de los diacríticos se quita.
    texto = texto.replace('ñ', '\0').replace('Ñ', '\0')
    texto = ''.join(c for c in unicodedata.normalize('NFKD', texto) if not unicodedata.combining(c))
    return texto.replace('\0', 'ñ')


def normalizar(texto: str) -> str:
    t = sin_tildes((texto or '').lower())
    t = t.replace('-', ' ').replace('_', ' ')
    t = _NO_ALNUM.sub(' ', t)
    return _ESPACIOS.sub(' ', t).strip()


def singular(palabra: str) -> str:
    """Singular aproximado para comparar nombres (taguas→tagua, jergones→jergon)."""
    if len(palabra) > 4 and palabra.endswith('es') and palabra[-3] in 'nlrdj':
        return palabra[:-2]
    if len(palabra) > 3 and palabra.endswith('s') and not palabra.endswith('ss'):
        return palabra[:-1]
    return palabra


def tokens(texto: str) -> list[str]:
    return [singular(t) for t in normalizar(texto).split()]
