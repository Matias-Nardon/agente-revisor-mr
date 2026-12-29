# Agente revisor de merge requests

Un agente que revisa los cambios de modelos SQL dentro del pipeline de CI/CD. Lee el diff, busca contexto en el repositorio y deja un informe. **No modifica ni aprueba nada: decide una persona.**

Es un proyecto personal de aprendizaje, con datos ficticios y hecho con ayuda de IA. No se usó en producción.

## Cómo funciona

```mermaid
flowchart LR
    A[Merge request] --> B[Runner]
    B --> C[Reglas en Python]
    C --> D[Agente]
    D <--> E[Herramientas de lectura]
    C --> F[Veredicto]
    D -->|solo avisos| F
    F --> G[Una persona decide]
```

1. El pipeline guarda en un archivo lo que cambió (`git diff`).
2. Las **reglas** comprueban lo que se puede verificar con exactitud.
3. El **agente** busca lo que una regla no ve. Pide leer archivos, mira el resultado y decide si necesita algo más, con un máximo de 8 pasos.
4. El job falla si una regla bloquea o si no se pudo validar.

| Veredicto | Código de salida | Pipeline |
|---|---|---|
| APTO / APTO CON AVISOS | 0 | Pasa |
| NO APTO | 1 | Falla |
| NO SE PUDO VALIDAR | 2 | Falla |

## Reglas

| Regla | Gravedad | Por qué |
|---|---|---|
| Posible credencial | Bloquea | Queda en el historial de Git aunque se borre después |
| `DROP`, `TRUNCATE` o `DELETE` sin `WHERE` | Bloquea | Puede borrar datos completos |
| Modelo incremental sin `unique_key` | Bloquea | Puede duplicar filas |
| Proceso que espera un evento que nadie publica | Bloquea | No arranca nunca y no da error: el dato queda viejo en silencio |
| `SELECT *` desde una fuente o modelo | Avisa | Un cambio en el origen se propaga sin control |
| Modelo sin documentar | Avisa | Nadie sabe qué contiene |

## Decisiones de diseño

- **El modelo avisa y las reglas bloquean.** Así, un modelo que se equivoca o al que engañan no puede aprobar un cambio peligroso ni frenar uno correcto.
- **Bloquea lo que daña datos o impide que un proceso funcione.** Lo que solo es mejorable, avisa.
- **Solo hay herramientas de lectura.** Es una lista cerrada, dentro del repositorio y para tres tipos de archivo.
- **Ante la duda, no pasa.** Si el modelo no responde o contesta en otro formato, el job falla.
- **Si aparece una posible credencial, el diff no se envía al modelo.**
- **Queda registro** de cada herramienta que pidió el agente, en `auditoria.jsonl`.

## Probarlo

Solo hace falta Python 3.10 o posterior:

```bash
python -m revisor --diff ejemplos/duplicados/cambios.diff --raiz ejemplos/duplicados
```

Hay cuatro casos en `ejemplos/`: `correcto`, `duplicados`, `evento_perdido` y `ataque`, que intenta dar órdenes al agente desde un comentario.

```bash
python -m unittest
```

### El modelo

Por defecto se usa un **modelo simulado**, que sigue un guion fijo. Sirve para ver el ciclo completo sin clave ni costo, pero no es una IA. Para usar Claude, con una credencial propia y costo por uso:

```bash
pip install "anthropic>=2.25,<3"
ant auth login   # o define ANTHROPIC_API_KEY. CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m revisor --diff ejemplos/correcto/cambios.diff --raiz ejemplos/correcto --modelo claude
```

## Pipelines

- **GitLab:** `.gitlab-ci.yml`. Se ejecuta en cada merge request y guarda el informe como artefacto. Para impedir la integración, activa *Pipelines must succeed*.
- **GitHub:** `.github/workflows/revisar.yml`. Hace lo mismo en cada pull request, con el modelo simulado.

## Límites

- Las reglas usan expresiones regulares, no un analizador de SQL: pueden fallar con código poco habitual.
- El revisor vive en el mismo repositorio que revisa, así que un cambio podría modificarlo. En un equipo real iría en un repositorio aparte.
- Falta medir la calidad del modelo real con casos de resultado conocido.
