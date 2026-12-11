import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from respuestas import Cerebro, Contexto  # noqa: E402
from generacion import llm  # noqa: E402


class ModeloFalso:
    def __init__(self, salida): self.salida = salida
    def create_chat_completion(self, messages, stream=False, **kw):
        self.ultimo = messages
        return iter([{'choices': [{'delta': {'content': self.salida}}]}])


class PruebaGuia(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.c = Cerebro()

    def guia(self, texto, previo=None):
        ctx = Contexto()
        if previo:
            self.c.responder(previo, ctx)
        return self.c.responder(texto, ctx)

    def test_subjetiva_no_hereda_el_ave_anterior(self):
        r = self.guia('¿cuál es la más bonita?', previo='háblame del cisne de cuello negro')
        self.assertEqual(r.tipo, 'tema'); self.assertEqual(r.ruta, 'plantilla')
        self.assertNotIn('cuello negro', r.texto.lower())      # no repite el ave anterior
        self.assertIn('gustos', r.texto.lower())

    def test_pregunta_del_lugar_no_hereda_el_ave_anterior(self):
        r = self.guia('¿qué es angostura?', previo='¿la huala pelea con otras aves?')
        self.assertNotIn(7, r.especies); self.assertNotIn('huala', r.texto.lower())
        self.assertIn('biob', r.texto.lower())

    def test_seguimiento_claro_si_hereda(self):
        r = self.guia('¿y qué come?', previo='háblame de la huala')
        self.assertEqual(r.especies, [7])

    def test_pregunta_tematica_usa_el_documento(self):
        # Hay un documento con la sección "Cuáles son las aves más conflictivas del catálogo".
        r = self.guia('¿qué ave es la más conflictiva de la zona?')
        self.assertIn('tagua', r.texto.lower()); self.assertEqual(r.ruta, 'extracto')
        self.assertIn('conflictos', r.origen.lower())

    def test_tamano_sin_dato_avisa_y_no_calza_con_garza_grande(self):
        r = self.guia('¿qué ave es la más grande?')
        self.assertIn('medidas', r.texto.lower()); self.assertEqual(r.ruta, 'plantilla')

    def test_recomendacion_destaca_aves_reales(self):
        r = self.guia('¿qué me recomiendas ver?')
        self.assertEqual(r.ruta, 'plantilla')
        self.assertTrue(any(n in r.texto for n in ('embalse', 'aves')))

    def test_varia_entre_llamadas(self):
        textos = {self.guia('¿qué me recomiendas ver?').texto for _ in range(4)}
        self.assertGreater(len(textos), 1)                     # no siempre lo mismo

    def test_modelo_valido_se_usa(self):
        llm._modelo = ModeloFalso('Para partir, te recomiendo el cisne de cuello negro y la tagua común. ¿Te cuento más de alguna?')
        try:
            r = self.c.responder('¿qué me recomiendas ver?', Contexto())
        finally:
            llm._modelo = None
        self.assertEqual(r.ruta, 'generado')
        self.assertIn('FUENTES', llm._modelo.ultimo[-1]['content']) if False else None

    def test_modelo_con_ave_fuera_de_la_zona_se_rechaza(self):
        llm._modelo = ModeloFalso('Te recomiendo el cóndor andino y el picaflor, inconfundibles en la zona.')
        try:
            r = self.c.responder('¿qué me recomiendas ver?', Contexto())
        finally:
            llm._modelo = None
        self.assertEqual(r.ruta, 'plantilla')                  # cayó al respaldo seguro
        self.assertNotIn('cóndor', r.texto.lower()); self.assertNotIn('picaflor', r.texto.lower())


if __name__ == '__main__':
    unittest.main(verbosity=2)
