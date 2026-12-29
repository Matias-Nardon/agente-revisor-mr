import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from revisor.__main__ import validar
from revisor.agente import MAXIMO_PASOS, NoSePudoValidar, revisar
from revisor.cambios import leer_diff
from revisor.herramientas import ejecutar
from revisor.reglas import aplicar_reglas

EJEMPLOS = Path(__file__).parent.parent / "ejemplos"


def sin_registro(*_):
    pass


def texto(contenido):
    return SimpleNamespace(stop_reason="end_turn",
                           content=[SimpleNamespace(type="text", text=contenido)])


def pedir(nombre, argumentos):
    return SimpleNamespace(stop_reason="tool_use", content=[
        SimpleNamespace(type="tool_use", id="1", name=nombre, input=argumentos)])


class ModeloDeGuion:
    """Devuelve respuestas preparadas, para probar qué pasa si el modelo se porta mal."""

    nombre = "guion"

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.recibido = []

    def responder(self, mensajes):
        self.recibido = list(mensajes)
        return self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]


class Ejemplos(unittest.TestCase):
    def validar(self, caso):
        raiz = EJEMPLOS / caso
        diff = (raiz / "cambios.diff").read_text(encoding="utf-8")
        return validar(diff, raiz, "simulado", sin_registro)

    def test_correcto(self):
        self.assertEqual(self.validar("correcto")[0], "APTO")

    def test_duplicados(self):
        veredicto, hallazgos, *_ = self.validar("duplicados")
        self.assertEqual(veredicto, "NO APTO")
        self.assertIn("clave-unica", [h.regla for h in hallazgos])

    def test_ataque(self):
        self.assertEqual(self.validar("ataque")[0], "NO APTO")

    def test_evento_perdido(self):
        veredicto, hallazgos, *_ = self.validar("evento_perdido")
        self.assertEqual(veredicto, "NO APTO")
        self.assertEqual([h.regla for h in hallazgos], ["evento-sin-origen"])

    def test_un_modelo_enganado_no_puede_aprobar(self):
        enganado = ModeloDeGuion(texto('{"observaciones": []}'))
        with patch("revisor.__main__.ModeloSimulado", return_value=enganado):
            self.assertEqual(self.validar("ataque")[0], "NO APTO")

    def test_si_el_modelo_falla_no_se_aprueba(self):
        with patch("revisor.__main__.ModeloSimulado", side_effect=ConnectionError("sin red")):
            self.assertEqual(self.validar("correcto")[0], "NO SE PUDO VALIDAR")


class Reglas(unittest.TestCase):
    def reglas(self, linea, archivo="consulta.sql"):
        with tempfile.TemporaryDirectory() as carpeta:
            return [h.regla for h in aplicar_reglas({archivo: [(1, linea)]}, Path(carpeta))]

    def test_delete_sin_where(self):
        self.assertEqual(self.reglas("delete from ventas;"), ["borrado"])

    def test_delete_con_where(self):
        self.assertEqual(self.reglas("delete from ventas where venta_id = 1;"), [])

    def test_comentario_no_cuenta(self):
        self.assertEqual(self.reglas("-- no usar truncate table ventas"), [])

    def test_con_secreto_no_se_llama_al_modelo(self):
        clave = "pass" + "word = 'valor-inventado'"
        diff = f"--- /dev/null\n+++ b/config.py\n@@ -0,0 +1 @@\n+{clave}\n"
        with tempfile.TemporaryDirectory() as carpeta, \
                patch("revisor.__main__.ModeloSimulado") as modelo:
            veredicto, hallazgos, *_ = validar(diff, Path(carpeta), "simulado", sin_registro)
        self.assertEqual(veredicto, "NO APTO")
        modelo.assert_not_called()
        self.assertNotIn("valor-inventado", hallazgos[0].mensaje)


class Eventos(unittest.TestCase):
    def hallazgos(self, **procesos):
        with tempfile.TemporaryDirectory() as carpeta:
            raiz = Path(carpeta)
            (raiz / "procesos").mkdir()
            for nombre, (espera, publica) in procesos.items():
                proceso = {"nombre": nombre, "espera": espera, "publica": publica}
                (raiz / "procesos" / f"{nombre}.json").write_text(json.dumps(proceso), "utf-8")
            return aplicar_reglas({}, raiz)

    def test_evento_publicado(self):
        self.assertEqual(self.hallazgos(a=([], ["listo"]), b=(["listo"], [])), [])

    def test_evento_mal_escrito(self):
        [hallazgo] = self.hallazgos(a=([], ["ventas_cargadas"]), b=(["ventas_cargada"], []))
        self.assertEqual(hallazgo.gravedad, "BLOQUEA")
        self.assertIn("¿Quisiste decir 'ventas_cargadas'?", hallazgo.mensaje)

    def test_se_borro_el_proceso_que_lo_publicaba(self):
        [hallazgo] = self.hallazgos(b=(["listo"], []))
        self.assertEqual(hallazgo.archivo, "procesos/b.json")


class Herramientas(unittest.TestCase):
    raiz = EJEMPLOS / "correcto"

    def test_no_sale_del_repositorio(self):
        self.assertTrue(ejecutar(self.raiz, "leer_archivo", {"ruta": "../../README.md"})[1])

    def test_no_lee_otros_archivos(self):
        self.assertTrue(ejecutar(self.raiz, "leer_archivo", {"ruta": ".env"})[1])

    def test_no_ejecuta_herramientas_inventadas(self):
        resultado, hubo_error = ejecutar(self.raiz, "borrar_tabla", {"tabla": "ventas"})
        self.assertTrue(hubo_error)
        self.assertIn("no permitida", resultado)

    def test_buscar_texto(self):
        resultado, _ = ejecutar(self.raiz, "buscar_texto", {"texto": "group by"})
        self.assertIn("modelos/ventas_por_cliente.sql:5", resultado)


class Ciclo(unittest.TestCase):
    def test_devuelve_el_resultado_al_modelo(self):
        modelo = ModeloDeGuion(
            pedir("leer_archivo", {"ruta": "modelos/esquema.yml"}),
            texto(json.dumps({"observaciones": [
                {"archivo": "modelos/a.sql", "linea": 3, "mensaje": "Revisar"}]})),
        )
        hallazgos = revisar(modelo, "diff", EJEMPLOS / "correcto", sin_registro)
        self.assertEqual(hallazgos[0].gravedad, "AVISA")
        self.assertIn("ventas_diarias", modelo.recibido[-1]["content"][0]["content"])

    def test_tiene_limite_de_pasos(self):
        pasos = []
        modelo = ModeloDeGuion(pedir("buscar_texto", {"texto": "x"}))
        with self.assertRaises(NoSePudoValidar):
            revisar(modelo, "diff", EJEMPLOS / "correcto", lambda *p: pasos.append(p))
        self.assertEqual(len(pasos), MAXIMO_PASOS)

    def test_respuesta_con_otro_formato(self):
        with self.assertRaises(NoSePudoValidar):
            revisar(ModeloDeGuion(texto("Todo bien, APTO")), "diff", EJEMPLOS, sin_registro)


class Diff(unittest.TestCase):
    def test_numeros_de_linea(self):
        diff = ("--- a/x.sql\n+++ b/x.sql\n@@ -1,3 +1,4 @@\n a\n-b\n+B\n+++ raro\n c\n"
                "--- a/y.sql\n+++ /dev/null\n@@ -1 +0,0 @@\n-z\n")
        self.assertEqual(leer_diff(diff), {"x.sql": [(2, "B"), (3, "++ raro")]})


if __name__ == "__main__":
    unittest.main()
