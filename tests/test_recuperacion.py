"""Que de un md largo salgan SOLO los trozos que calzan con la pregunta, no el documento entero."""
import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recuperacion import documentos  # noqa: E402
from recuperacion.fichas import Fichas  # noqa: E402

# Contenido inventado SOLO para la prueba (no se publica ni se usa como conocimiento real).
MIGRACION = """---
titulo: Migraciones en el embalse de Angostura
---
# Migraciones

## Qué es la migración
Texto de prueba. La migración es el viaje que hacen algunas aves entre la zona de cría y la de invernada.
Se repite cada año y depende del alimento disponible.

## Cisne de cuello negro
Texto de prueba. El cisne de cuello negro se desplaza una vez al año, entre marzo y abril, cuando bajan
las temperaturas. No cruza la cordillera: solo se mueve entre humedales cercanos.

## Gaviota de Franklin
Texto de prueba. La gaviota de Franklin es la viajera más larga del grupo: llega desde Norteamérica
cada primavera y vuelve al terminar el verano.

## Aves residentes
Texto de prueba. La tagua común y la huala no migran: se quedan todo el año en el embalse.
"""
CURIOSIDADES = """---
titulo: Curiosidades de las aves del embalse
---
## Picos y plumas
Texto de prueba. El pato cuchara usa su pico como colador. La lechuza blanca vuela sin hacer ruido.

## Nidos
Texto de prueba. La huala construye nidos flotantes anclados a la vegetación.
"""


class PruebaRecuperacion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        raiz = Path(self.tmp.name)
        documentos.RAIZ = raiz
        (raiz / 'general').mkdir(parents=True)
        (raiz / 'general' / 'migracion.md').write_text(MIGRACION, encoding='utf-8')
        (raiz / 'general' / 'curiosidades.md').write_text(CURIOSIDADES, encoding='utf-8')
        self.c = documentos.Conocimiento(Fichas())

    def tearDown(self):
        self.tmp.cleanup()

    def test_corta_por_secciones(self):
        secs = {p.seccion for p in self.c.pasajes if p.origen.startswith('documento:')}
        self.assertIn('Cisne de cuello negro', secs)
        self.assertIn('Aves residentes', secs)
        # Ningún trozo mezcla dos secciones del mismo archivo.
        for p in self.c.pasajes:
            if p.seccion == 'Cisne de cuello negro':
                self.assertNotIn('Norteamérica', p.texto)

    def test_detecta_las_aves_que_nombra_cada_trozo(self):
        porseccion = {p.seccion: p for p in self.c.pasajes if p.origen.startswith('documento:')}
        self.assertTrue(porseccion['Cisne de cuello negro'].menciona)
        residentes = porseccion['Aves residentes'].menciona
        self.assertGreaterEqual(len(residentes), 2)        # tagua y huala

    def test_entrega_el_trozo_pedido_y_no_el_md_completo(self):
        esp = [p.menciona[0] for p in self.c.pasajes if p.seccion == 'Cisne de cuello negro'][:1]
        res = self.c.buscar('¿cada cuánto migra el cisne de cuello negro?', esp, k=3, presupuesto=1800)
        texto = ' '.join(p.texto for _, _, p in res)
        self.assertIn('marzo', texto)                      # el trozo correcto
        self.assertNotIn('Norteamérica', texto)            # no arrastra la sección de la gaviota
        self.assertLess(len(texto), 1800)

    def test_documento_tematico_sin_ave_nombrada(self):
        res = self.c.buscar('¿cuáles son las aves que más migran?', None, k=3)
        self.assertTrue(res)
        self.assertIn('migra', ' '.join(p.texto for _, _, p in res).lower())

    def test_presupuesto_limita_lo_que_ve_el_modelo(self):
        res = self.c.buscar('migración de las aves del embalse', None, k=10, presupuesto=400)
        self.assertLessEqual(sum(len(p.texto) for _, _, p in res), 400 + 400)
        self.assertGreaterEqual(len(res), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
