"""El ciclo del agente: el modelo pide, el código decide si se ejecuta y le devuelve el resultado."""
import json

from .herramientas import ejecutar
from .reglas import AVISA, Hallazgo

MAXIMO_PASOS = 8


class NoSePudoValidar(Exception):
    pass


def revisar(modelo, diff, raiz, registrar):
    mensajes = [{"role": "user", "content": f"Revisa este cambio:\n\n<diff>\n{diff}\n</diff>"}]

    for paso in range(1, MAXIMO_PASOS + 1):
        respuesta = modelo.responder(mensajes)

        if respuesta.stop_reason == "end_turn":
            return leer_respuesta(respuesta)
        if respuesta.stop_reason != "tool_use":
            raise NoSePudoValidar(f"El modelo se detuvo: {respuesta.stop_reason}")

        resultados = []
        for bloque in respuesta.content:
            if bloque.type != "tool_use":
                continue
            resultado, hubo_error = ejecutar(raiz, bloque.name, bloque.input)
            registrar(paso, bloque.name, bloque.input, "rechazada" if hubo_error else "ok")
            resultados.append({"type": "tool_result", "tool_use_id": bloque.id,
                               "content": resultado, "is_error": hubo_error})

        mensajes.append({"role": "assistant", "content": respuesta.content})
        mensajes.append({"role": "user", "content": resultados})

    raise NoSePudoValidar(f"El agente no terminó en {MAXIMO_PASOS} pasos.")


def leer_respuesta(respuesta):
    """Todo lo que dice el modelo entra como AVISA: no puede bloquear ni aprobar."""
    try:
        texto = [b.text for b in respuesta.content if b.type == "text"][-1]
        return [
            Hallazgo("agente", AVISA, str(o["archivo"]), int(o["linea"]), str(o["mensaje"]))
            for o in json.loads(texto)["observaciones"]
        ]
    except (IndexError, KeyError, TypeError, ValueError) as error:
        raise NoSePudoValidar("La respuesta del modelo no tiene el formato esperado.") from error
