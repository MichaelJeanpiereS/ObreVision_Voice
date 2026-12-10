"""Temas de conversación: una sola definición para entender la pregunta, clasificar los trozos de
los documentos y validar que la respuesta hable de lo que se preguntó.

Cada tema tiene:
  - consulta:  patrones que lo reconocen en la pregunta (texto normalizado, sin tildes).
  - evidencia: (solo temas estrechos) palabras que DEBEN aparecer en un trozo para que realmente
               trate ese tema. Así "¿el cisne macho y la hembra son distintos?" no se responde con
               la sección de identificación del cisne si esta no dice nada de machos ni hembras.
Los trozos se etiquetan por el título de su sección (## del Markdown) y, para los temas estrechos,
por la evidencia en el propio texto.
"""
from __future__ import annotations

import re

from .normalizar import normalizar

# Orden = prioridad: el tema más específico va primero ("¿cómo son sus crías?" es reproducción, no aspecto).
_CONSULTA = [
    ('dimorfismo', r'\bmach[oa]s?\b|\bhembras?\b|\bsexo\b|\bdimorfismo\b|\bsexual'),
    ('reproduccion', r'\bcrias?\b|\bpollu?elos?\b|\bpichon|\bhuevos?\b|\bnid(o|os|ifica|ifican)\b|\banid(a|an|ar)\b'
                     r'|\bincub|\breproduc|\bcortejo\b|\bapare|\bpareja\b|\bpatitos?\b|\bbebes?\b|\bhijos\b|\bponen? huevos'),
    ('depredadores', r'\bdepredador|\benemig|\bquien (se )?(la|lo|las|los) (come|caza|ataca)|\b(la|lo|las|los) cazan\b'),
    ('longevidad', r'\bcuant(os|o) (a[nñ]os|tiempo) (vive|viven|dura)|\besperanza de vida|\bvive hasta|\blongev|\bque edad|\ba[nñ]os (vive|viven)'),
    ('vocalizacion', r'\bcant(o|a|an|ar|en|e|ando)\b|\bsonido|\bvoz\b|\bgrit|\bvocaliz|\bllamad[ao]s?\b|\bse (le )?escucha|\bsuena\b|\bgrazn|\bsilb'),
    ('territorialidad', r'\bterritori|\bpele|\bagresiv|\bconflict|\bdefiende|\bbrav[oa]s?\b|\bcompit|\bcompet|\bataca'),
    ('migracion', r'\bmigr|\bviaj|\bse van?\b|\bllegan?\b|\bvuelven?\b|\bdesde (donde|lejos)|\bmas lejos\b|\bde donde (viene|vienen|llega)|\bregres'),
    ('temporada', r'\bepoca\b|\btemporada|\bestacion(es)?\b|\bque meses?\b|\bverano|\binvierno|\bprimavera|\botono\b'
                  r'|\bcuando (se (la |lo )?(ve|puede ver)|hay|viene|vienen|llega|llegan|anda)'),
    ('alimentacion', r'\bque (come|comen|comia)\b|\bcome\b|\bcomen\b|\bcoman?\b|\bcomer\b|\bcomiendo\b|aliment|\bdieta\b|\bcomida\b|\bse nutre|\bcaza\b|\bcazan\b|\bpesca\b|\bpresas?\b'),
    ('conservacion', r'conserva|amenaz|\bpeligro\b|extinc|extingu|\bprotegid|vulnerable|\buicn\b|\bpoblacion'),
    ('taxonomia', r'cientific|\ben latin\b|\bnombre (tecnico|latino)\b|\bfamilia\b|\bgenero\b|\bparient'),
    ('similares', r'\bconfund|\bparecid|\bse parece|\bdistingu|\bdiferenci\w* (con|de|entre)\b|\ben que se diferencia'),
    ('adaptaciones', r'\badapta|\bcomo (hace|logra|puede) (para )?|\bpor que (puede|tiene|tienen|es capaz)|\bsilencios'),
    ('ecologia', r'\becolog|\bimportancia\b|\bimportante para\b|\bpara que sirve|\bfuncion (ecologica|en)'),
    ('humedales', r'\bhumedal|\becosistema|\bcalidad del agua'),
    ('presencia', r'\b(se puede ver|se ve|hay|esta|vive|anda)( \w+)? (aqui|aca|en angostura|en el embalse)\b'
                  r'|\bes (comun|frecuente|rar[oa]|escas[oa]|ocasional)\b|\bque tan (comun|frecuente)\b|\bfrecuen|\bocasional|\babundan'),
    ('observacion', r'\bobserv|\bavist|\bcomo (verla|verlo|encontrarla|encontrarlo)|\bdificil(es)? de (ver|observar)|\bmejor hora|\bbinocular'),
    ('habitat', r'\bhabitat|\bdonde (vive|viven|esta|se encuentra|duerme|anda|se ve)\b|\bvive\b|\bviven\b|\bhabita|\bambiente'),
    ('distribucion', r'\bdistribu|\ben que (partes|regiones|lugares|paises)|\bdonde (mas )?hay\b|\bque paises|\bregion(es)?\b'),
    ('comportamiento', r'\bcomportamiento|\bconducta|\bhabitos?\b|\bnocturn|\bdiurn|\bcrepuscul|\bde noche\b|\bde dia\b'
                       r'|\bactiv[oa]s?\b|\bactividad|\bbandada|\bsolitari|\bduerme|\bbucea|\bzambull|\bque hace\b'),
    ('curiosidades', r'\bcurios|\binteresante\b|\bsabias\b|\bdato\b|\bdivertid|\bsorprend|\bpor que\b|\bporque\b'),
    ('fisico', r'\bcomo es\b|\bcomo son\b|\bcomo se ve|\baspecto\b|\bapariencia|\bcolor|\bplumaje\b|\bplumas?\b|\btama[nñ]o\b'
               r'|\bmide\b|\bpesa\b|\bpico\b|\bpatas?\b|\bojos?\b|\breconoc|\bidentific|\bfisic|\bdescrib|\brosad|\bblanc|\bnegr|\bpeque[nñ]|\bgrande\b|\bchic[oa]\b'),
]
CONSULTA = [(t, re.compile(p)) for t, p in _CONSULTA]

# Temas estrechos: un trozo solo los trata si su texto trae esta evidencia.
EVIDENCIA = {
    'dimorfismo': re.compile(r'\bmach[oa]s?\b|\bhembras?\b|\bsexo'),
    'reproduccion': re.compile(r'\bnid|\bhuev|\bcria|\bpollu|\bincub|\bcortejo|\breproduc|\bpareja|\bpatit|\bjuvenil'),
    'depredadores': re.compile(r'\bdepred|\bpresa de\b|\benemig|\bcazad'),
    'longevidad': re.compile(r'\ba[nñ]os de vida|\bvive(n)? (hasta|unos|alrededor)|\blongev|\besperanza de vida'),
    'vocalizacion': re.compile(r'\bcant|\bvoz\b|\bsonid|\bgrazn|\bsilb|\bllamad|\bvocal|\bse escucha|\bgrit'),
}

# Título de sección (normalizado) -> temas. Cubre las fichas ampliadas y los documentos temáticos.
_SECCIONES = [
    ('identidad taxonomica', {'taxonomia'}), ('identificacion', {'fisico', 'similares'}), (' frente a ', {'similares', 'fisico'}),
    ('diferencia', {'similares', 'fisico'}), ('cambian de apariencia', {'fisico', 'dimorfismo'}),
    ('distribucion', {'distribucion'}), ('habitat', {'habitat'}), ('paisaje', {'habitat', 'lugar'}),
    ('alimentacion', {'alimentacion'}), ('funcion ecologica', {'ecologia'}), ('aliada del ecosistema', {'ecologia'}),
    ('bucean', {'alimentacion', 'comportamiento'}), ('comportamiento', {'comportamiento'}), ('actividad', {'comportamiento'}),
    ('reproduccion', {'reproduccion'}), ('polluelos', {'reproduccion'}),
    ('migracion', {'migracion'}), ('migratorias', {'migracion'}), ('viajes', {'migracion'}), ('llegada y regreso', {'migracion', 'temporada'}),
    ('movimientos', {'migracion'}), ('desplazamientos', {'migracion'}), ('dispersion', {'migracion'}), ('residen', {'migracion'}),
    ('fuera de temporada', {'temporada', 'presencia'}), ('epoca de observacion', {'temporada', 'observacion'}),
    ('calendario', {'temporada', 'migracion'}), ('cambios estacionales', {'temporada', 'migracion'}),
    ('territorialidad', {'territorialidad'}), ('conflict', {'territorialidad'}), ('defiende', {'territorialidad'}),
    ('competencia', {'territorialidad'}), ('depredacion', {'depredadores', 'territorialidad'}),
    ('conservacion', {'conservacion'}), ('amenaza', {'conservacion'}), ('categoria', {'conservacion'}),
    ('atencion especial', {'conservacion'}), ('calidad de agua', {'humedales', 'conservacion'}),
    ('datos curiosos', {'curiosidades'}), ('curiosidades', {'curiosidades'}), ('mitos', {'curiosidades'}),
    ('por que', {'curiosidades', 'adaptaciones'}), ('adaptaciones', {'adaptaciones'}), ('picos', {'adaptaciones', 'fisico'}),
    ('patas', {'adaptaciones', 'fisico'}), ('se escuchan', {'vocalizacion', 'observacion'}),
    ('presencia en angostura', {'presencia', 'observacion'}), ('dificiles de observar', {'observacion', 'presencia'}),
    ('ocasionales', {'presencia'}), ('poco habituales', {'presencia'}), ('rara', {'presencia'}),
    ('orientar al visitante', {'observacion', 'comportamiento'}), ('visitar un observatorio', {'observacion', 'lugar'}),
    ('donde se encuentra el observatorio', {'lugar'}), ('quibar', {'lugar'}), ('especies maneja', {'lugar'}),
    ('humedal', {'humedales'}), ('ciencia ciudadana', {'observacion'}),
]

# Qué temas de trozo sirven para responder cada tema de pregunta.
ACEPTA = {
    'dimorfismo': {'dimorfismo'}, 'fisico': {'fisico', 'similares', 'dimorfismo'}, 'similares': {'similares', 'fisico'},
    'habitat': {'habitat', 'distribucion'}, 'distribucion': {'distribucion', 'habitat'},
    'migracion': {'migracion', 'temporada'}, 'temporada': {'temporada', 'migracion', 'presencia'},
    'observacion': {'observacion', 'presencia', 'temporada'}, 'presencia': {'presencia', 'observacion', 'temporada'},
    'reproduccion': {'reproduccion'}, 'comportamiento': {'comportamiento'},
    'territorialidad': {'territorialidad', 'depredadores'}, 'depredadores': {'depredadores', 'territorialidad'},
    'adaptaciones': {'adaptaciones', 'curiosidades', 'fisico'}, 'curiosidades': {'curiosidades', 'adaptaciones'},
    'vocalizacion': {'vocalizacion'}, 'conservacion': {'conservacion'}, 'ecologia': {'ecologia', 'alimentacion'},
    'alimentacion': {'alimentacion'}, 'humedales': {'humedales'}, 'longevidad': {'longevidad'},
    'taxonomia': {'taxonomia'}, 'lugar': {'lugar'},
}

# Tema -> campo de la ficha de MySQL que lo responde (para el respaldo exacto sin modelo).
TEMA_CAMPO = {'alimentacion': 'alimentacion', 'habitat': 'habitat', 'fisico': 'descripcion',
              'conservacion': 'estado_conservacion', 'curiosidades': 'dato_curioso', 'comportamiento': 'actividad',
              'presencia': 'tipo_presencia', 'taxonomia': 'nombre_cientifico'}
CAMPO_TEMAS = {'descripcion': {'fisico'}, 'habitat': {'habitat'}, 'alimentacion': {'alimentacion'},
               'actividad': {'comportamiento'}, 'tipo_presencia': {'presencia', 'observacion'},
               'estado_conservacion': {'conservacion'}, 'dato_curioso': {'curiosidades', 'adaptaciones'},
               'nombre_cientifico': {'taxonomia'}}

HUMANO = {
    'dimorfismo': 'diferencias entre machos y hembras', 'reproduccion': 'su reproducción y sus crías',
    'depredadores': 'sus depredadores', 'longevidad': 'cuántos años vive', 'vocalizacion': 'su canto o sus sonidos',
    'territorialidad': 'su territorialidad', 'migracion': 'sus migraciones', 'temporada': 'en qué época se ve',
    'alimentacion': 'lo que come', 'conservacion': 'su estado de conservación', 'taxonomia': 'su clasificación',
    'similares': 'cómo distinguirla de aves parecidas', 'adaptaciones': 'sus adaptaciones', 'ecologia': 'su papel en el ecosistema',
    'humedales': 'los humedales', 'presencia': 'qué tan seguido se ve aquí', 'observacion': 'cómo observarla',
    'habitat': 'dónde vive', 'distribucion': 'su distribución', 'comportamiento': 'su comportamiento',
    'curiosidades': 'datos curiosos', 'fisico': 'cómo es', 'lugar': 'el observatorio',
}


def de_consulta(texto: str, maximo: int = 2) -> list[str]:
    """Temas de una pregunta, del más específico al más general."""
    t = normalizar(texto)
    return [tema for tema, patron in CONSULTA if patron.search(t)][:maximo]


def de_seccion(titulo: str) -> set[str]:
    t = ' ' + normalizar(titulo) + ' '
    temas = {tema for clave, temas in _SECCIONES if clave in t for tema in temas}
    if not temas:                                     # título sin palabra clave: se usan los patrones de pregunta
        temas = {tema for tema, patron in CONSULTA if patron.search(t)}
    return temas - set(EVIDENCIA)                     # los estrechos se deciden por la evidencia del texto


def de_pasaje(titulo_seccion: str, texto: str) -> frozenset[str]:
    temas = de_seccion(titulo_seccion)
    n = normalizar(texto)
    temas |= {tema for tema, patron in EVIDENCIA.items() if patron.search(n)}
    return frozenset(temas)


def acepta(temas_pregunta: list[str]) -> set[str]:
    return set().union(*(ACEPTA.get(t, {t}) for t in temas_pregunta)) if temas_pregunta else set()


def es_estrecho(tema: str) -> bool:
    return tema in EVIDENCIA
