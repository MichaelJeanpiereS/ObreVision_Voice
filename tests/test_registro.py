"""Registro anónimo de turnos y monitoreo: se escribe una línea por turno, sin texto, y las alertas saltan."""
import _aislar  # noqa: F401  (runtime/ temporal: las pruebas no tocan el registro real)
import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'evaluacion'))
import registro  # noqa: E402
import monitoreo  # noqa: E402


class PruebaRegistro(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original = registro.RUNTIME
        registro.RUNTIME = Path(self.tmp.name)

    def tearDown(self):
        registro.RUNTIME = self.original
        self.tmp.cleanup()

    def test_una_linea_por_turno_sin_texto(self):
        registro.anotar_turno('voz', 'especie', 'generado', [6], 'alimentacion', ms_total=3200, ms_stt=800, motivo='ok')
        registro.anotar_turno('texto', 'sin_datos', 'abstencion', [], ms_total=5, motivo='fuera_alcance')
        lineas = (Path(self.tmp.name) / 'turnos.jsonl').read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(lineas), 2)
        fila = json.loads(lineas[0])
        self.assertEqual((fila['via'], fila['ruta'], fila['especies'], fila['ms_total']), ('voz', 'generado', [6], 3200))
        self.assertNotIn('pregunta', fila)
        self.assertNotIn('respuesta', fila)
        self.assertEqual(len(registro.leer()), 2)

    def test_resumen_y_alertas(self):
        for _ in range(8):
            registro.anotar_turno('voz', 'especie', 'generado', [6], 'habitat', ms_total=3000, motivo='ok')
        registro.anotar_turno('voz', 'especie', 'plantilla', [6], 'habitat', ms_total=12000, motivo='otra_especie')
        registro.anotar_turno('voz', 'sin_datos', 'abstencion', [7], 'nido', ms_total=50, motivo='sin_dato_tema')
        m = monitoreo.resumir(registro.leer())
        self.assertEqual(m['turnos'], 10)
        self.assertEqual(m['rechazo_modelo_pct'], 11.1)           # 1 de 9 textos de Qwen
        self.assertEqual(m['alucinacion_pct'], 11.1)
        self.assertEqual(m['temas_sin_datos'][0], {'especie': 7, 'campo': 'nido', 'veces': 1})
        self.assertTrue(any(a.startswith('alucinacion_pct') for a in m['alertas']))
        self.assertFalse(any(a.startswith('rechazo_modelo_pct') for a in m['alertas']))

    def test_latencia_por_voz_hasta_el_primer_audio(self):
        for i in range(10):
            registro.anotar_turno('voz', 'especie', 'generado', [6], 'habitat', ms_total=3000 + 100 * i, ms_stt=900,
                                  ms_tts=400, ms_primer_audio=4500 + 100 * i, motivo='ok')
        registro.anotar_turno('voz', 'especie', 'generado', [6], 'habitat', ms_total=8000, ms_stt=900,
                              ms_tts=400, ms_primer_audio=12000, motivo='ok')
        registro.anotar_turno('texto', 'especie', 'generado', [6], 'habitat', ms_total=2000, motivo='ok')
        m = monitoreo.resumir(registro.leer())
        self.assertEqual(m['turnos_voz_medidos'], 11)
        self.assertEqual(m['latencia_mediana_voz_ms'], 5000)
        self.assertEqual(m['latencia_mediana_texto_ms'], 2000)
        self.assertEqual(m['desglose_voz_ms']['whisper'], 900)
        self.assertEqual(m['desglose_voz_ms']['respuesta'], 2600)          # ms_total - ms_stt
        self.assertTrue(any(a.startswith('latencia_p95_voz_ms') for a in m['alertas']))

    def test_las_pruebas_no_escriben_en_el_runtime_real(self):
        import config
        self.assertNotEqual(config.RUNTIME.resolve(), (config.BASE / 'runtime').resolve())

    def test_desactivado(self):
        registro.CFG['registro_turnos'] = False
        try:
            self.assertIsNone(registro.anotar_turno('voz', 'especie', 'generado', [1]))
        finally:
            registro.CFG['registro_turnos'] = True
        self.assertFalse((Path(self.tmp.name) / 'turnos.jsonl').exists())


if __name__ == '__main__':
    unittest.main()
