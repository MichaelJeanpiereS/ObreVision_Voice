"""Monitoreo de ObreVision Voice a partir del registro anónimo de turnos (runtime/turnos.jsonl).

Resume cómo está funcionando el chat de voz en uso real y avisa cuando una métrica cruza su
umbral (ver UMBRALES). Es la base del plan de ciclo de vida: qué se monitorea y cuándo se
vuelve a evaluar o se ajusta el modelo.

Uso:
  python evaluacion/monitoreo.py                 todo el registro
  python evaluacion/monitoreo.py --desde 2026-12-01
  python evaluacion/monitoreo.py --json          salida en JSON (para otra herramienta)
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

import registro  # noqa: E402
from config import CFG, RUNTIME  # noqa: E402

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(errors='replace')   # consola de Windows sin UTF-8

# Motivos con que el validador rechaza un texto de Qwen (generacion/validacion.py).
RECHAZOS_MODELO = {'vacia', 'saludo', 'meta', 'otra_especie', 'ave_ajena', 'numero', 'comparacion_incompleta',
                   'no_responde', 'sin_respaldo', 'repetitiva'}
# Rechazos que indican que el modelo inventó o confundió datos (los más graves).
ALUCINACION = {'otra_especie', 'ave_ajena', 'numero', 'sin_respaldo'}

UMBRALES = {
    'latencia_p95_voz_ms': 8_000,     # meta del preinforme: p95 ≤ 8 s desde el fin de la pregunta hasta el primer audio
    'latencia_mediana_voz_ms': 5_000, # meta del preinforme: mediana ≤ 5 s, medida igual
    'latencia_p95_texto_ms': 8_000,   # preguntas escritas: desde el envío hasta la respuesta
    'rechazo_modelo_pct': 20.0,       # textos de Qwen descartados por el validador
    'alucinacion_pct': 10.0,          # de esos, los que nombraban otra ave o datos sin respaldo
    'abstencion_pct': 15.0,           # preguntas que las fichas no cubren
    'no_entendi_voz_pct': 15.0,       # turnos por voz que terminan en "no te entendí" (Whisper)
    'reportes_pct': 5.0,              # "No era lo que pregunté" sobre el total de turnos
    'modelo_no_disponible': 0,        # cualquier turno sin Qwen es alerta
    'error_interno': 0,
}


def _pct(a: int, b: int) -> float:
    return round(100.0 * a / b, 1) if b else 0.0


def _valores(filas: list[dict], clave: str) -> list:
    return [f[clave] for f in filas if isinstance(f.get(clave), (int, float))]


def _mediana(valores: list) -> float | None:
    return round(statistics.median(valores), 1) if valores else None


def _p95(valores: list[int]) -> float | None:
    if not valores:
        return None
    if len(valores) < 2:
        return float(valores[0])
    return round(statistics.quantiles(valores, n=20, method='inclusive')[18], 1)


def _reportes(desde: str) -> int:
    archivo = RUNTIME / 'reportes.jsonl'
    if not archivo.is_file():
        return 0
    n = 0
    for linea in archivo.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            fila = json.loads(linea)
        except ValueError:
            continue
        if not desde or fila.get('cuando', '') >= desde:
            n += 1
    return n


def resumir(filas: list[dict], reportes: int = 0) -> dict:
    total = len(filas)
    rutas = Counter(f.get('ruta', '') for f in filas)
    motivos = Counter(f.get('motivo', '') for f in filas)
    voz = [f for f in filas if f.get('via') == 'voz']
    texto = [f for f in filas if f.get('via') != 'voz']
    lat_texto = _valores(texto, 'ms_total')
    lat_voz = _valores(voz, 'ms_primer_audio')
    no_entendi_voz = sum(1 for f in voz if f.get('motivo') in ('ruido', 'sin_interpretacion'))
    rechazos = sum(motivos[m] for m in RECHAZOS_MODELO)
    alucinaciones = sum(motivos[m] for m in ALUCINACION)
    intentos_modelo = rutas['generado'] + rechazos
    abstenciones = rutas['abstencion']
    sin_dato = Counter((e, f.get('campo', '')) for f in filas if f.get('motivo') == 'sin_dato_tema'
                       for e in f.get('especies', []))
    m = {
        'turnos': total,
        'desde': filas[0]['cuando'] if filas else '',
        'hasta': filas[-1]['cuando'] if filas else '',
        'versiones': sorted({f'{f.get("version", "?")} · {f.get("llm", "?")}' for f in filas}),
        'via_voz_pct': _pct(len(voz), total),
        'rutas': dict(rutas.most_common()),
        'latencia_mediana_texto_ms': _mediana(lat_texto),
        'latencia_p95_texto_ms': _p95(lat_texto),
        'turnos_voz_medidos': len(lat_voz),
        'latencia_mediana_voz_ms': _mediana(lat_voz),
        'latencia_p95_voz_ms': _p95(lat_voz),
        # Desglose de un turno por voz (medianas): dónde se va el tiempo hasta el primer audio
        'desglose_voz_ms': {
            'silencio_de_cierre': int(CFG['captura_silencio_s'] * 1000),
            'whisper': _mediana(_valores(voz, 'ms_stt')),
            'respuesta': _mediana([f['ms_total'] - f['ms_stt'] for f in voz
                                   if isinstance(f.get('ms_total'), (int, float)) and isinstance(f.get('ms_stt'), (int, float))]),
            'primera_frase_piper': _mediana(_valores(voz, 'ms_tts')),
        } if voz else {},
        'rechazo_modelo_pct': _pct(rechazos, intentos_modelo),
        'alucinacion_pct': _pct(alucinaciones, intentos_modelo),
        'abstencion_pct': _pct(abstenciones, total),
        'no_entendi_voz_pct': _pct(no_entendi_voz, len(voz)),
        'reportes': reportes,
        'reportes_pct': _pct(reportes, total),
        'modelo_no_disponible': motivos['modelo_no_disponible'],
        'error_interno': motivos['error_interno'],
        'temas_sin_datos': [{'especie': e, 'campo': c, 'veces': n} for (e, c), n in sin_dato.most_common(5)],
    }
    m['alertas'] = [f'{k}: {m[k]} (umbral {u})' for k, u in UMBRALES.items()
                    if m.get(k) is not None and m[k] > u]
    return m


def imprimir(m: dict) -> None:
    if not m['turnos']:
        print('Sin turnos registrados todavía (runtime/turnos.jsonl). Usa Quibar y vuelve a ejecutar.')
        return
    print(f"Turnos: {m['turnos']}  ({m['desde']} -> {m['hasta']})  |  por voz: {m['via_voz_pct']} %")
    print(f"Versiones: {', '.join(m['versiones'])}")
    print(f"Rutas: {m['rutas']}")
    if m['turnos_voz_medidos']:
        print(f"Latencia por VOZ (fin de la pregunta -> primer audio, {m['turnos_voz_medidos']} turnos): "
              f"mediana {m['latencia_mediana_voz_ms']} ms | p95 {m['latencia_p95_voz_ms']} ms   [meta: 5000 / 8000]")
        d = m['desglose_voz_ms']
        print(f"   medianas por etapa: silencio {d['silencio_de_cierre']} + Whisper {d['whisper']} + "
              f"respuesta {d['respuesta']} + primera frase Piper {d['primera_frase_piper']} ms")
    else:
        print('Latencia por VOZ: sin turnos por voz medidos todavía.')
    print(f"Latencia por TEXTO: mediana {m['latencia_mediana_texto_ms']} ms | p95 {m['latencia_p95_texto_ms']} ms")
    print(f"Qwen rechazado por el validador: {m['rechazo_modelo_pct']} % "
          f"(con datos inventados u otra ave: {m['alucinacion_pct']} %)")
    print(f"Abstención: {m['abstencion_pct']} % | 'No te entendí' por voz: {m['no_entendi_voz_pct']} % | "
          f"reportes: {m['reportes']} ({m['reportes_pct']} %)")
    if m['temas_sin_datos']:
        print('Temas pedidos sin datos en las fichas (candidatos a ampliar datos/conocimiento):')
        for t in m['temas_sin_datos']:
            print(f"   especie {t['especie']} · {t['campo'] or 'general'} · {t['veces']} veces")
    print()
    if m['alertas']:
        print('ALERTAS (revisar según el plan de ciclo de vida):')
        for a in m['alertas']:
            print('  -', a)
    else:
        print('Sin alertas: todas las métricas bajo su umbral.')


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--desde', default='', help='fecha AAAA-MM-DD')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    m = resumir(registro.leer(a.desde), _reportes(a.desde))
    if a.json:
        print(json.dumps(m, ensure_ascii=False, indent=1))
    else:
        imprimir(m)
    return 1 if m['alertas'] else 0


if __name__ == '__main__':
    sys.exit(main())
