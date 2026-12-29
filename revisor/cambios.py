"""Lee un diff de Git y devuelve las líneas agregadas de cada archivo."""
import re

CABECERA = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def leer_diff(diff):
    """Devuelve {archivo: [(número de línea, texto agregado), ...]}."""
    archivos = {}
    archivo = None
    viejas = nuevas = numero = 0

    for linea in diff.splitlines():
        if viejas > 0 or nuevas > 0:  # dentro de un bloque de cambios
            if linea.startswith("+"):
                if archivo:
                    archivos[archivo].append((numero, linea[1:]))
                numero += 1
                nuevas -= 1
            elif linea.startswith("-"):
                viejas -= 1
            elif not linea.startswith("\\"):
                numero += 1
                viejas -= 1
                nuevas -= 1
        elif linea.startswith("+++ "):
            ruta = linea[4:].split("\t")[0]
            archivo = None if ruta == "/dev/null" else ruta.removeprefix("b/")
            if archivo:
                archivos.setdefault(archivo, [])
        elif cabecera := CABECERA.match(linea):
            viejas = int(cabecera[1] or 1)
            numero = int(cabecera[2])
            nuevas = int(cabecera[3] or 1)
    return archivos
