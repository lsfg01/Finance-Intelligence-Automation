# Fundamentales de emisores · Plan y definiciones

Para cada acción de la cartera, el worker calcula los 20 indicadores que declara el [contrato de entrada a Inteligencia v1](../../artifacts/intelligence/v1/README.md). Usa fuentes gratuitas y aritmética `Decimal`. No interviene ningún modelo de IA. Los fondos y los ETF quedan fuera de este MVP.

Versión de las definiciones: `fundamentals-6`, con las reglas de aplicabilidad `applicability-2`. Un cambio en una fórmula, en el orden de los conceptos o en una regla de selección exige una versión nueva.

Documentos de partida: [investigación](INVESTIGACION_FUNDAMENTALES.md), [resumen](RESUMEN_VIAS_20_DE_20.md), [plan de implementación](PLAN_IMPLEMENTACION_FUNDAMENTALES.md) y [datos por empresa](fundamentales_datos.xlsx).

## Criterio de cierre

Aceptado el 21 de diciembre de 2026: para cada acción cuyo emisor se identifica, se evalúan siempre los 20 indicadores. Cada uno lleva un valor trazable o el motivo de su ausencia. Si no hay un dato gratuito fiable, el indicador queda sin valor.

## Estados

| Estado | Cuándo | ¿Resuelto? |
|---|---|---|
| `value` | Hay valor, publicado o derivado según la traza | Sí |
| `not_applicable` | Lo dice una regla de sector o de situación | Sí |
| `not_disclosed` | Comprobado a mano que el emisor no lo publica | Sí |
| `not_found` | Debería estar y no se reconoce. Es el valor por defecto | No |
| `source_unavailable` | Servicio caído, cuota agotada o respuesta inválida | No |
| `source_pending` | Depende de una fuente sin configurar, como el consenso | No |

Las reglas de [`applicability.py`](../../backend/app/fundamentals/applicability.py) son:

- **Banca y seguros:** código SIC (6000–6199 y 6300–6399) confirmado por partidas propias del sector, o SIC 6211 con depósitos de clientes en el balance. Sin código (ESEF), partidas del sector y balance sin activo corriente. Quedan fuera los márgenes bruto, EBITDA y EBIT, el EV, EV/EBITDA, deuda neta/EBITDA, cobertura, deuda/patrimonio, liquidez y prueba ácida.
- **Situación:** PER histórico con BPA menor o igual que cero; precio/valor contable y deuda/patrimonio con patrimonio no positivo; EV/EBITDA y deuda neta/EBITDA con EBITDA no positivo; cobertura con deuda e intereses publicados como cero; PER previsto y PEG sin beneficio o crecimiento previsto.

`not_disclosed` solo sale de una tabla revisada, que hoy tiene un caso: los intereses de Apple en 2026. Las empresas del S&P 500 a las que solo falta el margen bruto siguen como `not_found` hasta que el equipo las revise.

## Niveles

| Nivel | Condición |
|---|---|
| 1 | Índice admitido y los 20 resueltos |
| 2 | Índice admitido, con cuentas vigentes y algo sin resolver |
| 3 | El resto |

Los índices admitidos son S&P 500, IBEX 35, CAC 40, AEX y FTSE 100. Su composición está en `backend/app/fundamentals/data/indices.csv`, derivada del libro el 29 de diciembre de 2026. Las posiciones de nivel 3 siguen visibles.

## Recorrido

1. **Identidad.** El ISIN se valida con su dígito de control. OpenFIGI devuelve la clase de acción y el símbolo en EE. UU. El directorio de la SEC da el CIK de ese símbolo, y el registro del emisor debe confirmarlo. GLEIF da además el LEI del ISIN, y se conservan los dos. Una coincidencia múltiple se rechaza.
2. **Captura.** Cada respuesta se guarda comprimida por su huella SHA-256. Se reutiliza durante 24 horas; el consenso, durante 7 días, y los informes ESEF, sin caducidad.
3. **Cuentas.** Se consulta la SEC (también el CIK anterior de un emisor que lo cambió, como Exxon) y, si no da cuentas utilizables, filings.xbrl.org. Se elige el último ejercicio anual disponible al corte. Todas las magnitudes, también las del año anterior, salen de una sola presentación. Unas cuentas con más de 18 meses desde el cierre se rechazan.
4. **Cálculo.** Las 20 fórmulas se aplican sobre las capturas. Los ratios se redondean a seis decimales y los importes a dos, al par.
5. **Informe.** El worker añade `result.fundamentals` al informe de **Analizar cartera**. Cada `issuers[].batch` es un `IndicatorBatch` del contrato, listo para `indicator_batches`.

Si faltan datos, el indicador lleva `value: null` y su `missing_reason`. El mismo contenido capturado, con el mismo corte, produce el mismo lote y el mismo `batch_id`.

Una posición sin ISIN se resuelve si su símbolo cotiza en EE. UU. y coincide en plaza con el directorio de la SEC, o si la tabla local `data/listings.csv.gz` (derivada de FinanceDatabase) da un único ISIN para ese símbolo y esa plaza europea. La identidad guarda la vía usada en `method`.

## Fuentes

| Fuente | Qué aporta | Acceso |
|---|---|---|
| [OpenFIGI](https://www.openfigi.com/api) | ISIN → clase de acción y símbolo | Sin clave |
| [GLEIF](https://www.gleif.org/en/lei-data/gleif-api) | ISIN → LEI | Sin clave |
| [SEC EDGAR XBRL](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | Cuentas US GAAP o NIIF y número de acciones | Sin clave. Requiere contacto en `User-Agent` |
| [filings.xbrl.org](https://filings.xbrl.org/docs/about) | Cuentas anuales en formato ESEF o UKSEF | Sin clave |
| [Alpha Vantage](https://www.alphavantage.co/documentation/) | Consenso de BPA, desdoblamientos y cierre de respaldo | Clave gratuita, 25 peticiones al día |
| [BCE](../cartera/ADAPTADOR_FX_BCE.md) | Series diarias de divisas contra el euro | Sin clave |

El precio es el de la valoración analizada, sea cual sea su proveedor ([ADR 0003](../adr/0003-fundamentals-source-cascade.md)). Si es simulado o falta, se usa el último cierre de Alpha Vantage para emisores US GAAP en dólares. Si la divisa difiere de la de las cuentas, se cruza por el euro; los peniques (GBX) se pasan a libras. Un emisor estadounidense consume hasta tres peticiones de Alpha Vantage.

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

- **Efectivo** incluye efectivo y equivalentes, o la cifra con efectivo restringido si es la única, con nota. Las inversiones a corto plazo quedan fuera porque varios emisores, entre ellos NVIDIA, no las publican con una etiqueta estándar.
- **Deuda** incluye préstamos, bonos y valores a corto y largo plazo, y en NIIF los arrendamientos. No se acepta si solo se reconoce una parte; la parte corriente puede salir de los vencimientos a doce meses, con nota. En US GAAP excluye los arrendamientos operativos. Si dos etiquetas del corto plazo llevan el mismo importe, se cuentan una vez.
- **EBIT** es el resultado de explotación. Si falta, se deduce como resultado antes de impuestos más intereses menos ingresos financieros, o quitando el interés neto si se publica como gasto. Sin esos datos queda sin valor.
- **Acciones** es el total de la portada del último informe. Si falta y el BPA es único, se usa el balance, la media básica o, por último, beneficio de la dominante ÷ BPA básico, con una nota. Las derivadas no sirven para el crecimiento de acciones diluidas.
- **Desdoblamientos** posteriores a las cuentas ajustan acciones y BPA. Si no se pueden comprobar, la traza lo avisa.
- **Patrimonio** de la dominante; si falta, el total menos minoritarios.
- **Cobertura** usa los intereses pagados si no se publica el gasto, con nota.
- **ADR** usa la equivalencia revisada en el 20-F: SAP 1, TSMC 5, Alibaba 8, Toyota 10 y Novo Nordisk 1.
- **Redondeos:** si dos cifras de una presentación difieren solo en el redondeo, se toma la más precisa.
- **Múltiplos** con denominador nulo o negativo quedan como no aplicables.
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

### Cobertura del S&P 500

Medida el 29 de diciembre de 2026 con `coverage`, cuentas reales de la SEC y un precio supuesto. Son 499 emisores: el símbolo `96021` del libro no figura en el directorio de la SEC. Mide presencia de datos, no exactitud.

| Sobre los 18 indicadores sin consenso | Empresas |
|---|---|
| Resueltos | 251 |
| Con los 18 valores | 184 |
| Solo falta el margen bruto | 96 |
| Solo faltan indicadores que dependen de la deuda o del EBIT | 51 |

**No se alcanza la meta de 325.** Si el equipo clasifica las 96 del margen bruto como `not_disclosed`, serían 347. Las otras 51 no etiquetan la deuda completa o los ingresos financieros, y el plan prohíbe suponerlos cero.

Las cifras de la tabla anterior por emisor son de `fundamentals-1`. No se ha hecho el contraste manual de 30 emisores.

## Límites

- La cobertura europea depende de filings.xbrl.org. El repositorio carece de informes alemanes, llega con retraso para algunos países y responde despacio. Si el último cierre no tiene datos legibles, se usa el anterior y la captura lo indica.
- Las etiquetas propias de un emisor no se interpretan: la respuesta de filings.xbrl.org no indica a qué concepto estándar están ancladas.
- Sin ISIN, fuera de EE. UU. solo se resuelven las plazas europeas de la tabla local. No se consulta OpenFIGI por símbolo y plaza. La tabla tiene los errores de su origen.
- El consenso gratuito (Alpha Vantage) cubre emisores que presentan cuentas US GAAP en dólares. Business Quant está sin probar: `checks/probe_businessquant.py` necesita una clave propia.
- Las equivalencias de ADR son una tabla fija. Un certificado que no figure en ella queda sin indicadores de precio.
- Emisores con clases de derechos distintos, como Berkshire Hathaway, dejan varios indicadores sin valor.
- El lote sale sin comparables (`peer_company_ids: []`). Su elección está pendiente.
