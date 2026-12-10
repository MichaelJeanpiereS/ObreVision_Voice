"""Memoria estructurada de una conversación (dura la sesión del visitante).

No depende del historial de texto que se le manda al modelo: guarda el estado explícito de la
conversación para que "¿y qué come?", "muéstrame otra", "vuelve a la anterior" o "sí" tengan
sentido. Los saludos, agradecimientos y otras frases sociales NO la modifican.
"""
from __future__ import annotations

from dataclasses import dataclass, field

MAX_TURNOS = 6


@dataclass
class Memoria:
    especie_actual: int | None = None
    especie_anterior: int | None = None
    mencionadas: list[int] = field(default_factory=list)       # en orden de aparición
    aleatorias: list[int] = field(default_factory=list)        # presentadas por "un ave al azar" / "otra"
    especie_visible: int | None = None                          # ficha (foto) que el visitante ya está viendo
    tema_actual: str = ''
    temas_por_especie: dict[int, set] = field(default_factory=dict)
    ultima_intencion: str = ''
    ultima_pregunta: str = ''
    ultima: object | None = None                                # última Respuesta de Quibar
    pendiente: list[int] = field(default_factory=list)          # aves candidatas de una aclaración
    campo_pendiente: str = ''                                   # tema que quedó esperando "¿de qué ave?"
    oferta: dict | None = None                                  # lo que Quibar ofreció y espera un "sí"/"no"
    turnos: list[dict] = field(default_factory=list)            # resumen breve de los últimos turnos
    frases_usadas: list[str] = field(default_factory=list)      # para no repetir muletillas

    # ---------------------------------------------------------------- especies
    def presentar(self, id_: int) -> None:
        """Pasa a hablar de 'id_'. La que estaba antes queda como 'anterior'."""
        if id_ != self.especie_actual:
            if self.especie_actual is not None:
                self.especie_anterior = self.especie_actual
            self.especie_actual = id_
        if id_ in self.mencionadas:
            self.mencionadas.remove(id_)
        self.mencionadas.append(id_)

    def volver(self) -> int | None:
        """'Vuelve a la anterior': intercambia actual y anterior."""
        if self.especie_anterior is None:
            return None
        self.especie_actual, self.especie_anterior = self.especie_anterior, self.especie_actual
        self.tema_actual = ''
        return self.especie_actual

    def anotar_tema(self, id_: int | None, tema: str) -> None:
        if tema:
            self.tema_actual = tema
            if id_ is not None:
                self.temas_por_especie.setdefault(id_, set()).add(tema)

    def temas_dichos(self, id_: int) -> set:
        return set(self.temas_por_especie.get(id_, set()))

    # ---------------------------------------------------------------- turnos
    def registrar(self, pregunta: str, intencion: str, r, social: bool) -> None:
        self.ultima_intencion = intencion
        if getattr(r, 'oferta', None):
            self.oferta = r.oferta                  # "¿te cuento de ella?" también vale en respuestas sociales
        if social:
            return                                  # "gracias", "hola"...: no cambian el hilo
        self.ultima_pregunta = pregunta
        self.ultima = r
        self.oferta = getattr(r, 'oferta', None)
        self.ultima_respuesta = r.texto
        self.turnos.append({'pregunta': pregunta, 'respuesta': r.texto, 'especies': list(r.especies),
                            'campo': getattr(r, 'campo', '')})
        self.turnos = self.turnos[-MAX_TURNOS:]

    def resumen(self, nombre) -> str:
        """Una línea de contexto para el modelo (no el historial completo)."""
        partes = []
        if self.especie_actual is not None:
            partes.append(f'se está hablando de {nombre(self.especie_actual)}')
        if self.tema_actual:
            partes.append(f'último tema: {self.tema_actual}')
        if self.ultima_pregunta:
            partes.append(f'pregunta anterior: "{self.ultima_pregunta[:80]}"')
        return '; '.join(partes) or 'inicio de la conversación'

    def frase(self, opciones: list[str], semilla: int = 0) -> str:
        """Elige una frase de 'opciones' evitando las usadas recientemente (muletillas variadas)."""
        libres = [o for o in opciones if o not in self.frases_usadas[-4:]] or opciones
        elegida = libres[(len(self.turnos) + semilla) % len(libres)]
        self.frases_usadas = (self.frases_usadas + [elegida])[-8:]
        return elegida

    # ---------------------------------------------------------------- compatibilidad
    def especie_reciente(self) -> list[int]:
        return [self.especie_actual] if self.especie_actual is not None else []

    def campos_dichos(self, id_: int) -> set:
        return {t['campo'] for t in self.turnos if id_ in t['especies'] and t['campo']}

    def agregar(self, pregunta: str, r) -> None:
        self.registrar(pregunta, getattr(r, 'motivo', ''), r, social=False)


Contexto = Memoria
