"""Uso: python -m revisor --diff cambios.diff"""
import argparse
import json
import sys
from pathlib import Path

from .agente import NoSePudoValidar, revisar
from .cambios import leer_diff
from .modelos import ModeloClaude, ModeloSimulado
from .reglas import BLOQUEA, aplicar_reglas

CODIGOS = {"APTO": 0, "APTO CON AVISOS": 0, "NO APTO": 1, "NO SE PUDO VALIDAR": 2}


def en_una_linea(texto):
    return " ".join(texto.replace("|", "\\|").split())


def escribir_informe(veredicto, hallazgos, modelo, motivo=""):
    lineas = [f"# Veredicto: {veredicto}", "", f"Modelo: {modelo}", ""]
    if motivo:
        lineas += [motivo, ""]
    if hallazgos:
        lineas += ["| Gravedad | Regla | Dónde | Qué pasa |", "|---|---|---|---|"]
        lineas += [
            f"| {h.gravedad} | {h.regla} | {en_una_linea(h.archivo)}:{h.linea} "
            f"| {en_una_linea(h.mensaje)} |"
            for h in hallazgos
        ]
        lineas.append("")
    lineas.append("La decisión final es de la persona que aprueba el merge request.")
    return "\n".join(lineas) + "\n"


def validar(diff, raiz, nombre_modelo, registrar):
    """Devuelve (veredicto, hallazgos, modelo usado, motivo)."""
    try:
        cambios = leer_diff(diff)
        if diff.strip() and not cambios and "deleted file mode" not in diff:
            raise NoSePudoValidar("No se reconoció ningún archivo de texto en el diff.")
        hallazgos = aplicar_reglas(cambios, raiz)
        usado = nombre_modelo
        if any(h.regla == "secreto" for h in hallazgos):
            usado = "no se llamó: hay una posible credencial en el cambio"
        elif cambios:
            modelo = ModeloClaude() if nombre_modelo == "claude" else ModeloSimulado(cambios)
            usado = modelo.nombre
            hallazgos += revisar(modelo, diff, raiz, registrar)
    except Exception as error:  # ante cualquier fallo no se aprueba
        return "NO SE PUDO VALIDAR", [], nombre_modelo, f"{type(error).__name__}: {error}"

    if any(h.gravedad == BLOQUEA for h in hallazgos):
        return "NO APTO", hallazgos, usado, ""
    return ("APTO CON AVISOS" if hallazgos else "APTO"), hallazgos, usado, ""


def main():
    opciones = argparse.ArgumentParser(prog="revisor", description=__doc__)
    opciones.add_argument("--diff", type=Path, required=True)
    opciones.add_argument("--raiz", type=Path, default=Path("."))
    opciones.add_argument("--modelo", choices=["simulado", "claude"], default="simulado")
    args = opciones.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    pasos = []

    def registrar(paso, herramienta, argumentos, estado):
        pasos.append({"paso": paso, "herramienta": herramienta,
                      "argumentos": argumentos, "estado": estado})
        print(f"[paso {paso}] {herramienta} {argumentos} -> {estado}")

    diff = args.diff.read_text(encoding="utf-8")
    veredicto, hallazgos, modelo, motivo = validar(diff, args.raiz, args.modelo, registrar)

    informe = escribir_informe(veredicto, hallazgos, modelo, motivo)
    Path("informe.md").write_text(informe, encoding="utf-8")
    Path("auditoria.jsonl").write_text(
        "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in pasos), encoding="utf-8")
    print("\n" + informe)
    return CODIGOS[veredicto]


if __name__ == "__main__":
    sys.exit(main())
