"""Conocimiento del asistente guardado en este equipo (no en MySQL).

  datos/conocimiento/especies/<id_especie>/*.md   documentos de UNA especie
  datos/conocimiento/general/*.md                 documentos generales y temáticos
                                                  (el embalse, el observatorio, curiosidades,
                                                   migraciones, ubicación geográfica...)

Cada archivo puede empezar con un encabezado opcional:
    ---
    titulo: Migraciones en el embalse
    fuente: Guía de aves de Chile (2024)
    ---

Los documentos pueden ser MUY largos: nunca se le entregan completos al modelo. Se cortan en
pasajes respetando las secciones (## del Markdown) y, ante una pregunta, solo viajan al modelo
los pocos pasajes que calzan (ver Conocimiento.buscar y su presupuesto de caracteres).

Un documento temático nombra varias aves. Por eso cada pasaje registra a qué especies menciona:
así "¿cada cuánto migra el cisne?" encuentra el trozo de migración aunque el archivo sea general.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

from config import DATOS
from nlu.normalizar import normalizar, tokens
from nlu import temas as T
from .bm25 import BM25, raiz, VACIAS

RAIZ = DATOS / 'conocimiento'
TAM_PASAJE = 700
PRESUPUESTO = 1800          # caracteres de fuentes que recibe el modelo (contexto de 2048 tokens)
_ORACIONES = re.compile(r'(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡"])')
# Sinónimos del dominio: el visitante dice "pelea" y la ficha dice "territorialidad, conflictos".
# Se agregan a la pregunta antes de buscar (prefijo de la palabra -> términos de las fichas).
SINONIMOS = {
    'pele': 'conflictos territorialidad defensa', 'agresiv': 'conflictos territorialidad defensa',
    'brav': 'conflictos territorialidad defensa', 'conflictiv': 'conflictos territorialidad',
    'territori': 'conflictos conflictivas territorialidad defensa',
    'ataca': 'conflictos defensa', 'migr': 'migracion llegada regreso epoca observacion',
    'viaj': 'migracion viajes largos', 'come': 'alimentacion', 'comid': 'alimentacion',
    'aliment': 'alimentacion', 'caza': 'alimentacion presas', 'vive': 'habitat distribucion',
    'viven': 'habitat distribucion', 'donde': 'habitat distribucion encuentra',
    'nid': 'reproduccion nido crias', 'cria': 'reproduccion crias polluelos', 'huev': 'reproduccion huevos',
    'pollu': 'reproduccion crias polluelos', 'reconoc': 'identificacion diferencias',
    'diferenc': 'identificacion diferencias comparacion', 'distingu': 'identificacion diferencias',
    'parec': 'identificacion diferencias comparacion', 'peligro': 'conservacion amenazas',
    'extinc': 'conservacion amenazas', 'amenaz': 'conservacion amenazas', 'angostura': 'embalse observatorio encuentra paisaje',
    'lugar': 'observatorio embalse encuentra paisaje', 'curios': 'curiosos adaptaciones', 'raras': 'ocasionales rara',
    'rara': 'ocasionales rara', 'cuando': 'epoca observacion calendario', 'temporada': 'epoca observacion calendario',
}


# Frases completas que cambian el sentido: "las que MÁS migran" pregunta por los viajes más largos.
FRASES = [(re.compile(r'\bmas (migr|viaj)'), 'viajes largos intercontinental'),
          (re.compile(r'\b(mas|muy) (conflictiv|agresiv|brav|pelead|territorial)'), 'conflictivas'),
          (re.compile(r'\b(cuando|que meses|que epoca) (llega|viene|se ve)'), 'llegada epoca calendario')]


def expandir(consulta: str) -> str:
    extra = []
    n = normalizar(consulta)
    for patron, terminos in FRASES:
        if patron.search(n):
            extra.append(terminos)
    for palabra in n.split():
        for prefijo, terminos in SINONIMOS.items():
            if palabra.startswith(prefijo):
                extra.append(terminos)
    return consulta + (' ' + ' '.join(extra) if extra else '')


_ENCABEZADO = re.compile(r'^(#{1,6})\s*(.+?)\s*#*$')


@dataclass
class Pasaje:
    texto: str
    id_especie: int | None
    titulo: str
    fuente: str
    origen: str                              # 'ficha:<campo>' o 'documento:<archivo>'
    seccion: str = ''                        # encabezado ## al que pertenece el trozo
    menciona: tuple[int, ...] = field(default_factory=tuple)   # especies nombradas en el trozo
    temas: frozenset = frozenset()                             # temas que trata (nlu/temas.py)

    @property
    def etiqueta(self) -> str:
        """Cómo se le presenta la fuente al modelo y al visitante."""
        return f'{self.titulo} · {self.seccion}' if self.seccion else self.titulo


def leer_documento(ruta: Path) -> tuple[dict, str]:
    texto = ruta.read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
    meta = {}
    if texto.startswith('---\n'):
        fin = texto.find('\n---', 4)
        if fin > 0:
            for linea in texto[4:fin].splitlines():
                if ':' in linea:
                    k, v = linea.split(':', 1)
                    meta[k.strip().lower()] = v.strip()
            texto = texto[fin + 4:]
    texto = re.sub(r'<!--.*?-->', '', texto, flags=re.S)         # comentarios de las plantillas
    texto = re.sub(r'^\s*[-*•]\s+', '', texto, flags=re.M)       # viñetas
    texto = re.sub(r'^\s*\|.*$', '', texto, flags=re.M)          # tablas
    texto = re.sub(r'```.*?```', '', texto, flags=re.S)          # bloques de código
    texto = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', texto)       # enlaces
    texto = re.sub(r'[*_`]{1,3}', '', texto)                     # énfasis (los # se conservan)
    return meta, texto.strip()


def trocear(texto: str, tam: int = TAM_PASAJE) -> list[tuple[str, str]]:
    """Corta en (sección, trozo). Respeta los encabezados del Markdown: un trozo nunca mezcla
    dos secciones, así 'Migración' no se confunde con 'Alimentación' del mismo archivo."""
    secciones: list[tuple[str, list[str]]] = [('', [])]
    for linea in texto.split('\n'):
        m = _ENCABEZADO.match(linea.strip())
        if m:
            secciones.append((m.group(2).strip(), []))
        else:
            secciones[-1][1].append(linea)
    salida: list[tuple[str, str]] = []
    for seccion, lineas in secciones:
        cuerpo = '\n'.join(lineas).strip()
        if not cuerpo:
            continue
        parrafos = [p.strip() for p in re.split(r'\n\s*\n', cuerpo) if p.strip()]
        actual = ''
        for p in parrafos:
            for o in (_ORACIONES.split(p) if len(p) > tam else [p]):
                o = ' '.join(o.split())
                if not o:
                    continue
                if actual and len(actual) + len(o) + 1 > tam:
                    salida.append((seccion, actual.strip()))
                    ultima = _ORACIONES.split(actual)[-1]
                    actual = (ultima + ' ' if len(ultima) < tam / 3 else '') + o
                else:
                    actual = (actual + ' ' + o) if actual else o
        if actual.strip():
            salida.append((seccion, actual.strip()))
    return salida


class Conocimiento:
    """Índice BM25 sobre fichas + documentos. Se reconstruye cuando llega algo nuevo."""

    def __init__(self, fichas):
        self.fichas = fichas
        self._lock = threading.Lock()
        self.pasajes: list[Pasaje] = []
        self.indice = BM25()
        self.documentos = 0
        self._nombres: list[tuple[int, str]] = []
        self._secciones: list[set[str]] = []
        self.reconstruir()

    @staticmethod
    def _raices(texto: str) -> set[str]:
        return {raiz(w) for w in tokens(texto) if w not in VACIAS and len(w) > 2}

    GENERICOS = {'aves', 'ave', 'espec', 'catal', 'cuale', 'cual', 'pajar', 'son', 'que', 'mas', 'zona', 'chile'}

    def calza_seccion(self, consulta: str, pasaje: Pasaje, temas: list[str] | None = None) -> bool:
        """¿El título de la sección trata justo lo que se pregunta? Por palabras (sin las genéricas) o porque
        el título es sobre el tema preguntado ("¿las más territoriales?" -> "Cuáles son las más conflictivas")."""
        if temas and T.de_seccion(pasaje.seccion) & T.acepta(temas):
            return True
        fuera = self.GENERICOS | getattr(self, '_raices_nombres', set())
        q = self._raices(expandir(consulta)) - fuera
        return bool(q & (self._raices(pasaje.seccion) - fuera))

    def _preparar_nombres(self):
        """Nombres normalizados para detectar qué aves nombra cada pasaje (coincidencia exacta)."""
        nombres = []
        for id_, e in self.fichas.especies.items():
            for clave in ('nombre_comun', 'nombre_cientifico'):
                v = (e.get(clave) or '').strip()
                if len(v) > 3:
                    nombres.append((id_, normalizar(v)))
        # Primero los nombres largos: "pato jergón grande" antes que "pato jergón".
        self._nombres = sorted(nombres, key=lambda x: -len(x[1]))
        # Palabras de los nombres ("garza GRANDE", "pato RANA"): no cuentan como tema de una sección.
        self._raices_nombres = set().union(*(self._raices(n) for _, n in nombres)) if nombres else set()

    def _menciona(self, texto: str) -> tuple[int, ...]:
        n = normalizar(texto)
        return tuple(sorted({id_ for id_, nombre in self._nombres if nombre in n}))

    def reconstruir(self):
        self._preparar_nombres()
        pasajes: list[Pasaje] = []
        etiquetas = {'descripcion': 'Descripción', 'habitat': 'Hábitat', 'alimentacion': 'Alimentación',
                     'actividad': 'Actividad', 'tipo_presencia': 'Presencia', 'estado_conservacion': 'Estado de conservación',
                     'dato_curioso': 'Dato curioso'}
        for id_, e in self.fichas.especies.items():
            for campo, etiqueta in etiquetas.items():
                if e.get(campo) and len(str(e[campo]).strip()) >= 15:
                    texto_ficha = f"{e['nombre_comun']}. {etiqueta}: {e[campo]}"
                    temas = frozenset(T.CAMPO_TEMAS.get(campo, set())) | T.de_pasaje('', str(e[campo]))
                    pasajes.append(Pasaje(texto_ficha, id_, f"Ficha de {e['nombre_comun']}", 'Catálogo ObreVision',
                                          f'ficha:{campo}', seccion=etiqueta, menciona=(id_,), temas=temas))
        docs = 0
        for ruta in sorted(RAIZ.glob('especies/*/*.md')) + sorted(RAIZ.glob('general/*.md')):
            try:
                meta, texto = leer_documento(ruta)
            except OSError:
                continue
            id_esp = int(ruta.parent.name) if ruta.parent.parent.name == 'especies' and ruta.parent.name.isdigit() else None
            titulo = meta.get('titulo') or ruta.stem.replace('_', ' ')
            trozos = trocear(texto)
            if not trozos:
                continue
            for seccion, t in trozos:
                menciona = self._menciona(f'{titulo} {seccion} {t}')
                if id_esp and id_esp not in menciona:
                    menciona = tuple(sorted(set(menciona) | {id_esp}))
                pasajes.append(Pasaje(t, id_esp, titulo, meta.get('fuente', ''),
                                      f'documento:{ruta.relative_to(RAIZ).as_posix()}', seccion, menciona,
                                      T.de_pasaje(seccion, t)))
            docs += 1
        indice = BM25()
        indice.construir([f'{p.titulo} {p.seccion} {p.texto}' for p in pasajes])
        # Raíces del título de cada sección, sin el nombre del ave ("Migración y época de observación").
        secciones = [self._raices(p.seccion) - self._raices_nombres for p in pasajes]
        with self._lock:
            self.pasajes, self.indice, self.documentos, self._secciones = pasajes, indice, docs, secciones

    def temas_de(self, id_: int) -> set[str]:
        """Temas sobre los que hay información de un ave (para ofrecer alternativas honestas)."""
        with self._lock:
            return set().union(*(p.temas for p in self.pasajes if p.id_especie == id_)) if self.pasajes else set()

    def frases(self, texto: str, consulta: str, temas: list[str] | None = None, n: int = 2) -> str:
        """Las 'n' oraciones de un trozo que mejor responden la pregunta (en su orden original).
        Así el respaldo sin modelo cita "el macho... la hembra es más parda" y no la primera oración."""
        oraciones = [o.strip() for o in _ORACIONES.split(texto.replace('\n', ' ')) if o.strip()]
        if len(oraciones) <= n:
            return ' '.join(oraciones)
        fuera = self.GENERICOS | getattr(self, '_raices_nombres', set())
        q = self._raices(expandir(consulta)) - fuera
        evidencias = [T.EVIDENCIA[x] for x in (temas or []) if x in T.EVIDENCIA]
        patrones = [p for tema, p in T.CONSULTA if tema in (temas or [])]
        puntos = []
        for i, o in enumerate(oraciones):
            no = normalizar(o)
            s = len(q & self._raices(o)) + 2 * any(e.search(no) for e in evidencias) + any(p.search(no) for p in patrones)
            puntos.append((s, -i, i))
        if max(p[0] for p in puntos) == 0:
            return ' '.join(oraciones[:n])
        elegidas = sorted(i for _, _, i in sorted(puntos, reverse=True)[:n])
        return ' '.join(oraciones[i] for i in elegidas)

    def buscar(self, consulta: str, especies: list[int] | None = None, k: int = 3,
               solo_documentos: bool = False, presupuesto: int | None = None,
               generales: bool = False, temas: list[str] | None = None) -> list[tuple[float, float, Pasaje]]:
        """Los pasajes que calzan, ordenados: (puntaje total, puntaje textual real, pasaje).

        'presupuesto' limita los caracteres totales: es lo que define cuánto texto de tus md ve
        el modelo. Nunca se le manda el documento completo, solo estos trozos.
        'generales' deja solo documentos que no son de un ave puntual (el lugar, temas).
        'temas' deja solo los trozos que tratan esos temas: "¿el macho y la hembra son distintos?" nunca
        recibe un trozo de distribución geográfica aunque comparta palabras con la pregunta."""
        with self._lock:
            pasajes, indice, secciones = self.pasajes, self.indice, self._secciones
        consulta = expandir(consulta)
        puntajes = indice.puntajes(consulta)
        esp = set(especies or ())
        pregunta = self._raices(consulta)
        validos = T.acepta(temas or [])
        res = []
        for i, (s, p) in enumerate(zip(puntajes, pasajes)):
            if validos and not (p.temas & validos):
                continue                                   # el trozo trata otro tema
            if validos:
                s += 2.0 * (1 if p.temas & T.ACEPTA.get(temas[0], {temas[0]}) else 0.5)
            # El título de la sección es la mejor pista de qué trata el trozo: "¿cada cuánto migra?"
            # debe preferir "## Migración" aunque el nombre del ave aparezca en todos los trozos.
            if s > 0 and i < len(secciones) and pregunta & secciones[i]:
                s += 1.5 * len(pregunta & secciones[i])
            if solo_documentos and not p.origen.startswith('documento:'):
                continue
            if generales and p.id_especie is not None:
                continue
            nombra = bool(esp & set(p.menciona))
            if esp and p.id_especie is not None and p.id_especie not in esp:
                continue                                   # ficha o documento de otra ave
            if esp and p.id_especie is None and not nombra:
                continue                                   # trozo temático que no habla de esta ave
            # Con el ave resuelta, sus pasajes cuentan aunque compartan pocas palabras con la pregunta.
            bonus = 0.6 if esp and p.id_especie in esp else (0.45 if nombra and esp else 0.0)
            if s > 0 or bonus:
                res.append((s + bonus, s, p))
        res.sort(key=lambda x: -x[0])
        res = res[:k]
        if presupuesto:
            elegidos, total = [], 0
            for fila in res:
                if elegidos and total + len(fila[2].texto) > presupuesto:
                    continue
                elegidos.append(fila); total += len(fila[2].texto)
            res = elegidos
        return res
