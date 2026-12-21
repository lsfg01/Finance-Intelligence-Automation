# Fundamentales de emisores · Plan y definiciones

Para cada acción de la cartera, el worker calcula los 20 indicadores que declara el [contrato de entrada a Inteligencia v1](../../artifacts/intelligence/v1/README.md). Usa fuentes gratuitas y aritmética `Decimal`. No interviene ningún modelo de IA. Los fondos y los ETF quedan fuera de este MVP.

Versión de las definiciones: `fundamentals-1`. Un cambio en una fórmula, en el orden de los conceptos o en una regla de selección exige una versión nueva.

## Criterio de cierre

Aceptado el 21 de diciembre de 2026: para cada acción cuyo emisor se identifica, se evalúan siempre los 20 indicadores. Cada uno lleva un valor trazable o el motivo de su ausencia. Si no hay un dato gratuito fiable, el indicador queda sin valor.

## Recorrido

1. **Identidad.** El ISIN se valida con su dígito de control. OpenFIGI devuelve la clase de acción y el símbolo en EE. UU. El directorio de la SEC da el CIK de ese símbolo, y el registro del emisor debe confirmarlo. Si no hay CIK, GLEIF da el LEI del ISIN. Una coincidencia múltiple se rechaza.
2. **Captura.** Cada respuesta se guarda comprimida por su huella SHA-256 y se reutiliza durante 24 horas.
3. **Cuentas.** Se elige el último ejercicio anual disponible al corte. Todas las magnitudes, también las del año anterior, salen de una sola presentación. Unas cuentas con más de 18 meses desde el cierre se rechazan.
4. **Cálculo.** Las 20 fórmulas se aplican sobre las capturas. Los ratios se redondean a seis decimales y los importes a dos, al par.
5. **Informe.** El worker añade `result.fundamentals` al informe de **Analizar cartera**. Cada `issuers[].batch` es un `IndicatorBatch` del contrato, listo para `indicator_batches`.

Si faltan datos, el indicador lleva `value: null` y su `missing_reason`. El mismo contenido capturado, con el mismo corte, produce el mismo lote y el mismo `batch_id`.

Una posición sin ISIN solo se resuelve si su símbolo cotiza en EE. UU. y coincide en plaza con el directorio de la SEC. La identidad guarda la vía usada en `method`.

## Fuentes

| Fuente | Qué aporta | Acceso |
|---|---|---|
| [OpenFIGI](https://www.openfigi.com/api) | ISIN → clase de acción y símbolo | Sin clave |
| [GLEIF](https://www.gleif.org/en/lei-data/gleif-api) | ISIN → LEI | Sin clave |
| [SEC EDGAR XBRL](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | Cuentas US GAAP o NIIF y número de acciones | Sin clave. Requiere contacto en `User-Agent` |
| [filings.xbrl.org](https://filings.xbrl.org/docs/about) | Cuentas anuales europeas en formato ESEF | Sin clave |
| [Alpha Vantage](https://www.alphavantage.co/documentation/) | Consenso de BPA y cierre de respaldo | Clave gratuita, 25 peticiones al día |
| [BCE](../cartera/ADAPTADOR_FX_BCE.md) | EUR/USD | Sin clave |

El precio es el de la valoración analizada. Si procede de EODHD, es simulado o falta, se usa el último cierre de Alpha Vantage para emisores US GAAP en dólares. Un emisor nuevo consume una o dos peticiones diarias de Alpha Vantage.

## Definiciones

Las magnitudes de cuentas corresponden al ejercicio completo (`FY`) o a su cierre. El orden exacto de los conceptos XBRL está en [`formulas.py`](../../backend/app/fundamentals/formulas.py).

| Indicador | Cálculo |
|---|---|
| `market_cap` | Precio × acciones en circulación |
| `enterprise_value` | Capitalización + deuda + minoritarios + preferentes − efectivo |
| `revenue_growth` | Variación de los ingresos frente al ejercicio anterior |
| `gross_margin` | Beneficio bruto ÷ ingresos |
| `ebitda_margin` | (EBIT + depreciación y amortización) ÷ ingresos |
| `ebit_margin` | EBIT ÷ ingresos |
| `diluted_eps` | BPA diluido publicado |
| `historical_pe` | Precio ÷ BPA diluido |
| `forward_pe` | Precio ÷ BPA medio previsto del ejercicio siguiente al publicado |
| `ev_ebitda` | Valor de empresa ÷ EBITDA |
| `price_sales` | Capitalización ÷ ingresos |
| `net_margin` | Beneficio neto de la dominante ÷ ingresos |
| `net_debt_ebitda` | (Deuda − efectivo) ÷ EBITDA |
| `interest_coverage` | EBIT ÷ gasto por intereses |
| `debt_equity` | Deuda ÷ patrimonio de la dominante |
| `current_ratio` | Activo corriente ÷ pasivo corriente |
| `quick_ratio` | (Activo corriente − existencias) ÷ pasivo corriente |
| `price_book` | Capitalización ÷ patrimonio de la dominante |
| `peg_ratio` | PER previsto ÷ crecimiento del BPA entre los dos ejercicios previstos |
| `diluted_shares_growth` | Variación de la media de acciones diluidas |

Reglas que afectan a la lectura:

- **Efectivo** incluye solo efectivo y equivalentes. Las inversiones a corto plazo quedan fuera porque varios emisores, entre ellos NVIDIA, no las publican con una etiqueta estándar.
- **Deuda** incluye préstamos y valores a corto y largo plazo. Excluye arrendamientos operativos. Si dos etiquetas del corto plazo llevan el mismo importe, se cuentan una vez.
- **EBIT** es el resultado de explotación. Si falta, se deduce como resultado antes de impuestos más intereses, y la traza lo indica.
- **Acciones** es el total de la portada del último informe. Si falta y el BPA es único, se usa el balance o, en último término, la media básica, con una nota.
- **Múltiplos** con denominador nulo o negativo quedan sin valor.
- **Consenso** y BPA publicado pueden seguir criterios contables distintos. El PEG usa solo previsiones para no mezclarlos.

Las fórmulas reproducen las cifras del ejemplo del contrato, incluido su PEG de 1,56. El contrato no define las fórmulas: esta tabla es la propuesta para su revisión conjunta.

## Verificación

La suite offline cubre el esquema, las fórmulas, el corte temporal, la repetición sin red y el recorrido del worker: `python -m pytest -q tests/test_fundamentals.py`.

El 21 de diciembre de 2026 se consultaron las fuentes en vivo. El directorio oficial de la SEC, con el contacto configurado, resolvió los siete ISIN probados: IBM, Microsoft, Apple, NVIDIA, Alphabet, Meta y SAP. IBM obtuvo 20 de 20 en esa ejecución, sin precio de prueba.

Las demás cifras de la tabla proceden de una ejecución previa con un directorio local de CIK públicos. En Alpha Vantage se usó su clave de demostración, que solo admite IBM. Las filas marcadas usaron un precio de prueba.

| Emisor | Indicadores con valor | Qué falta |
|---|---|---|
| IBM | 20 de 20 | — |
| Microsoft, NVIDIA, Alphabet, Meta (precio de prueba) | 18 de 20 | Consenso, por la clave de demostración |
| Apple (precio de prueba) | 17 de 20 | Consenso e intereses, que no publica por separado |
| SAP, ISIN alemán (precio de prueba) | 18 de 20 | Consenso |
| Iberdrola (precio de prueba) | 10 de 20 | Número de acciones, deuda con etiqueta propia y consenso |

## Límites

- La cobertura europea depende de filings.xbrl.org. El repositorio carece de informes alemanes, llega con retraso para algunos países y responde despacio. Cada informe puede tardar un minuto.
- Las cuentas ESEF no suelen incluir el número de acciones, así que faltan la capitalización y sus múltiplos.
- El consenso gratuito cubre emisores que presentan cuentas US GAAP en dólares.
- Bancos, aseguradoras y emisores con clases de derechos distintos, como Berkshire Hathaway, dejan varios indicadores sin valor.
- Un certificado de depósito (ADR) queda sin indicadores de precio, porque falta su equivalencia en acciones.
- La conversión de divisa cubre EUR y USD.
- El lote sale sin comparables (`peer_company_ids: []`). Su elección está pendiente.
