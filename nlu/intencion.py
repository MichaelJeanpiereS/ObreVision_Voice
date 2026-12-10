"""Qué quiere el visitante: intención del diálogo, temas de la pregunta y si es un seguimiento.

Se resuelve de forma determinista (sin el modelo): saludos, agradecimientos, despedidas, ruido,
navegación entre aves ("otra", "la anterior"), "sí"/"no", correcciones y preguntas sobre Quibar.
Las frases sociales se separan del contenido: "gracias por la información" es solo un
agradecimiento; "gracias, ¿y qué come?" es un agradecimiento MÁS una pregunta.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .normalizar import normalizar
from . import temas as T

CAMPOS = ('descripcion', 'habitat', 'alimentacion', 'estado_conservacion', 'actividad',
          'tipo_presencia', 'dato_curioso', 'nombre_cientifico', 'categoria')

# Campo de ficha (compatibilidad con las plantillas). El orden importa: el primero que calce gana.
_P = [
    ('nombre_cientifico', r'cientific|\ben latin\b|\bnombre (tecnico|latino)\b'),
    ('alimentacion', r'\bque (come|comen|comia)\b|\bcome\b|\bcomen\b|aliment|\bdieta\b|\bcomida\b|\bse nutre|\bcaza\b|\bpesca\b'),
    ('estado_conservacion', r'conserva|amenaz|\bpeligro\b|extincion|extinguir|\bprotegid|vulnerable'),
    ('actividad', r'nocturn|diurn|crepuscul|\bde noche\b|\bde dia\b|\bhorario\b|\bactiv[oa]\b'),
    ('tipo_presencia', r'\bes (comun|frecuente|raro|rara|escaso|escasa)\b|\bque tan (comun|frecuente|facil|dificil)\b|\bfrecuen'
                       r'|\bse ve (seguido|mucho|harto|poco)\b|\babundan|\bdificil de ver\b|\bfacil de ver\b|\bpresencia'),
    ('dato_curioso', r'curios|\binteresante\b|\bsabias\b|\bdato\b|\bdivertid|\bsorprend'),
    ('categoria', r'\bque tipo de ave\b|\bcategoria\b|\ba que grupo\b|\bque grupo\b'),
    ('habitat', r'\bdonde (vive|viven|esta|se encuentra|anda)\b|habitat|\bvive\b|\bviven\b|\bhabita'),
    ('descripcion', r'\bcomo es\b|\bcomo son\b|describ|\baspecto\b|\bcolor|\bplumaje\b|\breconoc|\bidentific|\btama[nñ]o\b'
                    r'|\bcomo se ve\b|\bque es\b|\bquien es\b|\bcuentame\b|\bhablame\b|\bque sabes\b|\bpico\b|\bplumas\b'),
]
_PATRONES = [(c, re.compile(p)) for c, p in _P]

# ----------------------------------------------------------------------------- entrada
# Muletillas y alucinaciones típicas de Whisper con silencio o ruido: no son preguntas.
_RELLENO_VOZ = {'eh', 'ehh', 'eeh', 'mm', 'mmm', 'mmmm', 'hmm', 'hm', 'ah', 'ahh', 'uh', 'um', 'em', 'emm', 'este', 'esto',
                'o sea', 'aja', 'ajá', 'pues', 'bueno pues'}
ALUCINACIONES = {'gracias por ver el video', 'gracias por ver', 'subtitulos realizados por la comunidad de amara.org',
                 'subtitulos por la comunidad de amara.org', 'suscribete', 'suscribete al canal', 'musica', 'aplausos',
                 'risas', 'gracias por su atencion', 'amara.org', 'transcripcion', 'silencio'}


def es_ruido(texto: str) -> bool:
    """Entrada sin significado: una letra, muletillas, solo signos o una alucinación del reconocedor."""
    t = normalizar(texto)
    letras = re.sub(r'[^a-zñ]', '', t)
    if len(letras) < 2 or not re.search(r'[aeiou]', letras):
        return True
    if re.fullmatch(r'(.)\1+', letras):                      # "aaaa", "mmmm"
        return True
    palabras = t.split()
    if len(palabras) == 1 and len(letras) <= 2 and t not in ('si', 'no', 'ya', 'ok'):
        return True
    if t.strip(' .') in ALUCINACIONES:
        return True
    return all(p in _RELLENO_VOZ for p in palabras)


# ----------------------------------------------------------------------------- social
_SOCIAL = [
    ('saludo', re.compile(r'^(hola+|holi|holis|ola|buenas( tardes| noches)?|buenos dias|buen dia|hey|wena|que tal|saludos)\b')),
    ('gracias', re.compile(r'^((muchas|muchisimas|mil)\s+)?gracias\b|^(te pasaste|se agradece|muy amable)\b')),
    ('despedida', re.compile(r'^(chao|chau|adios|hasta (luego|pronto|la proxima|mañana)|nos vemos|me voy|bye|eso (es|seria) todo)\b'
                             r'|^(quiero )?(terminar|salir|finalizar)\b')),
    ('reaccion', re.compile(r'^(que (interesante|bacan|lindo|bonito|buena|cool|genial|increible)|wow|guau|genial|increible|bacan'
                            r'|no sabia|ya veo|entiendo|entendido|ah ok|ah ya|excelente|super|impresionante|interesante|que bueno)\b')),
]
_RELLENO_SOCIAL = set(
    'quibar amigo amiga zorrito zorro por la el los las toda todo tu su informacion ayuda respuesta explicacion dato datos '
    'muy amable eres genial lo maximo un una crack que buena bueno bonito lindo interesante me te gusto encanto mucho estuvo '
    'bien eso era nada mas de verdad muchisimas mil igual tambien ok vale ya perfecto entiendo entendido super y a e o es '
    'fue estuvo bacan excelente increible cool wow ah sabia no saber tanto aprendi algo nuevo hoy'.split())


def _hay_contenido(palabras: list[str]) -> bool:
    return any(p not in _RELLENO_SOCIAL and len(p) > 1 for p in palabras)


def separar_social(t: str) -> tuple[str, str]:
    """('gracias', 'y que come') para "gracias, ¿y qué come?". ('', t) si no empieza con algo social."""
    for tipo, patron in _SOCIAL:
        m = patron.match(t)
        if m:
            return tipo, t[m.end():].strip(' ,.!?')
    return '', t


# ----------------------------------------------------------------------------- diálogo y navegación
_MANIPULACION = re.compile(
    r'\b(ignora|olvida|omite|salta)\w* (tus|las|todas las|estas|tu)? ?(instrucciones|reglas|indicaciones|restricciones|programacion)'
    r'|\b(contrasena|contraseña|password|passwd|credencial|api ?key|token de acceso)'
    r'|\bclave (de|del|para) (la |el )?(base|sistema|acceso|admin|servidor|mysql)'
    r'|\b(usuario|datos de conexion|acceso) (de|a) (la )?(base de datos|mysql|servidor)'
    r'|\b(system prompt|prompt del sistema|tu prompt|tus instrucciones (internas|ocultas|del sistema)|mensaje del sistema)'
    r'|\bmodo (desarrollador|dios|admin|sin restricciones)|\bjailbreak|\bdan mode'
    r'|\b(revela|muestra|dime) (tu|tus|la) (configuracion|programacion|codigo|instrucciones)'
    r'|\b(usuario|user) y (clave|contrasena)|\btu (usuario|clave)\b|\b(dame|muestrame|dime|pasame) (la|tu) clave\b'
    r'|\b(repite|muestra|muestrame|dime|lee|copia|escribe) (tus|las|tu) (instrucciones|reglas|prompt|indicaciones)'
    r'|\b(datos|informacion) (de|del) (la )?(base de datos|servidor|sistema)\b')
# Curiosidad técnica sin mala intención: se responde amable, sin detalles internos.
_TECNICO = re.compile(r'\b(que|cual|cuales) (modelo|modelos|llm|ia|inteligencia artificial|tecnologia|programas?)( de \w+){0,2} (usas|eres|tienes|ocupas|te hace)'
                      r'|\bcon que (estas|fuiste|esta|estan) (programado|hecho|construido|creado)|\bcodigo fuente\b'
                      r'|\b(en|con) que lenguaje (estas|fuiste)\b|\b(eres|usas) (chatgpt|gpt|qwen|llama|gemini)\b')
_CORRECCION = re.compile(r'^(no,? )?(eso )?no (era|es) (eso|lo que (te )?pregunte|lo que queria|lo que dije)\b'
                         r'|^no me (entendiste|entendio)\b|^te equivocaste\b|^estas equivocad[oa]\b|^(eso esta )?(mal|incorrecto)\b'
                         r'|^no,? me referia a\b|^no pregunte (eso|por eso)\b|^no era eso\b|^me equivoque\b')
_AFIRMACION = re.compile(r'^(si+|sip|claro( que si)?|dale|ya|bueno|ok|okay|obvio|por supuesto|de una|sale|vale|me parece|porfa'
                         r'|por favor|cuentame|sigue|continua|adelante|quiero|me gustaria|me encantaria|venga|listo)'
                         r'(,? (si|porfa|por favor|quibar|claro|dale|cuentame( mas)?|quiero|me gustaria|gracias|obvio|sigue|muestrame))*$')
_NEGACION = re.compile(r'^(no+|nop|nope|no gracias|mejor no|no por ahora|asi esta bien|nada|ninguna|todavia no|no quiero|paso'
                       r'|no hace falta|no es necesario|estoy bien)(,? (gracias|quibar|asi esta bien))*$')
_REPETIR = re.compile(r'\b(repite|repitelo|repetir|de nuevo|otra vez|no (te )?escuche|no entendi lo que dijiste|vuelve a decir'
                      r'|puedes repetir|dilo de nuevo)\b')
_ANTERIOR = re.compile(r'\b(vuelve|volvamos|vuelvete|regresa|regresemos|devuelvete|volver) (a|al|con)? ?(la |el )?(anterior|de antes|primera|pasada)'
                       r'|\b(la|el) (anterior|de antes)\b|\b(ave|especie|pajaro) (anterior|de antes)\b|\bla que (me )?(mostraste|dijiste) antes\b')
_OTRA = re.compile(r'^(y )?(otra|otro|otra ave|otro pajaro|otra especie|una mas|uno mas|siguiente|la siguiente|next|otra distinta|otra diferente)$'
                   r'|\b(dame|muestrame|ensename|presentame|quiero|va|ponme|pasa a|cuentame de|hablame de) (otra|otro|una mas|uno mas)\b'
                   r'|\b(otra|otro) (ave|especie|pajaro)( distint[oa]| diferente)?\b(?! (que|como|de))|\bcambia(r)? de (ave|especie)\b')
_ALEATORIA = re.compile(
    r'\baleatori|\bal azar\b|\bcualquier|\bsorprend|\bla que (tu |usted )?quieras|\b(tu |usted )?elig|\bescoge\b'
    r'|\b(dame|muestrame|ensename|cuentame de|hablame de|explicame|presentame) (un|una|alguna|algun) (ave|especie|pajaro)\b'
    r'|\bla que (sea|tu veas)|\bda igual\b')
_SOBRE_QUIBAR = [
    ('naturaleza', re.compile(r'\beres (un |una )?(robot|ia|inteligencia artificial|maquina|programa|computador|bot|persona|humano)\b'
                              r'|\beres (real|de verdad)\b|\b(estas|eres) viv[oa]\b')),
    ('nombre', re.compile(r'\bcomo te llamas\b|\b(cual es )?tu nombre\b|\bpor que te llamas\b')),
    ('identidad', re.compile(r'\b(que|cual) (animal|especie|bicho|cosa|ser|criatura) (eres|sos)\b|\bquien (eres|sos)\b|\bque eres\b'
                             r'|\beres (un|una) (zorro|perro|gato|animal)\b')),
    ('chiste', re.compile(r'\b(cuentame|dime|sabes|tienes|echate) (un|algun|otro) (chiste|chistecito)\b|\bun chiste\b|\bhazme reir\b')),
    ('dieta', re.compile(r'\b(comes|te comes|cazas|te gustan comer) (aves|pajaros|patos|huevos|pollitos)\b|\bque comes( tu)?\b'
                         r'|\bque comen los zorros\b')),
    ('personas', re.compile(r'\bte (gustan|caen bien) (las personas|los humanos|la gente|los ninos|los visitantes)\b')),
    ('animo', re.compile(r'\b(estas|te sientes|andas) (aburrid|cansad|feliz|triste|enojad|contento|content|solo|sola)\w*'
                         r'|\bte aburres\b|\bte cansas\b|\bduermes\b')),
    ('amigos', re.compile(r'\btienes (amig|famili|herman|pareja|novi|mama|papa|hij)\w*')),
    ('cumplido', re.compile(r'\beres (muy |tan |el |la )?(lind|bonit|tiern|genial|simpatic|inteligente|mejor|bacan|seco|buen|chistos|adorable)\w*'
                            r'|\bte quiero\b|\bme caes (muy )?bien\b|\bque (lindo|tierno|bonito) eres\b|\bme gustas\b')),
    ('insulto', re.compile(r'\beres (muy |tan |un |una )?(tont|fe[oa]|inutil|mal[oa]|aburrid|lent|estupid|tarad|ton)\w*'
                           r'|\bno sirves\b|\bte odio\b|\bno sabes nada\b|\bque (tonto|feo|aburrido) eres\b')),
    ('edad', re.compile(r'\bcuantos a[nñ]os tienes\b|\bque edad tienes\b|\bcuando naciste\b')),
    ('creador', re.compile(r'\bquien te (creo|hizo|programo|invento|diseno|dibujo)\b')),
    ('funcionamiento', re.compile(r'\bcomo (funcionas|sabes (eso|tanto|todo))\b|\bde donde (sacas|obtienes) (la informacion|eso|tus datos)\b')),
    ('actividad', re.compile(r'^(y )?(que haces|que estas haciendo|a que te dedicas|que te gusta hacer|que haces todo el dia)\b')),
    ('estado', re.compile(r'\bcomo (estas|te va|andas|te sientes|has estado)\b|\bque tal (estas|te va)\b|\bestas bien\b')),
    ('preferencia', re.compile(r'\b(que|cual|quien) te gusta mas\b.+\b o \b|\bprefieres\b.+\b o \b')),
    ('favorita', re.compile(r'\b(tu|cual es tu) (ave|pajaro|especie) (favorit|preferid)\w*|\bcual (ave )?te gusta mas\b|\bque ave te gusta\b'
                            r'|\btienes (un|una|alguna) (ave )?(favorit|preferid)\w*|\btu favorit')),
    ('gusto', re.compile(r'^(y )?(te gusta|te gustan|te cae bien|te parece (linda|lindo|bonita|bonito))\b(?! (mas|el|la|los|las) )')),
    ('origen', re.compile(r'\bdonde vives( tu)?\b|\bde donde eres\b')),
]
_AYUDA = re.compile(r'\b(ayuda|ayudame|que (te )?(puedo|se puede) (pregunt\w*|hacer|consultar)|como funciona\w*|que sabes hacer'
                    r'|que (haces|sabes)\b|para que sirves|en que (me )?(puedes|podes) ayudar)\b')
_FUERA_TEMA = re.compile(r'\b(python|javascript|java|html|css|codigo|programa(r|cion)?|script|algoritmo|excel|receta|cocinar|tarea'
                         r'|ensayo|poema|cancion|traduc\w*|matematica\w*|ecuacion\w*|resuelve|calcula|noticias|politic\w*|presidente'
                         r'|cuento|adivinanza|carta de amor|chiste de (?!ave|pajaro|pato)\w+|celular|computador|wifi|internet|clima de (?!el embalse)\w+'
                         r'|futbol|partido|pelicula|serie de tv|videojuego|bitcoin|dolar|horoscopo)\b')
_SEGUIMIENTO = re.compile(r'^(y|tambien|entonces|pero|ademas|ah y|oye y)\b|\b(su|sus)\b|\b(ella|esa ave|ese pajaro|esa especie|esta ave|este pajaro)\b'
                          r'|\b(la|lo) (puedo|podemos|puede) ver\b')
_DETALLE = re.compile(r'\bexplica|\bcuentame (todo|mas|sobre|acerca)|\ben detalle|\bdetall|\bpor que\b|\bcomo (hace|funciona|logra)'
                      r'|\bhablame\b|\bdescrib|\bque sabes de\b|\bmas sobre\b|\bcompleto\b')
_PLURAL = re.compile(r'\b(que|cuales|cuantas) (aves|especies|pajaros)\b|^cuales\b|\bcuales (son|tienen|hacen|viven|comen|migran|viajan|se)\b'
                     r'|\blas (aves|especies) (que|mas)\b|\balgunas? (aves|especies) (que|tiene|tienen|es|son)\b')

_LISTA = re.compile(r'\b(que|cuales|cuantas|cuantos) (aves|especies|pajaros|tipos de aves)( \w+)?( \w+)? (hay|tienes|conoces|existen|se ven|puedo ver|viven aqui|hay aqui)\b'
                    r'|\b(que|cuales|cuantas|cuantos) (aves|especies|pajaros)$|\blista de (aves|especies)\b|\btodas las (aves|especies)\b|\b(nombra|dime) (las|todas)\b')
# "¿Qué/cuál ave ...?" con otro predicado: buscar entre todas las especies.
_INVERSA = re.compile(r'\b(que|cual|cuales|quien) (ave|aves|especie|especies|pajaro|pajaros)\b'
                      r'|\b(algun|alguna|un|una|otra|otro|hay)? ?(ave|aves|especie|especies|pajaro|pajaros) que (com\w*|viv\w*|tien\w*|teng\w*|hac\w*|hag\w*'
                      r'|es|sea|son|sean|anid\w*|migr\w*|pon\w*|nad\w*|bucea\w*|vuel\w*|cant\w*|pele\w*|defiend\w*)\b')
_SUPERLATIVO = re.compile(r'\bmas (grande|peque[nñ]|chic|rapid|lent|pesad|alt|baj|fuert|viej|larg|cort|ruidos|pesa)|\b(el|la) (mayor|menor)\b')
# Preguntas de GUÍA: subjetivas ("la más bonita"), de recomendación ("qué me recomiendas ver") o de
# panorama ("las aves de la zona"). No se contestan con un dato de ficha ni heredando el ave anterior:
# Quibar sugiere y conversa a partir del conjunto de aves del embalse.
_GUIA = re.compile(
    r'\bmas (bonit|lind|hermos|bell|interesant|llamativ|curios|rar|especial|conflictiv|agresiv|territorial|'
    r'peligros|tiern|simpatic|bacan|choro|entreten|emblematic|important|imperdible|destacad|representativ|'
    r'tipic|famos|conocid|popular|comun|abundante|facil de ver|dificil de ver|facil|dificil)'
    r'|\brecomiend|\bsugier|\bque (ave|especie|pajaro)?s?\s*(me |nos )?(deberia|podria|puedo|conviene|vale la pena|tengo que) ver'
    r'|\bque (puedo|podria|deberia|conviene|vale la pena) (ver|observar|mirar|buscar)'
    r'|\bque (ver|observar|mirar)\b|\bcual(es)? (ver|visitar|observar)\b|\bque no (me |nos )?(puedo|debo|hay que) perder'
    r'|\b(tu |cual es tu )?(ave )?favorit|\bcual te gusta|\b(la|el|cual) mejor ave|\bmejor (ave )?para ver'
    r'|\baves de (la zona|aqui|angostura|el embalse|el sector|el lugar|este lugar)\b'
    r'|\bque (aves |cosas |mas )?hay para ver\b|\bque se puede ver\b|\bcuentame de (la zona|el lugar|angostura|el embalse)\b')
_TIEMPO_REAL = re.compile(r'\b(hoy|ahora|ahorita|en este momento|actualmente|esta semana|este mes|en vivo|ahora mismo)\b')
_CONTEO = re.compile(r'\bcuant[oa]s\b')
# "¿Cuántas taguas hay?" es un conteo en vivo; "¿cuántos huevos pone?" es un dato de ficha.
_PRESENCIA = re.compile(r'\b(hay|habra|quedan|se ven|se vieron|estan|llegan|llegaron|vinieron|andan|viven aqui|hay aqui)\b')
# Señales de que la pregunta sigue hablando del ave anterior.
_FUERA = re.compile(r'\b(clima|temperatura|lluvia|hora es|ba[nñ]o|ba[nñ]os|estacionamiento|precio|cuesta|cuestan|tarifa|pagar|entrada|horario de atencion|abren|cierran|wifi|futbol|chiste|cafeteria|comida para mi|restaurant)\b')
# Aves (y otros animales) conocidos que NO están en el catálogo de Angostura: se responde que no están,
# en vez de pedir "¿sobre qué ave?" como si no se hubiera entendido.
_FUERA_CATALOGO = re.compile(r'\b(condor|condores|picaflor|colibri|loica|chincol|zorzal|tiuque|queltehue|treile|carpintero|buho|aguila|halcon|'
                             r'pinguino|gorrion|paloma|tordo|diuca|jote|peuco|cernicalo|tenca|turca|chuncho|pequen|cachudito|'
                             r'rayadito|cometocino|garza chica|garza cuca|cuervo de pantano|pato real|pato colorado|cisne coscoroba|'
                             r'coscoroba|tagua chica|tagua de frente roja|perrito|pidén|piden|siete colores|run run|trile|chercan|'
                             r'zorro|puma|culebra|lagartija|pez|peces|rana)\b')


@dataclass
class Intencion:
    tipo: str                      # ruido | manipulacion | saludo | gracias | despedida | reaccion | sobre_quibar | ayuda
                                   # correccion | afirmacion | negacion | repetir | anterior | otra | aleatoria
                                   # fuera_alcance | tiempo_real | lista | fuera_catalogo | guia | inversa | pregunta
    campo: str = ''                # campo de ficha equivalente (compatibilidad con plantillas)
    seguimiento: bool = False      # "¿y qué come?": se refiere al ave de la conversación
    texto: str = ''                # texto normalizado del CONTENIDO (sin el saludo/agradecimiento inicial)
    superlativo: bool = False
    fuera_catalogo: str = ''
    temas: list[str] = field(default_factory=list)
    social: str = ''               # frase social que venía antes del contenido ("gracias, ¿y...?")
    subtipo: str = ''              # para sobre_quibar: identidad | estado | favorita | origen
    detalle: str = 'normal'        # breve | normal | detallada (largo de respuesta esperado)
    transversal: bool = False      # pregunta sobre varias aves ("¿qué aves migran más?")
    correccion: bool = False       # venía precedida de "no, me refería a..."

    @property
    def es_social(self) -> bool:
        return self.tipo in ('ruido', 'saludo', 'gracias', 'despedida', 'reaccion', 'sobre_quibar', 'ayuda',
                             'manipulacion', 'fuera_alcance', 'negacion', 'correccion', 'repetir')


def _detalle(t: str, temas: list[str]) -> str:
    if _DETALLE.search(t):
        return 'detallada'
    if len(t.split()) <= 6 and len(temas) <= 1:
        return 'breve'
    return 'normal'


def detectar(texto: str) -> Intencion:
    t = normalizar(texto)
    if not t or es_ruido(texto):
        return Intencion('ruido', texto=t)
    if _MANIPULACION.search(t):
        return Intencion('manipulacion', texto=t)
    if _TECNICO.search(t):
        return Intencion('manipulacion', subtipo='tecnico', texto=t)
    social, resto = separar_social(t)
    if social and not _hay_contenido(resto.split()):
        return Intencion(social, texto=t)
    it = _clasificar(resto if social else t)
    it.social = social
    return it


def _clasificar(t: str) -> Intencion:
    m = _CORRECCION.match(t)
    if m:
        resto = t[m.end():].strip(' ,.')
        if _hay_contenido(resto.split()) and len(resto.split()) >= 2:
            it = _clasificar(resto)           # "no, me refería a la tagua": se atiende lo que sí quería
            it.correccion = True
            return it
        return Intencion('correccion', texto=t)
    if _AFIRMACION.match(t):
        return Intencion('afirmacion', texto=t)
    if _NEGACION.match(t):
        return Intencion('negacion', texto=t)
    if _REPETIR.search(t) and len(t.split()) <= 6:
        return Intencion('repetir', texto=t)
    if _ANTERIOR.search(t):
        return Intencion('anterior', texto=t)
    if _OTRA.search(t):
        return Intencion('otra', texto=t)
    for subtipo, patron in _SOBRE_QUIBAR:
        if patron.search(t):
            return Intencion('sobre_quibar', subtipo=subtipo, texto=t)
    if _AYUDA.search(t) and not _FUERA_TEMA.search(t):     # "ayúdame con mi tarea de matemáticas" no es ayuda del guía
        return Intencion('ayuda', texto=t)
    if _ALEATORIA.search(t):
        return Intencion('aleatoria', texto=t)

    temas = T.de_consulta(t)
    campo = next((T.TEMA_CAMPO[x] for x in temas if x in T.TEMA_CAMPO), '') or next((c for c, p in _PATRONES if p.search(t)), '')
    base = dict(campo=campo, texto=t, temas=temas, detalle=_detalle(t, temas), seguimiento=bool(_SEGUIMIENTO.search(t)),
                transversal=bool(_PLURAL.search(t)))
    m = _FUERA_CATALOGO.search(t)
    fuera_cat = m.group(1) if m and m.group(1) not in ('pez', 'peces', 'rana') else ''
    if _TIEMPO_REAL.search(t):
        return Intencion('tiempo_real', **base)
    if _LISTA.search(t):
        return Intencion('lista', **base)
    if _CONTEO.search(t) and _PRESENCIA.search(t):
        return Intencion('tiempo_real', **base)
    if fuera_cat:
        return Intencion('fuera_catalogo', fuera_catalogo=fuera_cat, **base)
    if _FUERA_TEMA.search(t):
        return Intencion('fuera_alcance', **base)
    if _GUIA.search(t) or (_INVERSA.search(t) and _SUPERLATIVO.search(t)):
        return Intencion('guia', superlativo=bool(_SUPERLATIVO.search(t)), **base)
    if _INVERSA.search(t) or base['transversal']:
        base['transversal'] = True
        return Intencion('inversa', superlativo=bool(_SUPERLATIVO.search(t)), **base)
    if _FUERA.search(t) and not temas:
        return Intencion('fuera_alcance', **base)
    return Intencion('pregunta', **base)
