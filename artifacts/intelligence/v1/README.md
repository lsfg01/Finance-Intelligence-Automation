# Entrada a Inteligencia v1

Propuesta para revisión conjunta. El [esquema](input.schema.json) es autocontenido y el [ejemplo](input.example.json) usa exclusivamente datos ficticios. El formato describe el paquete que arma la aplicación antes de llamar a Inteligencia. Su adopción en la API y el worker se acordará después de la revisión.

## Qué entrega cada módulo

| Bloque | Lo prepara | Contenido |
|---|---|---|
| `contract_version`, `run_id`, `as_of`, `scope`, `data_classification` | Aplicación | Versión del paquete, identidad de ejecución y corte con zona horaria. El ámbito es la cartera o un emisor resuelto de una acción de la cartera. `SIMULATED` indica que los datos son ficticios. Para datos reales o combinados se usa `MIXED_REVIEW_REQUIRED`. |
| `view` | Cartera | `PortfolioAnalysisView` v1 con posiciones, identidad de instrumentos, valoración, precios, FX y composiciones disponibles. |
| `profile` | Aplicación | Versión y datos del perfil cuando proceda. Usa `null` si la ejecución carece de perfil. |
| `indicator_batches` | Ingesta de fundamentales | Un `IndicatorBatch` provisional por emisor objetivo. Incluye observaciones, comparables declarados, fuentes y corte propio. Usa `[]` si la ingesta carece de lotes para la ejecución. |
| `news_evidence` | Fuentes | `EvidenceBundleV1` sellado para la misma cartera y valoración. Usa `null` si la aplicación carece de una selección; si hay una selección sellada vacía, entrega su objeto con `documents: []` y `cards: []`. |
| `macro_context` | Ingesta macro, pendiente de asignar | Región, periodo y series con universo, definición, unidad, fuente y observaciones. Usa `null` cuando falte el bloque. |
| `requested_macro_checks` | Aplicación | Hipótesis a evaluar. Admite `credit_expansion`, `deleveraging` y `rate_multiple_compression`. Una lista vacía indica que la ejecución carece de un encargo macro. |

## Datos que puede entregar la ingesta

- **Fundamentales.** Cada observación identifica empresa, indicador, valor, unidad, periodo, fecha del dato, fuente, publicación y captura. El esquema conserva los nombres del lote provisional. Los importes, ratios y porcentajes viajan como cadenas decimales. Un valor ausente usa `value: null` y `missing_reason`. Los comparables se declaran con sus IDs y se envían como observaciones del mismo lote.
- **Series macro.** Cada serie tiene un `series_id` estable y una definición que explica el universo, la unidad y la escala. Por ejemplo, `percent` usa escala 0–100 y `index` declara su base. Para `currency` o `currency_per_share` se informa el código de divisa y la definición aclara la escala. `company_id` es nulo en series agregadas. Una observación identifica la versión del dato con `observation_id`, el periodo con `period_end`, la publicación con `available_at` y la captura o comprobación de ausencia con `retrieved_at`.
- **Evidencia.** Conserva versiones documentales y referencias a los fragmentos. Para contrastar la aportación de cada documento, el consumidor usa el origen, el tipo de campo y el permiso de cita que ya registra la bandeja.

## Reglas al ensamblar el paquete

1. Fija los snapshots al corte `as_of`. Comprueba que fechas de cálculo, sellado, publicación y captura queden dentro del corte aplicable. Dentro de cada serie macro, ordena los periodos de menor a mayor y entrega una versión por periodo que ya estuviera disponible al corte. Identifica cada observación de forma única dentro del paquete.
2. Cruza IDs y versiones. Comprueba que los lotes correspondan a emisores directos del ámbito solicitado y que cada empresa objetivo tenga como máximo un lote. La bandeja debe corresponder a la misma cartera, versión, valoración y posiciones de la vista. Comprueba también las referencias a documentos, posiciones, precios y FX con los validadores de los bloques existentes.
3. Conserva los nulos y la procedencia. Una cartera parcialmente valorada mantiene `valuation.total_value: null` y su importe conocido en `valuation.known_value`. Una revisión macro se puede solicitar con datos incompletos para que Inteligencia pueda indicar qué le falta. Las series y los comunicados aportan observaciones; las relaciones causales se evalúan en Inteligencia.

JSON Schema comprueba la estructura y las reglas locales. Las comprobaciones que cruzan bloques, comparan fechas y resuelven referencias corresponden al ensamblador.

## Qué contiene el ejemplo

Analiza a Promotora Vega, una empresa ficticia en una cartera con dos posiciones y precio disponible para una. Incluye los 20 indicadores objetivo y tres observaciones comparables de margen bruto, un comunicado citable y 15 series con tres trimestres. La prima de riesgo del último trimestre y el crecimiento de las acciones diluidas llevan motivo de ausencia. Las series muestran una expansión seguida de una contracción y permiten pedir las tres revisiones en una sola entrada.
