"""Lo único que el agente puede hacer: leer y buscar. No hay herramientas de escritura."""
from pathlib import Path

EXTENSIONES = {".sql", ".yml", ".md"}
MAXIMO = 50_000

DEFINICIONES = [
    {
        "name": "leer_archivo",
        "description": "Devuelve el contenido de un archivo .sql, .yml o .md del repositorio.",
        "input_schema": {
            "type": "object",
            "properties": {"ruta": {"type": "string", "description": "Ruta relativa"}},
            "required": ["ruta"],
            "additionalProperties": False,
        },
    },
    {
        "name": "buscar_texto",
        "description": "Busca un texto en modelos/ y devuelve archivo, línea y contenido.",
        "input_schema": {
            "type": "object",
            "properties": {"texto": {"type": "string"}},
            "required": ["texto"],
            "additionalProperties": False,
        },
    },
]


def leer_archivo(raiz: Path, ruta: str) -> str:
    raiz = raiz.resolve()
    destino = (raiz / ruta).resolve()
    if not destino.is_relative_to(raiz) or destino.suffix not in EXTENSIONES:
        raise PermissionError("Solo se leen archivos .sql, .yml y .md del repositorio.")
    contenido = destino.read_text(encoding="utf-8")
    if len(contenido) > MAXIMO:
        raise ValueError("Archivo demasiado grande.")
    return contenido


def buscar_texto(raiz: Path, texto: str) -> str:
    if not texto.strip():
        raise ValueError("Indica qué texto buscar.")
    encontrados = []
    for ruta in sorted((raiz / "modelos").rglob("*")):
        if ruta.suffix not in EXTENSIONES:
            continue
        for numero, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
            if texto.lower() in linea.lower():
                encontrados.append(f"{ruta.relative_to(raiz).as_posix()}:{numero}: {linea.strip()}")
    return "\n".join(encontrados[:50]) or "Sin resultados."


PERMITIDAS = {"leer_archivo": leer_archivo, "buscar_texto": buscar_texto}


def ejecutar(raiz: Path, nombre: str, argumentos: dict) -> tuple[str, bool]:
    """Devuelve (resultado, hubo_error). Lo que no está en PERMITIDAS no se ejecuta."""
    if nombre not in PERMITIDAS:
        return f"Herramienta no permitida: {nombre}", True
    try:
        return PERMITIDAS[nombre](raiz, **argumentos), False
    except (OSError, ValueError, TypeError) as error:
        return f"{type(error).__name__}: {error}", True
