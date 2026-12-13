from dataclasses import dataclass, field
import random
import string
import uuid
from typing import Optional
from fastapi import WebSocket

from app.database import listar_personajes

ALFABETO_SALA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


@dataclass
class Jugador:
    id: str
    nombre: str
    ws: WebSocket
    puntos: int = 0


@dataclass
class Sala:
    codigo: str
    categoria: str = "Todas"
    estado: str = "lobby"  # lobby | jugando | terminado
    jugadores: list[Jugador] = field(default_factory=list)
    host_id: Optional[str] = None
    turno_idx: int = 0
    mazo: list[dict] = field(default_factory=list)
    usados: set[int] = field(default_factory=set)
    personaje_actual: Optional[dict] = None


class GestorSalas:
    def __init__(self) -> None:
        self.salas: dict[str, Sala] = {}

    def _generar_codigo(self) -> str:
        while True:
            codigo = "".join(random.choices(ALFABETO_SALA, k=4))
            if codigo not in self.salas:
                return codigo

    def crear_sala(self) -> Sala:
        codigo = self._generar_codigo()
        sala = Sala(codigo=codigo)
        self.salas[codigo] = sala
        return sala

    def obtener_sala(self, codigo: str) -> Optional[Sala]:
        return self.salas.get(codigo.upper().strip())

    def adivinador_actual(self, sala: Sala) -> Optional[Jugador]:
        if not sala.jugadores:
            return None
        return sala.jugadores[sala.turno_idx % len(sala.jugadores)]

    async def unir_jugador(self, sala: Sala, nombre: str, ws: WebSocket) -> Jugador:
        nombre_limpio = nombre.strip()[:24] or "Jugador"
        nombres_existentes = {j.nombre.lower() for j in sala.jugadores}
        base = nombre_limpio
        contador = 2
        while nombre_limpio.lower() in nombres_existentes:
            nombre_limpio = f"{base} {contador}"
            contador += 1

        jugador = Jugador(id=uuid.uuid4().hex[:8], nombre=nombre_limpio, ws=ws)
        sala.jugadores.append(jugador)
        if not sala.host_id:
            sala.host_id = jugador.id

        await self.difundir_estado(sala)
        return jugador

    async def quitar_jugador(self, sala: Sala, jugador_id: str) -> None:
        era_adivinador = (
            sala.estado == "jugando"
            and self.adivinador_actual(sala) is not None
            and self.adivinador_actual(sala).id == jugador_id
        )

        sala.jugadores = [j for j in sala.jugadores if j.id != jugador_id]

        if not sala.jugadores:
            self.salas.pop(sala.codigo, None)
            return

        if sala.host_id == jugador_id:
            sala.host_id = sala.jugadores[0].id

        if sala.estado == "jugando":
            if len(sala.jugadores) < 2:
                sala.estado = "lobby"
                sala.personaje_actual = None
                await self.difundir_estado(
                    sala, aviso="Se necesitan al menos 2 jugadores para continuar."
                )
                return
            if era_adivinador:
                sala.turno_idx = sala.turno_idx % len(sala.jugadores)

        await self.difundir_estado(sala)

    async def manejar_accion(self, sala: Sala, jugador: Jugador, data: dict) -> None:
        accion = data.get("accion")

        if accion == "cambiar_categoria" and jugador.id == sala.host_id and sala.estado == "lobby":
            sala.categoria = str(data.get("categoria", "Todas"))
            await self.difundir_estado(sala)

        elif accion == "iniciar" and jugador.id == sala.host_id:
            if len(sala.jugadores) < 2:
                await self._enviar_error(jugador, "Se necesitan al menos 2 jugadores en la sala.")
                return
            personajes = listar_personajes(sala.categoria)
            if not personajes:
                await self._enviar_error(jugador, "No hay personajes en esta categoría.")
                return

            random.shuffle(personajes)
            sala.mazo = personajes
            sala.usados = set()
            sala.turno_idx = 0
            for j in sala.jugadores:
                j.puntos = 0
            sala.estado = "jugando"
            sala.personaje_actual = sala.mazo.pop(0)
            await self.difundir_estado(sala)

        elif accion == "adivino" and sala.estado == "jugando":
            adivinador = self.adivinador_actual(sala)
            if not adivinador or jugador.id == adivinador.id:
                return
            adivinador.puntos += 1
            if sala.personaje_actual:
                sala.usados.add(sala.personaje_actual["id"])

            if not sala.mazo:
                sala.estado = "terminado"
                sala.personaje_actual = None
            else:
                sala.turno_idx = (sala.turno_idx + 1) % len(sala.jugadores)
                sala.personaje_actual = sala.mazo.pop(0)
            await self.difundir_estado(sala)

        elif accion == "saltar" and sala.estado == "jugando":
            adivinador = self.adivinador_actual(sala)
            if not adivinador or jugador.id == adivinador.id:
                return
            if sala.personaje_actual and sala.mazo:
                sala.mazo.append(sala.personaje_actual)
                sala.personaje_actual = sala.mazo.pop(0)
            await self.difundir_estado(sala)

        elif accion == "volver_lobby" and jugador.id == sala.host_id:
            sala.estado = "lobby"
            sala.personaje_actual = None
            await self.difundir_estado(sala)

    async def _enviar_error(self, jugador: Jugador, mensaje: str) -> None:
        try:
            await jugador.ws.send_json({"tipo": "error", "mensaje": mensaje})
        except Exception:
            pass

    async def difundir_estado(self, sala: Sala, aviso: Optional[str] = None) -> None:
        adivinador = self.adivinador_actual(sala)
        jugadores_info = [
            {
                "id": j.id,
                "nombre": j.nombre,
                "puntos": j.puntos,
                "es_host": j.id == sala.host_id,
            }
            for j in sala.jugadores
        ]

        restantes = len(sala.mazo) + (1 if sala.personaje_actual else 0)

        for j in list(sala.jugadores):
            es_tu_turno = (
                sala.estado == "jugando"
                and adivinador is not None
                and j.id == adivinador.id
            )
            payload = {
                "tipo": "estado",
                "codigo": sala.codigo,
                "estado": sala.estado,
                "categoria": sala.categoria,
                "tu_id": j.id,
                "eres_host": j.id == sala.host_id,
                "jugadores": jugadores_info,
                "adivinador": adivinador.nombre if adivinador else None,
                "es_tu_turno": es_tu_turno,
                "restantes": restantes,
                "aviso": aviso,
                # Nunca se envía el personaje al jugador en turno
                "personaje": None if es_tu_turno else sala.personaje_actual,
            }
            try:
                await j.ws.send_json(payload)
            except Exception:
                pass


gestor = GestorSalas()