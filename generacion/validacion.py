"""Validación de lo que escribe el modelo antes de decirlo en voz alta.

validar(): reglas duras (especie, aves ajenas, cifras).
evaluar(): además revisa si la respuesta está vacía o cortada, si saluda sin motivo, si habla de sus
fuentes o instrucciones, si responde el tema preguntado, si se sostiene en las fuentes, si repite lo
anterior y si una comparación nombra a todas las aves. Devuelve un motivo concreto para reintentar.
Son controles razonables y baratos: reducen errores, no garantizan que no existan.
"""
from __future__ import annotations

import re

from nlu.normalizar import normalizar
from nlu.intencion import _FUERA_CATALOGO
from nlu import temas as T
from recuperacion.bm25 import raiz, VACIAS

_NUM = re.compile(r'\d+(?:[.,]\d+)?')
_RECHAZO = re.compile(r'\b(no tengo (esa )?informacion|no lo se|no se|no dispongo|no aparece|no se menciona|no_se)\b')


def validar(respuesta: str, fuentes: str, permitidas: list[int], resolutor, fichas) -> tuple[bool, str]:
    """Devuelve (válida, motivo). Reglas:
       - no nombra otra especie que no sea la pedida;
       - todo número que dice aparece en las fuentes;
       - no está vacía ni es un rechazo encubierto."""
    r = (respuesta or '').strip()
    if len(r) < 12:
        return False, 'vacia'
    rn = normalizar(r)
    if _RECHAZO.search(rn):
        return False, 'sin_datos'
    nombradas = resolutor.resolver(r).especies
    ajenas = [i for i in nombradas if i not in permitidas]
    if ajenas:
        return False, 'otra_especie:' + ','.join(fichas.nombre(i) for i in ajenas)
    # Aves conocidas que no están en el embalse (cóndor, picaflor, águila...): el modelo no debe nombrarlas.
    # Aves que no están en el embalse (cóndor, picaflor...): se rechazan si el modelo las trae de su
    # memoria. Si vienen en las fuentes (p. ej. "a diferencia de la garza chica"), son legítimas.
    fn = normalizar(fuentes)
    for m in _FUERA_CATALOGO.finditer(rn):
        nombre = m.group(1)
        if nombre not in ('pez', 'peces', 'rana') and nombre not in fn:
            return False, 'ave_fuera_catalogo:' + nombre
    fn = normalizar(fuentes)
    for n in _NUM.findall(r):
        if normalizar(n) not in fn:
            return False, 'numero_sin_fuente:' + n
    return True, 'ok'


def limpiar(respuesta: str, max_oraciones: int = 4) -> str:
    r = re.sub(r'[*_#`•]+|<\|im_end\|>|<\|endoftext\|>', '', respuesta or '').strip()
    r = re.sub(r'\s*\n+\s*', ' ', r)
    r = re.sub(r'^\s*(quibar|asistente|respuesta)\s*:\s*', '', r, flags=re.I)
    # "una ave" / "la ave" -> "un ave" / "el ave" (sustantivo femenino con a tónica); "aves" no cambia.
    r = re.sub(r'\b([Uu])na ave\b', r'\1n ave', r)
    r = re.sub(r'\b([Ll])a ave\b', lambda m: ('E' if m.group(1) == 'L' else 'e') + 'l ave', r)
    oraciones = re.split(r'(?<=[.!?])\s+', r)
    return ' '.join(oraciones[:max_oraciones]).strip()


_SALUDO_INI = re.compile(r'^\W*(hola|holi|buenas|buenos dias|bienvenid\w*|saludos|hey|que tal)\b|\bsoy quibar\b|\bme llamo quibar\b')
_META = re.compile(r'\bfuentes?\b|\bsegun (el|los|las|la) (texto|documento|fuente|informacion)|\binstrucciones\b|\bprompt\b'
                   r'|\b(contexto|informacion) (proporcionad|entregad|dad)|\bno se menciona\b|\bel texto (dice|indica)')
_TERMINAL = re.compile(r'[.!?…»"]$')
# Palabras de estilo o de relleno: no cuentan para medir si la respuesta se apoya en las fuentes.
_ESTILO = set(raiz(w) for w in (
    'quibar pregunta dato datos curioso curiosa interesante mira claro genial buena bueno increible verdad sabias '
    'ave aves especie especies pajaro pajaros embalse angostura observatorio visitante puedes puede pueden muy '
    'tambien ademas cuando donde como tiene tienen hace hacen suele suelen lugar lugares gran grande cosa cosas '
    'seguro bonito linda lindo hermosa hermoso favorita favorito encanta gusta cuento contarte cuenta quieres quiero '
    'saber conocer verla verlo ver vez veces siempre mucho muchos mucha muchas poco algo alguna alguno todo toda todos '
    'otra otro parte manera forma realmente bastante especial especiales ejemplo general aqui alli eso esto esta este').split())


def _raices(texto: str) -> set[str]:
    return {raiz(w) for w in re.findall(r'[a-zñ]+', normalizar(texto)) if len(w) >= 4 and w not in VACIAS}


def recortar(texto: str) -> str:
    """Quita una oración final cortada (el modelo llegó al tope de largo a mitad de frase)."""
    t = (texto or '').strip()
    if not t or _TERMINAL.search(t):
        return t
    corte = max(t.rfind('. '), t.rfind('! '), t.rfind('? '), t.rfind('… '))
    if corte > 20:
        return t[:corte + 1].strip()
    coma = max(t.rfind(', '), t.rfind('; '))              # sin oración completa: cortar en la última pausa
    if coma > len(t) * 0.5:
        t = t[:coma]
    t = re.sub(r'(\s+(y|o|pero|que|de|del|con|a|en|ademas|además|porque|como|para|el|la|los|las|un|una))+$', '', t.rstrip(' ,;:'))
    return t + '.'


def _respaldo(texto: str, fuentes: str, pregunta: str, nombres: set[str]) -> float:
    contenido = _raices(texto) - _ESTILO - nombres
    if len(contenido) < 3:
        return 1.0
    apoyo = _raices(fuentes) | _raices(pregunta)
    return len(contenido & apoyo) / len(contenido)


def _trata_tema(texto: str, temas: list[str], fuentes_tema: str) -> bool:
    if not temas:
        return True
    n = normalizar(texto)
    validos = T.acepta(temas)
    if any(p.search(n) for tema, p in T.CONSULTA if tema in validos):
        return True
    if any(T.EVIDENCIA[x].search(n) for x in validos if x in T.EVIDENCIA):
        return True
    # Sin palabras del tema: al menos debe compartir varias ideas con el trozo que lo responde.
    return len((_raices(texto) - _ESTILO) & _raices(fuentes_tema)) >= 3


def _repetitiva(texto: str, anterior: str) -> bool:
    oraciones = [normalizar(o) for o in re.split(r'(?<=[.!?])\s+', texto) if len(o) > 15]
    if len(oraciones) != len(set(oraciones)):
        return True
    if anterior:
        a, b = _raices(texto) - _ESTILO, _raices(anterior) - _ESTILO
        if a and b and len(a & b) / len(a | b) > 0.7:
            return True
    return False


def evaluar(respuesta: str, fuentes: str, permitidas: list[int], resolutor, fichas, *, pregunta: str = '',
            temas: list[str] | None = None, fuentes_tema: str = '', requeridas: list[int] | None = None,
            anterior: str = '', saludo_permitido: bool = False, umbral_respaldo: float = 0.5) -> tuple[bool, str, str]:
    """(válida, motivo, texto_limpio). motivo: ok | vacia | sin_datos | saludo | meta | otra_especie | ave_ajena |
    numero | comparacion_incompleta | no_responde | sin_respaldo | repetitiva."""
    texto = recortar(limpiar(respuesta, max_oraciones=6))
    rn = normalizar(texto)
    if 'NO_SE' in (respuesta or '').upper().replace(' ', '_') or _RECHAZO.search(rn):
        return False, 'sin_datos', texto            # "no está en las fuentes": se respeta, sin reintento
    if len(texto) < 20:
        return False, 'vacia', texto
    if not saludo_permitido and _SALUDO_INI.search(rn):
        return False, 'saludo', texto
    if _META.search(rn):
        return False, 'meta', texto
    ok, motivo = validar(texto, fuentes, permitidas, resolutor, fichas)
    if not ok:
        tipo = motivo.split(':')[0]
        return False, {'ave_fuera_catalogo': 'ave_ajena', 'numero_sin_fuente': 'numero'}.get(tipo, tipo), texto
    if requeridas:
        nombradas = set(resolutor.resolver(texto).especies)
        if not set(requeridas) <= nombradas:
            return False, 'comparacion_incompleta', texto
    # La pregunta final de oferta ("¿te cuento de su nido?") puede nombrar otro tema: no es una afirmación.
    oraciones = re.split(r'(?<=[.!?])\s+', texto)
    cuerpo = ' '.join(oraciones[:-1]) if len(oraciones) > 1 and oraciones[-1].rstrip().endswith('?') else texto
    if not _trata_tema(cuerpo, temas or [], fuentes_tema or fuentes):
        return False, 'no_responde', texto
    nombres = set().union(*(_raices(fichas.nombre(i)) for i in fichas.especies)) if fichas.especies else set()
    if _respaldo(cuerpo, fuentes, pregunta, nombres) < umbral_respaldo:
        return False, 'sin_respaldo', texto
    if _repetitiva(texto, anterior):
        return False, 'repetitiva', texto
    return True, 'ok', texto
