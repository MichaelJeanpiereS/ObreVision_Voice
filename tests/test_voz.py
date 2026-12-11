"""El tono de Quibar: sube la frecuencia sin cambiar la duración final ni agregar modelos."""
import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import io, math, struct, sys, unittest, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np  # noqa: E402
from tts.motor import subir_tono  # noqa: E402


def wav_seno(freq, seg=1.0, tasa=22050):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(tasa)
        w.writeframes(b''.join(struct.pack('<h', int(12000 * math.sin(2 * math.pi * freq * i / tasa)))
                               for i in range(int(seg * tasa))))
    return buf.getvalue()


def analizar(datos):
    with wave.open(io.BytesIO(datos)) as w:
        tasa = w.getframerate(); x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float)
    espectro = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return np.fft.rfftfreq(len(x), 1 / tasa)[espectro.argmax()], len(x) / tasa, tasa


class PruebaTono(unittest.TestCase):
    def test_sube_la_frecuencia(self):
        f, dur, tasa = analizar(subir_tono(wav_seno(200), 1.14))
        self.assertAlmostEqual(f, 228, delta=4); self.assertEqual(tasa, 22050)
        self.assertAlmostEqual(dur, 1 / 1.14, delta=0.02)

    def test_factor_uno_no_toca_nada(self):
        datos = wav_seno(200)
        self.assertIs(subir_tono(datos, 1.0), datos)

    def test_sin_alias_en_agudos(self):
        # Un tono cerca del límite no debe "rebotar" como ruido grave tras subirlo.
        f, _, _ = analizar(subir_tono(wav_seno(300) , 1.18))
        self.assertGreater(f, 300)


if __name__ == '__main__':
    unittest.main(verbosity=2)
