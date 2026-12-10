"""BM25 en Python puro (sin dependencias): búsqueda textual en los documentos del asistente."""
from __future__ import annotations

import math
from collections import Counter

from nlu.normalizar import tokens

VACIAS = set('''a al algo como con cual cuales de del donde e el ella en entre es esa ese esta este esto hay la las le lo
los mas me mi muy no o para pero por que se si sin sobre su sus te tu un una unos unas y ya son ser fue era tiene tienen
puede pueden cuando tambien hace hacen'''.split())


def raiz(t: str) -> str:
    """Raíz por prefijo (camina/caminar/caminando -> camin): simple y eficaz en español."""
    return t[:5] if len(t) > 5 else t


def terminos(texto: str) -> list[str]:
    return [raiz(t) for t in tokens(texto) if t not in VACIAS and len(t) > 1]


class BM25:
    def __init__(self, k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs: list[Counter] = []
        self.largos: list[int] = []
        self.df: Counter = Counter()
        self.prom = 0.0

    def construir(self, textos: list[str]):
        self.docs = [Counter(terminos(t)) for t in textos]
        self.largos = [sum(d.values()) for d in self.docs]
        self.df = Counter()
        for d in self.docs:
            self.df.update(d.keys())
        self.prom = (sum(self.largos) / len(self.largos)) if self.largos else 0.0

    def puntajes(self, consulta: str) -> list[float]:
        q = terminos(consulta)
        n = len(self.docs)
        res = [0.0] * n
        for t in set(q):
            df = self.df.get(t, 0)
            if not df:
                continue
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            for i, d in enumerate(self.docs):
                f = d.get(t)
                if f:
                    res[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.largos[i] / (self.prom or 1)))
        return res
