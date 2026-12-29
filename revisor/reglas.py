"""Controles exactos. Son los únicos que pueden bloquear un cambio."""
import difflib
import json
import re
from dataclasses import dataclass

BLOQUEA = "BLOQUEA"
AVISA = "AVISA"


@dataclass
class Hallazgo:
    regla: str
    gravedad: str
    archivo: str
    linea: int
    mensaje: str


SECRETO = re.compile(
    r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|(password|passwd|secret|token|api_key)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]",
    re.IGNORECASE,
)
DESTRUCTIVO = re.compile(r"\b(drop\s+(table|schema|database)|truncate)\b", re.IGNORECASE)
BORRADO = re.compile(r"\bdelete\s+from\b[^;]*", re.IGNORECASE)
INCREMENTAL = re.compile(r"materialized\s*=\s*['\"]incremental['\"]", re.IGNORECASE)
CLAVE_UNICA = re.compile(r"\bunique_key\s*=", re.IGNORECASE)
SELECT_TODO = re.compile(r"\bselect\s+\*\s+from\s+\{\{", re.IGNORECASE)


def sin_comentarios(sql):
    """Quita los comentarios sin cambiar la cantidad de líneas."""
    sql = re.sub(r"/\*.*?\*/", lambda c: "\n" * c[0].count("\n"), sql, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", "", sql)


def es_modelo(archivo):
    return archivo.startswith("modelos/") and archivo.endswith(".sql")


def buscar_secretos(archivo, lineas):
    # El mensaje no repite el valor: el informe lo puede leer mucha gente.
    return [
        Hallazgo("secreto", BLOQUEA, archivo, n, "Parece una credencial. Quítala y rótala.")
        for n, texto in lineas
        if SECRETO.search(texto)
    ]


def buscar_borrados(archivo, lineas):
    if not archivo.endswith(".sql") or not lineas:
        return []
    sql = sin_comentarios("\n".join(texto for _, texto in lineas))
    posiciones = [c.start() for c in DESTRUCTIVO.finditer(sql)]
    posiciones += [
        c.start() for c in BORRADO.finditer(sql) if not re.search(r"\bwhere\b", c[0], re.I)
    ]
    return [
        Hallazgo("borrado", BLOQUEA, archivo, lineas[sql[:p].count("\n")][0],
                 "Sentencia que puede borrar datos completos.")
        for p in sorted(posiciones)
    ]


def revisar_modelo(archivo, contenido, documentacion):
    sql = sin_comentarios(contenido)
    hallazgos = []

    if (incremental := INCREMENTAL.search(sql)) and not CLAVE_UNICA.search(sql):
        linea = sql[: incremental.start()].count("\n") + 1
        hallazgos.append(Hallazgo("clave-unica", BLOQUEA, archivo, linea,
                                  "Modelo incremental sin unique_key: puede duplicar filas."))
    if todo := SELECT_TODO.search(sql):
        linea = sql[: todo.start()].count("\n") + 1
        hallazgos.append(Hallazgo("select-todo", AVISA, archivo, linea,
                                  "Enumera las columnas en lugar de usar SELECT *."))
    nombre = archivo.rsplit("/", 1)[-1].removesuffix(".sql")
    if not re.search(rf"^\s*-\s*name:\s*{re.escape(nombre)}\s*$", documentacion, re.MULTILINE):
        hallazgos.append(Hallazgo("documentacion", AVISA, archivo, 1,
                                  "El modelo no está descrito en ningún .yml de modelos/."))
    return hallazgos


def buscar_eventos_sin_origen(raiz):
    """Un proceso que espera un evento que nadie publica no arranca nunca, y no da error."""
    procesos = {
        ruta: json.loads(ruta.read_text(encoding="utf-8"))
        for ruta in sorted((raiz / "procesos").glob("*.json"))
    }
    publicados = {evento for proceso in procesos.values() for evento in proceso["publica"]}
    hallazgos = []
    for ruta, proceso in procesos.items():
        for evento in proceso["espera"]:
            if evento in publicados:
                continue
            lineas = ruta.read_text(encoding="utf-8").splitlines()
            numero = next((n for n, texto in enumerate(lineas, 1) if f'"{evento}"' in texto), 1)
            mensaje = f"Espera el evento '{evento}', que ningún proceso publica: no arrancará nunca."
            if parecido := difflib.get_close_matches(evento, sorted(publicados), n=1):
                mensaje += f" ¿Quisiste decir '{parecido[0]}'?"
            hallazgos.append(Hallazgo("evento-sin-origen", BLOQUEA,
                                      ruta.relative_to(raiz).as_posix(), numero, mensaje))
    return hallazgos


def aplicar_reglas(cambios, raiz):
    documentacion = "\n".join(
        ruta.read_text(encoding="utf-8") for ruta in sorted((raiz / "modelos").rglob("*.yml"))
    )
    # Se revisan todos los procesos: borrar el que publica un evento rompe a los que lo esperan.
    hallazgos = buscar_eventos_sin_origen(raiz)
    for archivo, lineas in cambios.items():
        hallazgos += buscar_secretos(archivo, lineas)
        hallazgos += buscar_borrados(archivo, lineas)
        if es_modelo(archivo):
            contenido = (raiz / archivo).read_text(encoding="utf-8")
            hallazgos += revisar_modelo(archivo, contenido, documentacion)
    return hallazgos
