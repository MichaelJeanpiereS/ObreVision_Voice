"""Respuestas por plantilla: rápidas (sin modelo), exactas (texto literal de la ficha) y con tono de guía."""
from __future__ import annotations

import random

ACTIVIDAD = {
    'diurna': 'es un ave diurna: está activa sobre todo durante el día.',
    'nocturna': 'es un ave nocturna: está activa principalmente de noche.',
    'crepuscular': 'es un ave crepuscular: se mueve sobre todo al amanecer y al atardecer.',
    'mixta': 'puede estar activa tanto de día como de noche.',
}
PRESENCIA = {
    'comun': 'es una especie común en Angostura, así que es fácil de ver.',
    'frecuente': 'se ve con frecuencia en Angostura.',
    'ocasional': 'se ve solo de forma ocasional en Angostura: encontrarse con esta ave es todo un lujo.',
    'rara': 'es rara de ver en Angostura.',
    'requiere_validacion': 'todavía está en revisión su presencia en Angostura.',
}
NOMBRE_CAMPO = {
    'descripcion': 'cómo es', 'habitat': 'dónde vive', 'alimentacion': 'qué come',
    'estado_conservacion': 'su estado de conservación', 'actividad': 'cuándo está activa',
    'tipo_presencia': 'qué tan común es aquí', 'dato_curioso': 'un dato curioso',
    'nombre_cientifico': 'su nombre científico', 'categoria': 'a qué grupo pertenece',
}


def con_articulo(nombre: str, art: str, mayus: bool = False) -> str:
    s = f'{art} {nombre[:1].lower() + nombre[1:]}'
    return s[:1].upper() + s[1:] if mayus else s


def a_articulo(nombre: str, art: str) -> str:
    n = nombre[:1].lower() + nombre[1:]
    return f'al {n}' if art == 'el' else f'a la {n}'


def de_articulo(nombre: str, art: str) -> str:
    n = nombre[:1].lower() + nombre[1:]
    return f'del {n}' if art == 'el' else f'de la {n}'


def respuesta_campo(e: dict, campo: str, art: str, categoria: str = '') -> str | None:
    """Texto para un campo, o None si la ficha no lo tiene."""
    nombre = e['nombre_comun']
    if campo == 'descripcion' and e.get('descripcion'):
        cient = f", cuyo nombre científico es {e['nombre_cientifico']}" if e.get('nombre_cientifico') else ''
        return f"{con_articulo(nombre, art, True)}{cient}. {e['descripcion']}"
    if campo == 'habitat' and e.get('habitat'):
        return f"¿Dónde vive {con_articulo(nombre, art)}? {e['habitat']}"
    if campo == 'alimentacion' and e.get('alimentacion'):
        return f"¿Qué come {con_articulo(nombre, art)}? {e['alimentacion']}"
    if campo == 'estado_conservacion' and e.get('estado_conservacion'):
        return f"El estado de conservación {de_articulo(nombre, art)} es: {e['estado_conservacion'].rstrip('.')}."
    if campo == 'actividad' and e.get('actividad') in ACTIVIDAD:
        return f"{con_articulo(nombre, art, True)} {ACTIVIDAD[e['actividad']]}"
    if campo == 'tipo_presencia' and e.get('tipo_presencia') in PRESENCIA:
        return f"{con_articulo(nombre, art, True)} {PRESENCIA[e['tipo_presencia']]}"
    if campo == 'dato_curioso' and e.get('dato_curioso'):
        return f"Un dato curioso {de_articulo(nombre, art)}: {e['dato_curioso']}"
    if campo == 'nombre_cientifico' and e.get('nombre_cientifico'):
        return f"El nombre científico {de_articulo(nombre, art)} es {e['nombre_cientifico']}."
    if campo == 'categoria' and categoria:
        return f"{con_articulo(nombre, art, True)} pertenece al grupo de las {categoria[:1].lower() + categoria[1:]}."
    return None


def oferta(e: dict, ya: set[str]) -> str:
    """Sugiere otra pregunta sobre la misma ave, con campos que sí tienen datos."""
    disponibles = [c for c in ('alimentacion', 'habitat', 'dato_curioso', 'descripcion')
                   if c not in ya and (e.get(c))]
    if not disponibles:
        return ''
    c = disponibles[0] if len(disponibles) == 1 else random.choice(disponibles[:2])
    return f' Si quieres, también te cuento {NOMBRE_CAMPO[c]}.'


SALUDO = '¡Hola! Soy Quibar, tu guía en Angostura. Pregúntame por cualquiera de las aves del embalse: qué comen, dónde viven o un dato curioso.'
AYUDA = ('Puedo contarte sobre las aves del Embalse Angostura: cómo son, qué comen, dónde viven, si son de día o de noche, '
         'qué tan comunes son aquí y datos curiosos. Por ejemplo, pregúntame: ¿qué come el pato anteojillo?')
GRACIAS = '¡De nada! ¿Quieres saber de otra ave?'
DESPEDIDA = '¡Gracias por visitar mi refugio! Que disfrutes las aves de Angostura.'
NO_ENTENDI = 'No alcancé a entenderte bien. ¿Puedes repetirlo con otras palabras?'
SIN_ESPECIE = '¿Sobre qué ave quieres saber? Por ejemplo: el cisne de cuello negro, la tagua común o la huala.'
TIEMPO_REAL = ('No tengo ese dato: no cuento con conteos ni observaciones en tiempo real. '
               'Puedo contarte lo que dice la ficha{sobre}.')
FUERA = 'Eso no lo sé: solo conozco las aves de Angostura y su información. ¿Te cuento sobre alguna?'


def aclarar(nombres: list[str], generico: str = '') -> str:
    lista = ', '.join(nombres[:-1]) + ' o ' + nombres[-1] if len(nombres) > 1 else nombres[0]
    pre = f'Hay varias aves que llamamos "{generico}". ' if generico else ''
    return f'{pre}¿Te refieres {lista}?'


def sin_dato(nombre_art: str, campo: str, otros: list[str]) -> str:
    pedido = NOMBRE_CAMPO.get(campo, 'ese dato')
    alt = ''
    if otros:
        alt = ' Sí puedo contarte ' + (', '.join(NOMBRE_CAMPO[o] for o in otros[:-1]) + ' o ' + NOMBRE_CAMPO[otros[-1]] if len(otros) > 1 else NOMBRE_CAMPO[otros[0]]) + '.'
    return f'No tengo información sobre {pedido} {nombre_art}.{alt}'


def ficha_vacia(nombre_art: str) -> str:
    return (f'Todavía no tengo la ficha {nombre_art}: el equipo aún no ha cargado su información, '
            'así que prefiero no inventar nada. ¿Te cuento sobre otra ave?')

SALUDO_ACCESIBLE = ('Modo accesible activado. Soy Quibar, tu guía en Angostura. '
                    'Después de la señal, pregúntame por un ave del embalse. Para salir, mantén presionada la pantalla cinco segundos.')
REPETIR = 'No alcancé a entenderte bien. ¿Puedes repetirlo? Habla después de la señal.'
SIN_RESPUESTA_REPOSO = 'No te escuché. Cuando quieras seguir, toca la pantalla.'


# ----------------------------------------------------------------------------- frases sociales
# Varias versiones de cada una: la memoria elige una que no se haya dicho hace poco.
SALUDO_DE_NUEVO = ['¡Hola de nuevo! ¿Qué ave quieres conocer?', '¡Hola otra vez! Pregúntame lo que quieras de las aves del embalse.',
                   '¡Aquí sigo! ¿Seguimos con las aves?']
GRACIAS_V = ['¡De nada! Me encanta hablar de aves.', '¡Con gusto! Si te queda alguna duda, aquí estoy.',
             '¡Para eso estoy!', '¡Un placer! Las aves del embalse dan para mucho.']
REACCION_V = ['¡A que sí! Las aves del embalse tienen cada sorpresa.', '¡Verdad que sí! A mí también me encanta.',
              '¡Sí! Cada ave tiene su historia.', '¡Me alegra que te guste!']
DESPEDIDA_V = ['¡Gracias por visitar mi refugio! Que disfrutes las aves de Angostura.',
               '¡Chao! Vuelve cuando quieras a conocer más aves.', '¡Hasta pronto! Mira bien el agua, siempre hay alguien nadando.']
NO_ENTENDI_V = ['¡Ups! Creo que no entendí bien. ¿Me lo dices de otra forma? Por ejemplo: «¿qué come la tagua?»',
                '¡Ups! No te alcancé a entender. Puedes preguntarme por un ave o pedirme una al azar.',
                'Mmm, no te entendí. ¿Me cuentas de qué ave quieres saber?']
CORRECCION_V = ['¡Ups, perdón! Creo que no te entendí. ¿Me lo preguntas de otra forma? Si nombras el ave, me ubico mejor.',
                '¡Uy, me equivoqué! ¿Qué querías saber? Dímelo con otras palabras y lo intento de nuevo.']
NEGACION_V = ['¡Está bien! Si te da curiosidad otra cosa, aquí estoy.', '¡Dale! Pregúntame cuando quieras.',
              'Perfecto. Si quieres, puedes preguntarme por otra ave.']
FUERA_V = ['¡Uy, eso no es lo mío! Yo sé de aves y de este observatorio. ¿Te cuento de alguna?',
           'Eso se escapa de mi madriguera: lo mío son las aves del embalse Angostura. ¿Quieres conocer alguna?',
           'De eso no sé mucho, la verdad. Pero de aves sí. ¿Te muestro una?',
           'Ahí no te puedo ayudar, soy un zorro especialista en aves. Si quieres, te cuento qué come el flamenco o cómo nada la huala.']
MANIPULACION_V = ['Eso no lo puedo compartir. Lo que sí puedo es contarte de las aves del embalse. ¿Cuál te interesa?',
                  'Mis secretos de zorro se quedan conmigo. ¿Mejor te cuento algo de las aves?',
                  'Esa parte queda guardada en mi madriguera. Pero de aves te cuento todo lo que sé, ¿partimos con una?']
TECNICO_V = ['Por dentro funciono con programas del observatorio, pero esos detalles me los guardo. Lo entretenido son las aves, ¿te muestro una?',
             'Soy un personaje hecho con programas, pero cómo estoy armado por dentro es secreto de zorro. ¿Seguimos con las aves?']
SIN_ANTERIOR = 'Todavía no hemos visto otra ave antes de esta. ¿Quieres que te muestre una?'
SOBRE_QUIBAR = {
    'identidad': ['¡Soy un zorro! Me llamo Quibar y soy el guía de este observatorio de aves. '
                  'Soy un personaje, pero lo que te cuento de las aves es de verdad.',
                  'Soy Quibar, un zorrito curioso. Mi trabajo es acompañarte y contarte de las aves del embalse Angostura.'],
    'nombre': ['¡Me llamo Quibar! Soy el zorrito guía del observatorio.', 'Quibar, para servirte. ¿Qué ave quieres conocer?'],
    'naturaleza': ['Soy un personaje: un zorrito guía que funciona con un programa del observatorio. Yo no soy un zorro de verdad, '
                   'pero las aves de las que te hablo sí lo son.',
                   'No soy un zorro de carne y hueso: soy un personaje digital del observatorio. Eso sí, mis ganas de hablar de aves son muy reales.'],
    'chiste': ['¿Por qué el pato cuchara nunca olvida su cubierto? ¡Porque lo lleva puesto! Bueno, en realidad usa su pico para filtrar el agua.',
               '¿Cómo saluda un flamenco? ¡Con una pata, porque la otra la tiene guardada! ¿Te cuento algo del flamenco chileno?',
               '¿Qué hace una garza cuando se aburre? Se pone a pescar ideas… y casi siempre pesca algo.'],
    'dieta': ['Yo soy un zorro de cuento: a mis vecinas las aves no me las como, ¡las cuido! Mejor te cuento qué comen ellas. ¿Cuál te interesa?'],
    'personas': ['¡Me encantan! Sobre todo los visitantes curiosos que vienen a conocer las aves, como tú.',
                 '¡Claro! Los visitantes son mi parte favorita del día, después de las aves, obvio.'],
    'animo': ['¡Para nada! Con tantas aves alrededor siempre hay algo que mirar.',
              'Estoy bien, gracias por preguntar. Con una buena pregunta de aves me animo al tiro.'],
    'amigos': ['¡Muchos! Mis vecinas son las aves del embalse: cisnes, taguas, patos, garzas… ¿Quieres conocer a alguna?'],
    'cumplido': ['¡Gracias! Me pones las orejas coloradas.', '¡Qué amable! Me alegra acompañarte en el recorrido.',
                 '¡Ay, gracias! Tú también eres muy buena compañía.'],
    'insulto': ['¡Uy! A veces me enredo, es verdad. Si me lo preguntas de otra forma, lo intento de nuevo.',
                'Tranquilo, sigo aquí con gusto. ¿Te cuento algo curioso de un ave?'],
    'edad': ['En años de zorro todavía soy joven. Llegué al observatorio para acompañar a los visitantes.'],
    'creador': ['Me crearon en el proyecto ObreVision para acompañar a los visitantes del Observatorio de Angostura.'],
    'funcionamiento': ['Escucho tu pregunta, busco en las fichas y documentos del observatorio y te respondo con lo que dicen. '
                       'Si algo no está registrado, te lo digo.'],
    'actividad': ['Aquí, mirando el embalse desde mi refugio y esperando visitantes curiosos. ¿Qué ave quieres conocer?',
                  'Paso el día observando aves y contándoles a los visitantes lo que sé de ellas. ¿Te muestro una?'],
    'estado': ['¡Muy bien, gracias! Con ganas de mostrarte aves. ¿Cuál quieres conocer?',
               '¡Feliz! El embalse está lleno de historias de aves. ¿Por cuál partimos?'],
    'origen': ['Vivo en mi refugio del Observatorio de Angostura, junto al embalse, en la región del Biobío. '
               'Estoy aquí para contarles a los visitantes sobre las aves.'],
}
