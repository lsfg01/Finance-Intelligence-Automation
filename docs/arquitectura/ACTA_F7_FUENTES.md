# F7 · Evaluación offline del selector de noticias

La evaluación de Fuentes supera los dos umbrales del piloto en el bloque reservado. El cierre integral depende de F4B y de verificar en el navegador que el consumidor y el informe recuperan la bandeja que se veía al pulsar **Analizar cartera**. [Plan y registro](PLAN_CODEX_DEMO_FUENTES_Y_EVIDENCIA.md#registro-de-ejecución)

## Corpus y protocolo

El corpus contiene **48 publicaciones ficticias de redacción propia**, 16 de ajuste y 32 reservadas, distribuidas en seis ventanas semanales. Las republicaciones de un hecho permanecen juntas. Las etiquetas provisionales cubren todos los documentos, incluidos los descartados, y fijan hecho, relevancia, entidad, papel, vía de relación e imprescindibles. Queda pendiente el contraste ciego por el gestor. [Corpus etiquetado](../../tests/fixtures/news_evaluation_corpus.json)

Ambas variantes reciben la misma ingesta simulada con las preferencias de cada ventana. El comparador busca por ticker con límites de palabra y ordena por prioridad de fuente, fecha e identificador. La variante de reglas usa el selector de producción y valida el paquete de evidencia. La evaluación parte de la valoración de referencia con 20 SPY, 5 MSFT y 10 NVDA. Una ventana adicional excluye la posición directa en NVIDIA y conserva una composición simulada de SPY con peso desconocido.

## Resultados

| Bloque y variante | Precisión top 5 | Cobertura directa antes de K | Imprescindibles en el top | Aciertos en ventanas cortas | Ventanas vacías con falsas alarmas | p50 / p95 |
|---|---:|---:|---:|---:|---:|---:|
| Ajuste · Ticker | 5/10 | 5/10 | 0/2 | No evaluable | No evaluable | 0,019 / 0,023 ms |
| Ajuste · Reglas + NLP | 10/10 | 10/10 | 2/2 | No evaluable | No evaluable | 0,897 / 1,206 ms |
| Reserva · Ticker | 3/10 | 3/11 | 0/3 | 0/2 | 1/1 | 0,020 / 0,022 ms |
| Reserva · Reglas + NLP | **10/10** | **10/11** | **3/3** | **2/2** | **0/1** | 0,820 / 1,066 ms |

La precisión usa cinco plazas por ventana con al menos cinco hechos pertinentes. La cobertura directa cuenta hechos distintos desde el conjunto de candidatos anterior al corte. Las latencias se midieron en Windows AMD64 con Python 3.14.4 y 30 repeticiones por ventana tras una ejecución de calentamiento. Excluyen la ingesta compartida. La medición de reglas incluye construir y validar el paquete de evidencia en memoria. El resultado JSON conserva los numeradores, denominadores, métricas por ventana y errores agrupados por fuente y relación. [Resultados reproducibles](RESULTADOS_F7_FUENTES.json)

En la reserva hubo cuatro llamadas simuladas a cada canal de a16z, Citadel y Sequoia, y tres a Investing.com. Las dos variantes compartieron las 15 llamadas. Se registraron cero consultas a fuentes desactivadas, solicitudes externas, llamadas a modelos y consultas de precios. En el top de reglas hubo cero citas rotas, duplicados confirmados y cifras atribuidas a componentes de peso desconocido. Se comprobaron dos relaciones de composición con peso desconocido.

## Límite observado y decisión sobre IA

El selector omitió R07, un titular ficticio de Investing.com sobre la ampliación de una garantía de hardware de NVIDIA. La redacción impersonal y la entidad al final quedaron fuera de las reglas de sujeto y participante. Los umbrales se alcanzaron con la versión 1 del selector. Se conservaron las reglas y las etiquetas después de abrir el bloque reservado.

La demo mantiene la selección determinista. Este corpus y su etiquetado provisional sirven para comprobar el piloto offline. La materialidad del error para el gestor queda sin evaluar. Si la revisión ciega encuentra errores semánticos reiterados con fuentes y composiciones suficientes, otra variante se podrá medir con un nuevo bloque reservado y los mismos controles de trazabilidad.

## Reproducción y entrega

Pasaron 4 pruebas de evaluación, 157 en la suite offline y 4 en Chromium. La comprobación de teclado detectó que el evento de cierre del diálogo de importación podía desplazar el foco que el usuario acababa de mover al selector. Se corrigió y se reprodujo el caso en la prueba de navegador.

```powershell
python -m checks.news_evaluation --split ajuste
python -m checks.news_evaluation --split reserva
python -m pytest -q -s tests/test_news_evaluation.py
python -m pytest -q
python -m pytest -q checks/browser/test_sources_dashboard.py
```

El consumidor puede validar el paquete sellado de F4A con `EvidenceBundleV1.model_validate_json(...)` o con `read_evidence(...)`. El ejemplo conserva la identidad de selección, el orden y las citas verificadas. [Paquete S1](../ejemplos/evidence_bundle_v1_f4a_s1.json) · [Esquema del contrato](../ejemplos/evidence_bundle_v1.schema.json)
