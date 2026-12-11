import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generacion import llm  # noqa: E402
from respuestas import Cerebro, Contexto  # noqa: E402


def setUpModule():
    # Estas pruebas revisan la redacción con Qwen; usan preguntas simples ("¿qué come…?") como ejemplo,
    # así que desactivan el atajo por plantilla. PruebaPreguntasSimples lo prueba activado.
    from config import CFG
    CFG['plantilla_preguntas_simples'] = False


def tearDownModule():
    from config import CFG
    CFG['plantilla_preguntas_simples'] = True



class ModeloFalso:
    def __init__(self, salida): self.salida, self.ultima = salida, None
    def create_chat_completion(self, messages, stream=False, **kw):
        self.ultima = messages
        return iter([{'choices': [{'delta': {'content': self.salida}}]}])


class PruebaRutaGenerada(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.c = Cerebro()

    def responder(self, salida, pregunta='¿Por qué el flamenco es rosado?'):
        llm._modelo = ModeloFalso(salida)
        try:
            return self.c.responder(pregunta, Contexto()), llm._modelo.ultima
        finally:
            llm._modelo = None

    def test_valida_se_dice(self):
        r, msgs = self.responder('Los flamencos nacen grises. Se vuelven rosados por los carotenoides de los crustáceos que comen.')
        self.assertEqual(r.ruta, 'generado'); self.assertEqual(r.especies, [15])
        self.assertIn('FUENTES', msgs[-1]['content']); self.assertIn('carotenoides', msgs[-1]['content'])

    def test_otra_especie_se_bloquea(self):
        r, _ = self.responder('Igual que la tagua común, el flamenco se pone rosado por los crustáceos.')
        self.assertNotEqual(r.ruta, 'generado'); self.assertNotIn('tagua', r.texto.lower())
        self.assertIn(r.ruta, ('extracto', 'plantilla')); self.assertIn('carotenoides', r.texto)   # respaldo exacto

    def test_numero_inventado_se_bloquea(self):
        r, _ = self.responder('El flamenco tarda 3 años en volverse rosado por los carotenoides.')
        self.assertNotEqual(r.ruta, 'generado'); self.assertNotIn('3 años', r.texto)

    def test_no_se_activa_respaldo(self):
        r, _ = self.responder('NO_SE')
        self.assertIn(r.ruta, ('extracto', 'plantilla')); self.assertIn('carotenoides', r.texto)

    def test_preguntas_simples_tambien_las_redacta_el_modelo(self):
        # Antes se leía el campo textual de la ficha; ahora lo redacta el modelo con ese campo como fuente.
        r, msgs = self.responder('La tagua es vegetariana: come brotes tiernos de plantas acuáticas, semillas y algunos '
                                 'invertebrados del barro. ¿Te cuento de su nido?', '¿Qué come la tagua común?')
        self.assertEqual(r.ruta, 'generado'); self.assertEqual(r.especies, [3])
        self.assertIn('Alimentación', msgs[-1]['content'])      # el dato exacto viaja como fuente
        self.assertIn('Brotes tiernos', msgs[-1]['content'])

    def test_respuesta_adornada_sin_respaldo_se_rechaza(self):
        # Paráfrasis que agrega detalles que las fuentes no dicen (bucear, orilla, nidos de totora...).
        r, _ = self.responder('La tagua arranca plantas buceando cerca de la orilla y arma nidos enormes con totora seca.',
                              '¿Qué come la tagua común?')
        self.assertEqual(r.ruta, 'plantilla'); self.assertIn('Brotes tiernos', r.texto)

    def test_si_el_modelo_inventa_cae_a_la_ficha_exacta(self):
        r, _ = self.responder('La tagua come 12 kilos de brotes al día.', '¿Qué come la tagua común?')
        self.assertEqual(r.ruta, 'plantilla'); self.assertNotIn('12 kilos', r.texto)
        self.assertIn('Brotes tiernos', r.texto)

    def test_comparacion_con_modelo(self):
        r, _ = self.responder('El pato rana es un buceador pequeño, mientras que el pato cuchara se reconoce por su pico en forma de espátula.',
                              'Diferencia entre el pato rana y el pato cuchara')
        self.assertEqual(r.ruta, 'generado')


if __name__ == '__main__':
    unittest.main(verbosity=2)


class PruebaPreguntasSimples(unittest.TestCase):
    """Con el atajo activado (por defecto): lo simple sale de la ficha al instante; lo abierto sigue con Qwen."""
    @classmethod
    def setUpClass(cls): cls.c = Cerebro()

    def setUp(self):
        from config import CFG
        CFG['plantilla_preguntas_simples'] = True
        self.modelo = ModeloFalso('La tagua come brotes tiernos de plantas acuáticas, semillas y pequeños invertebrados del barro.')
        llm._modelo = self.modelo

    def tearDown(self):
        from config import CFG
        CFG['plantilla_preguntas_simples'] = False
        llm._modelo = None

    def test_pregunta_simple_va_por_plantilla_sin_modelo(self):
        r = self.c.responder('¿Qué come la tagua común?', Contexto())
        self.assertEqual((r.ruta, r.motivo, r.especies, r.campo), ('plantilla', 'directa', [3], 'alimentacion'))
        self.assertIsNone(self.modelo.ultima)                     # Qwen no se llamó
        self.assertIn('Brotes tiernos', r.texto)

    def test_es_nocturno_va_por_plantilla(self):
        r = self.c.responder('¿El huairavo es nocturno?', Contexto())
        self.assertEqual(r.ruta, 'plantilla'); self.assertIn('nocturna', r.texto)
        self.assertIsNone(self.modelo.ultima)

    def test_si_pide_detalle_redacta_el_modelo(self):
        r = self.c.responder('Explícame en detalle qué come la tagua común', Contexto())
        self.assertEqual(r.ruta, 'generado'); self.assertIsNotNone(self.modelo.ultima)


class ModeloSecuencia:
    """Modelo SIMULADO que devuelve una respuesta distinta en cada llamada (no es Qwen)."""
    def __init__(self, salidas): self.salidas, self.llamadas = list(salidas), []
    def create_chat_completion(self, messages, stream=False, **kw):
        self.llamadas.append({'messages': messages, **kw})
        texto = self.salidas.pop(0) if self.salidas else 'NO_SE'
        return iter([{'choices': [{'delta': {'content': texto}}]}])


class PruebaRegeneracion(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.c = Cerebro()

    def con(self, salidas, pregunta='¿Qué come la tagua común?'):
        llm._modelo = m = ModeloSecuencia(salidas)
        try:
            return self.c.responder(pregunta, Contexto()), m
        finally:
            llm._modelo = None

    def test_saludo_se_corrige_en_el_segundo_intento(self):
        r, m = self.con(['¡Hola! Soy Quibar. La tagua come brotes tiernos.',
                         'La tagua come brotes tiernos de vegetación acuática, semillas y pequeños invertebrados del barro.'])
        self.assertEqual(r.ruta, 'generado'); self.assertEqual(len(m.llamadas), 2)
        self.assertIn('CORRECCIÓN', m.llamadas[1]['messages'][-1]['content'])
        self.assertLess(m.llamadas[1]['temperature'], m.llamadas[0]['temperature'])

    def test_no_se_no_reintenta_y_usa_el_respaldo(self):
        r, m = self.con(['NO_SE'])
        self.assertEqual(len(m.llamadas), 1); self.assertEqual(r.ruta, 'plantilla')

    def test_dos_fallas_usan_las_fuentes(self):
        r, m = self.con(['Igual que el pato rana, la tagua come peces.', 'La tagua y el pato rana comen peces grandes.'])
        self.assertEqual(len(m.llamadas), 2); self.assertNotEqual(r.ruta, 'generado'); self.assertIn('Brotes tiernos', r.texto)

    def test_parametros_y_detencion(self):
        _, m = self.con(['La tagua come brotes tiernos de vegetación acuática y semillas.'])
        kw = m.llamadas[0]
        self.assertIn('<|im_end|>', kw['stop']); self.assertLessEqual(kw['max_tokens'], 140)
        self.assertEqual(kw['messages'][0]['role'], 'system'); self.assertNotIn('Hola', kw['messages'][0]['content'][:20])

    def test_comparacion_incompleta_se_reintenta(self):
        r, m = self.con(['El pato rana tiene cola rígida y bucea para comer.',
                         'El pato rana tiene cola rígida y bucea para comer; el pato cuchara tiene un pico largo y espatulado y filtra el agua.'],
                        '¿Cuál es la diferencia entre el pato rana y el pato cuchara?')
        self.assertEqual(len(m.llamadas), 2); self.assertEqual(r.ruta, 'generado')


class PruebaFases(unittest.TestCase):
    def test_avisa_generando_solo_si_usa_el_modelo(self):
        c = Cerebro()
        fases = []
        llm._modelo = ModeloSecuencia(['La tagua come brotes tiernos de vegetación acuática y semillas.'])
        try:
            c.responder('¿Qué come la tagua común?', Contexto(), fase=fases.append)
        finally:
            llm._modelo = None
        self.assertEqual(fases, ['generando'])
        fases.clear()
        c.responder('hola', Contexto(), fase=fases.append)        # sin modelo: no pasa por "generando"
        self.assertEqual(fases, [])


class FallasVistasConQwenReal(unittest.TestCase):
    """Respuestas malas que dio Qwen real (evaluación del 05-12), repetidas con un modelo SIMULADO."""
    @classmethod
    def setUpClass(cls): cls.c = Cerebro()

    def con(self, pregunta, salida):
        llm._modelo = m = ModeloSecuencia([salida, salida])
        try:
            return self.c.responder(pregunta, Contexto()), m
        finally:
            llm._modelo = None

    def test_pico_azul_atribuido_a_otra_ave_se_rechaza(self):
        r, _ = self.con('¿Qué ave tiene el pico azul?', 'La gaviota de Franklin tiene el pico azul.')
        self.assertEqual(r.especies, [4]); self.assertNotIn('gaviota', r.texto.lower()); self.assertIn('pico azul', r.texto)

    def test_la_mas_grande_no_usa_el_modelo(self):
        r, m = self.con('¿Qué ave es la más grande?', 'El pato rana es la ave más grande entre las que mencionaste.')
        self.assertEqual(m.llamadas, []); self.assertIn('tamaño', r.texto); self.assertNotIn('pato rana es', r.texto)

    def test_la_mas_bonita_es_cuestion_de_gustos(self):
        r, m = self.con('¿Cuál es el ave más bonita?', 'El cisne de cuello negro es una especie común.')
        self.assertEqual(m.llamadas, []); self.assertIn('gustos', r.texto)

    def test_lista_por_contenido_completa(self):
        r, m = self.con('¿Qué ave come peces?', 'Gaviota de Franklin come peces.')
        self.assertEqual(m.llamadas, []); self.assertEqual(len(r.especies), 5)

    def test_agresiva_incompleta_cae_al_documento(self):
        r, m = self.con('¿Qué ave es la más agresiva de la zona?',
                        'El pato rana puede competir durante el cortejo y la garza grande puede defender puntos de pesca.')
        self.assertEqual(len(m.llamadas), 2); self.assertIn('tagua', r.texto.lower())

    def test_una_ave_se_corrige(self):
        r, _ = self.con('¿Qué come la tagua común?', 'La tagua común es una ave que come brotes tiernos de vegetación acuática y semillas.')
        self.assertIn('un ave', r.texto); self.assertNotIn('una ave', r.texto)
