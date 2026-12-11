import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import array, math, sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audio import captura, token as tok  # noqa: E402


def bloque(amplitud):
    return array.array('h', [int(amplitud * math.sin(i / 3)) for i in range(captura.BLOQUE)]).tobytes()


def fuente(secuencia):
    def gen():
        for amp, n in secuencia:
            for _ in range(n):
                time.sleep(0.03); yield bloque(amp)
    return lambda: (gen(), lambda: None)


class PruebaCaptura(unittest.TestCase):
    def setUp(self):
        self.original = captura._fuente
        self.t = tok.tomar('asistente')['token']

    def tearDown(self):
        captura._fuente = self.original; tok.soltar(self.t)

    def test_cierra_por_silencio_final(self):
        captura._fuente = fuente([(50, 15), (6000, 30), (50, 60), (6000, 50)])   # ruido, voz 0,9 s, silencio, más voz
        c = captura.escuchar(self.t, max_s=7, silencio_s=0.6, sin_habla_s=3)
        self.assertTrue(c.hubo_habla)
        self.assertLess(c.duracion_s, 2.0)            # no incluyó la segunda voz

    def test_sin_habla(self):
        captura._fuente = fuente([(50, 200)])
        c = captura.escuchar(self.t, max_s=7, silencio_s=0.6, sin_habla_s=1.0)
        self.assertFalse(c.hubo_habla); self.assertEqual(c.pcm, b'')

    def test_token_ajeno_rechazado(self):
        with self.assertRaises(captura.MicOcupado):
            captura.escuchar('otro-token')


class PruebaToken(unittest.TestCase):
    def test_precedencia(self):
        a = tok.tomar('asistente')['token']
        with self.assertRaises(tok.Ocupado):
            tok.tomar('panel')
        d = tok.tomar('determinista')['token']           # el modo accesible actual expropia
        self.assertFalse(tok.valido(a))
        with self.assertRaises(tok.Ocupado):
            tok.tomar('asistente')
        tok.soltar(d)
        self.assertIsNone(tok.estado()['dueno_actual'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
