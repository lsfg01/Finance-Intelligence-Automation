# Fundamentales de acciones: investigación y resultados

29 dic 2026 · @Lucas

Sin pagar a un proveedor, hasta 359 grandes empresas podrían tener resueltos los 20 indicadores, casi todas del S&P 500. La rama `feature/fundamentales-cartera` completa hoy 148 empresas de ese índice en los 18 indicadores que no dependen de analistas. Corregida, llegaría a 325.

Para el resto del mundo, el techo gratuito es de 18, porque no hay consenso de analistas gratuito que se pueda usar. Los datos por empresa están en `fundamentales_datos.xlsx` y los pasos siguientes, en `PLAN_IMPLEMENTACION_FUNDAMENTALES.md`.

## Qué puede significar 20 de 20

Un número en las 20 casillas de cualquier acción no es alcanzable con ninguna fuente, gratuita o de pago:

- **Sin analistas no hay consenso.** I/B/E/S, la base de estimaciones de LSEG, cubre [más de 22.000 empresas](https://www.lseg.com/en/data-catalogue/company-data/ibes-estimates/broker-estimates). La OCDE contaba [44.152 cotizadas](https://www.oecd.org/en/publications/oecd-corporate-governance-factbook-2025_f4f43735-en/full-report/global-public-markets-and-corporate-ownership_c5012184.html) a finales de 2024. Cerca de la mitad no tendrá `forward_pe` ni `peg_ratio`.
- **La banca y los seguros no publican varias partidas.** Hasta diez indicadores pierden sentido: margen bruto, EBITDA y EBIT, EV, EV/EBITDA, deuda neta/EBITDA, cobertura de intereses, deuda/patrimonio, liquidez y prueba ácida.
- **Algunos ratios dejan de estar definidos.** Ocurre con el PER si hay pérdidas y con la cobertura de intereses si no hay deuda.

El objetivo realista es **20 de 20 resueltos**: cada indicador tiene un valor trazable o un motivo clasificado.

| Estado | Ejemplo | Qué implica |
| --- | --- | --- |
| Con valor | Ingresos de Microsoft, publicados o derivados | Se usa, con su traza |
| No aplicable | Prueba ácida de un banco | Nada que hacer; no cuenta en el total |
| No publicado | Intereses de Apple | Límite de la empresa |
| No localizado | Deuda con una etiqueta que no se reconoce | Tarea pendiente del equipo |
| Fuente no disponible | Servicio caído o cuota agotada | Reintentar |
| Pendiente de fuente | PER previsto | Se resolverá con el consenso |

## Cuántas empresas llegan sin proveedor

El recuento cubre los 18 indicadores que no dependen de analistas y usa las cuentas reales de 1.051 empresas en la SEC.

| Universo | Empresas | Rama actual, 18 valores | Reglas corregidas, 18 valores | Reglas corregidas, 18 resueltos |
| --- | --- | --- | --- | --- |
| S&P 500 | 500 | 148 | 241 | **325** |
| Índices de Europa y Japón, con cuentas vigentes en la SEC | 48 | 15 | 21 | **34** |
| Resto de cotizadas en EE. UU. (estimación por muestra de 400) | 5.520 | 317 (213–468) | 676 (518–874) | 2.153 (1.896–2.421) |

«Resuelto» incluye aquí los indicadores que no proceden. Entre paréntesis, el intervalo de confianza del 95 %. La cifra de 359 suma 325 y 34, y es un máximo hasta probar una API de consenso con clave.

### Qué frena al resto del S&P 500

| Situación | Empresas | Detalle |
| --- | --- | --- |
| Resueltas | 325 | — |
| Solo falta el margen bruto | 93 | No etiquetan ni beneficio bruto ni coste de ventas con un concepto conocido. Si se acepta «no publicado», el total sube a 418 |
| Falta más de un dato, o uno distinto | 77 | Destacan inmobiliarias y gestoras, sin balance corriente |
| Sin cuentas utilizables | 5 | Entre ellas, Exxon y Booking |

## Por qué falla cada indicador

Casi nunca falla la fórmula: falta uno de los datos de partida. Hay cinco causas:

1. **No tiene sentido en esa empresa.** Un banco no tiene existencias ni margen bruto.
2. **El dato está, pero con otra etiqueta.** Cada empresa elige con qué concepto contable publica una cifra.
3. **El dato está desglosado.** La API de la SEC no devuelve lo que se publica por clase de acción o por división.
4. **Efecto dominó.** Sin deuda no hay EV, y sin EV no hay EV/EBITDA.
5. **No sale de las cuentas.** El consenso lo elaboran analistas y el precio lo pone el mercado.

Los recuentos son del S&P 500 con las reglas corregidas, sobre 495 empresas con cuentas.

| Indicador | Qué mide | Falta | No aplica | Dónde se atasca |
| --- | --- | --- | --- | --- |
| Margen bruto | Lo que queda de cada venta tras el coste directo | 135 | 45 | Eléctricas, aerolíneas o petroleras no publican un coste de ventas |
| Liquidez corriente | Si puede pagar lo que vence en un año | 35 | 45 | Inmobiliarias, constructoras y gestoras no separan corto y largo plazo |
| Prueba ácida | Lo mismo, sin contar existencias | 35 | 45 | El mismo caso |
| EV/EBITDA | Precio de todo el negocio frente a su beneficio operativo antes de amortizaciones | 33 | 52 | Dominó: necesita EV y EBITDA |
| Deuda neta/EBITDA | Años de beneficio operativo para pagar la deuda | 28 | 52 | Dominó: deuda, caja y EBITDA |
| Valor de empresa (EV) | Lo que costaría comprarla con su deuda y sin su caja | 21 | 45 | Deuda no reconocida o falta la capitalización |
| Margen EBITDA | Rentabilidad operativa antes de amortizaciones | 18 | 45 | Falta el EBIT o la amortización |
| Precio/ventas | Lo que se paga por cada euro vendido | 16 | 0 | Faltan ingresos o acciones |
| Deuda/patrimonio | Deuda frente a fondos propios | 16 | 74 | Muchas etiquetas de deuda; financieras propias, como en Ford y Paccar |
| Crecimiento de acciones diluidas | Dilución o recompras | 15 | 0 | Varias clases de acciones o falta el año anterior |
| Margen EBIT | Rentabilidad operativa | 14 | 45 | Inmobiliarias y otras sin resultado de explotación |
| Crecimiento de ingresos | Cuánto más vende que el año anterior | 13 | 0 | Bancos que separan intereses y comisiones |
| Cobertura de intereses | Cuántas veces cubre el beneficio los intereses | 12 | 62 | Intereses sin publicar aparte o falta el EBIT |
| Margen neto | Lo que queda para el accionista | 9 | 0 | Faltan los ingresos |
| BPA diluido | Beneficio por acción, con las que podrían emitirse | 9 | 0 | Un BPA para cada clase de acción |
| PER histórico | Años de beneficio que se pagan | 9 | 27 | Falta el BPA; con pérdidas no aplica |
| Capitalización | Precio × acciones | 7 | 0 | Recuento por clase, como en Visa, Hershey o Berkshire |
| Precio/valor contable | Precio frente al patrimonio | 7 | 29 | Faltan acciones; con patrimonio negativo no aplica |
| PER previsto | Precio frente al beneficio esperado | Sin medir | — | No figura en ningún registro oficial |
| PEG | Si el PER se justifica por el crecimiento esperado | Sin medir | — | Necesita dos años de previsiones |

Las causas por sector se deducen de qué empresas fallan; no se han abierto los informes uno a uno. En las no financieras, la rama actual falla en 100 casos de cobertura de intereses y en 78 de deuda/patrimonio.

En Europa cambia el orden. En Iberdrola, el único caso documentado, faltan primero el número de acciones, la deuda con etiqueta propia y el consenso.

## Auditoría de la rama

La base es sólida: cálculo con `Decimal`, traza hasta la presentación original, corte temporal y captura por huella. Las 25 pruebas de `test_fundamentals.py` pasan. La revisión corresponde al commit `26509e0`, en local y sin subir. La evidencia sale de ejecutar ese código con datos simulados, salvo donde se indica.

### Fallos que dan un número equivocado

Son los más graves, porque el informe no avisa.

| Fallo | Evidencia | Corrección |
| --- | --- | --- |
| **Desdoblamiento posterior al último informe** | Con un 10 por 1, el PER pasa de 17,86 a 1,79 y la capitalización se divide entre diez | Consultar los desdoblamientos entre la fecha de las cuentas y la del precio, y ajustar acciones y BPA |
| **Deuda a medias aceptada como total** | Deuda/patrimonio da 0,15 en vez de 0,95, con la nota «Sin deuda a largo plazo en el balance». En datos reales afecta a 12 empresas del S&P 500 | Tratar una etiqueta ausente como desconocida |
| **Los bonos NIIF no se suman** | 5.000 de préstamos y 40.000 de bonos: 0,10 en vez de 0,94 | Añadir las etiquetas de bonos |
| **EBIT deducido con ingresos financieros dentro** | Margen del 13,1 % cuando el real es del 10 % | Restarlos o dejar el dato sin valor |

### Fallos que dejan empresas sin datos

| Fallo | Evidencia | Corrección |
| --- | --- | --- |
| **Las fuentes se excluyen entre sí.** Con CIK nunca se consulta ESEF | De 729 empresas de 15 índices, 103 tienen CIK sin cuentas vigentes en la SEC y darían 0 de 20. Entre ellas, Inditex, CaixaBank y Adyen | Resolver CIK y LEI siempre, y pasar a la fuente siguiente |
| **Cambio de CIK** | Exxon: el directorio apunta al nuevo y las cuentas siguen en el antiguo | Seguir el identificador anterior |
| **Beneficio con otra etiqueta** | Booking: la rama solo encuentra cuentas de 2015 y las rechaza | Ampliar los conceptos que fijan el ejercicio |
| **Una posición europea sin ISIN no se resuelve** | BBVA en Madrid y SAP en Xetra acaban en `Unresolved`. El CSV de Investing.com no trae ISIN | OpenFIGI por símbolo y plaza, y una tabla local de símbolo + MIC |
| **El precio de EODHD se descarta** | Sin clave de Alpha Vantage: 12 indicadores, frente a 18 con el mismo precio etiquetado como Investing.com | Aceptar cualquier precio de mercado del snapshot |
| **Solo se convierte EUR/USD** | Un precio en GBP deja sin múltiplos unas cuentas en USD | Todas las divisas del BCE y peniques (GBX) |
| **Solo se admiten `Common Stock` y `REIT`** | Preferentes, participaciones y unidades se rechazan | Ampliar la lista con casos reales |
| **Los ADR pierden lo que depende del precio** | 12 de 20 | Leer la equivalencia en el 20-F o el F-6 |
| **Redondeos distintos anulan el dato** | 8.000.000 y 8.000.400 dejan vacía la cobertura. No aparece en el S&P 500 | Quedarse con el más preciso |
| **Falta una etiqueta de patrimonio** | `StockholdersEquityIncluding…` | Añadirla y restar los minoritarios |

### Decisiones de método por revisar

- **Arrendamientos.** Con NIIF 16 el EBITDA no incluye el alquiler, pero la deuda excluye los arrendamientos. Los múltiplos europeos salen favorecidos.
- **Efectivo.** Se excluyen las inversiones a corto plazo, y el EV queda inflado en empresas con mucha liquidez en valores.
- **Periodo.** Todo usa el último ejercicio anual, con hasta 18 meses de antigüedad. En la SEC se pueden calcular los últimos doce meses con los 10-Q.
- **Caché.** Un informe ESEF no cambia, pero se descarga otra vez cada 24 horas.
- **Informe reciente sin JSON.** Se usa el anterior sin avisar.

## Fuentes que usa la rama

Las seis están bien elegidas para lo que aportan. El problema es que ninguna tiene sustituta cuando falla.

| Fuente | Uso actual | Veredicto |
| --- | --- | --- |
| SEC EDGAR | Cuentas y número de acciones | Correcta y prioritaria. Falta aprovechar los trimestres y continuar con otra fuente si no hay cuentas |
| filings.xbrl.org | Cuentas europeas ESEF | Correcta, pero es un punto único de fallo: su API no respondió el 29 de diciembre desde dos redes. Lista [16.342 informes de 28 países](https://filings.xbrl.org/), con Reino Unido y sin Alemania, Suiza ni Irlanda |
| OpenFIGI | ISIN → símbolo de EE. UU. | Infrautilizada: también admite símbolo y plaza |
| GLEIF | ISIN → LEI | Correcta. Debe consultarse siempre |
| Alpha Vantage | Consenso y cierre de respaldo | Insuficiente. [25 peticiones al día](https://www.alphavantage.co/support/) equivalen a 12 emisores si también aporta el precio. El consenso solo se ha probado con la clave de demostración |
| BCE | EUR/USD | Correcta, limitada por el adaptador a una sola serie |

Sobre las alternativas que descartó el ADR 0002:

- **Yahoo Finance: descarte acertado.** Responde sin clave con acciones, deuda e intereses de Iberdrola, Toyota, Reliance y Volkswagen, pero sin consenso. Sus [condiciones](https://legal.yahoo.com/us/en/frontier/terms/otos/index.html) prohíben la recogida automatizada.
- **EODHD: conviene reabrir la decisión.** El proyecto ya tiene adaptador y token para precios.

## Cobertura mundial

Un 42 % de las empresas cotizadas tiene cuentas oficiales estructuradas y de acceso gratuito. El resto exige un conector por país o un proveedor.

No existe un censo público único y completo. Se han combinado dos:

- **Bolsas.** La [Federación Mundial de Bolsas](https://focus.world-exchanges.org/issue/march-2026/market-statistics) lista 86 mercados con 61.021 cotizaciones de empresas. Sin tres que duplican o desvirtúan el recuento (BSE India, Bolsa Electrónica de Chile y NEEQ), quedan 44.877 emisores nacionales. No figuran Londres, Buenos Aires, Moscú ni Hanói.
- **Acciones.** [FinanceDatabase](https://github.com/JerBouma/FinanceDatabase) contiene 96.798 líneas activas en 78 plazas, que corresponden a 48.557 clases de acción. El 86 % trae ISIN.

Una misma acción aparece en muchas plazas: las bolsas regionales alemanas suman 30.742 líneas y el 86 % son empresas de otros países. Los fundamentales se buscan por emisor; la plaza solo sirve para el precio.

| Vía oficial | Mercados | Emisores nacionales | Peso |
| --- | --- | --- | --- |
| Estructurada, sin clave | EE. UU., India (NSE), Brasil, México, Perú, Colombia, Turquía, Singapur y ESEF en España, Francia, Italia, Países Bajos, Bélgica, Portugal, Austria, Polonia, Luxemburgo y nórdicos | 12.384 | 27,6 % |
| Estructurada, con clave gratuita de la aplicación | Japón y Corea del Sur | 6.571 | 14,6 % |
| Registro oficial sin conector validado | China, Hong Kong, Taiwán, Canadá, Australia, Alemania, Chile, Malasia, Tailandia, Indonesia y resto de la UE | 20.025 | 44,6 % |
| Sin vía estructurada gratuita localizada | Suiza, Israel, Arabia Saudí, Sudáfrica, Vietnam, Pakistán y otros | 5.897 | 13,1 % |

El reparto es orientativo: asigna cada bolsa a una sola vía. Londres iría en la primera fila.

### Registro por mercado

[OpenFilings](https://github.com/ryanrodrigues25200525-svg/Openfilings), con licencia MIT, ya implementa la mayoría de las vías sin clave. Vale como referencia, con cautela: sus pruebas en vivo cubren un emisor por fuente y dos de sus librerías para PDF son AGPL.

| Mercado | Registro | Condición |
| --- | --- | --- |
| Japón | [EDINET v2](https://disclosure2.edinet-fsa.go.jp/WEEK0020.aspx) y [J-Quants](https://jpx-jquants.com/en/help/data) | Clave gratuita. J-Quants es solo para particulares y su plan gratuito va con 12 semanas de retraso |
| Corea del Sur | [OpenDART](https://opendart.fss.or.kr) | Clave gratuita. OpenFilings no lo ha probado con una clave real |
| Reino Unido | filings.xbrl.org y FCA NSM | Sin clave |
| India, Brasil, México, Perú, Colombia, Turquía | NSE, CVM, BMV, SMV, SFC y KAP | Sin clave |
| Singapur | SGX | Sin clave. Los datos se extraen de PDF |
| Alemania | Unternehmensregister | Publica ESEF. Sin API pública documentada localizada |
| Taiwán | [TWSE OpenAPI](https://openapi.twse.com.tw) | Respondió sin clave. Falta validar los estados financieros |
| Canadá | SEDAR+ | Bloquea consultas automáticas. Muchas grandes presentan el 40-F en la SEC |
| Australia | ASX | Sin filtro por emisor en sus anuncios |
| China y Hong Kong | CNINFO y HKEXnews | Publican documentos. Sin API estructurada gratuita validada |

El portal europeo [ESAP](https://www.esma.europa.eu/node/223341) abrirá al público en julio de 2027, con [API gratuita](https://www.xbrl.org/?p=17417). Cubrirá Alemania y podrá sustituir a filings.xbrl.org.

## Vías para cada dato que falta

Precio, número de acciones, deuda y consenso explican casi todos los huecos.

| Dato | Indicadores que dependen de él | Primera vía | Segunda vía |
| --- | --- | --- | --- |
| Precio | 8 | El del snapshot, sea cual sea el proveedor | Cierre de la plaza principal |
| Número de acciones | 5 | Portada de la SEC o registro nacional | Beneficio de la dominante ÷ BPA básico |
| Deuda financiera | 4 | Etiquetas XBRL ampliadas | Etiquetas propias, según el concepto estándar al que están ancladas |
| Amortizaciones | 3 | Estado de flujos de efectivo | Depreciación y amortización por separado |
| Consenso de BPA | 2 | Business Quant en EE. UU. | Proveedor con licencia |
| Gasto por intereses | 1 | Cuenta de resultados | Intereses pagados, con nota |
| Media de acciones diluidas | 1 | Nota del BPA | Proveedor |

**Acciones a partir del BPA.** Las cuentas ESEF casi nunca etiquetan el número de acciones, pero sí el beneficio y el BPA. Con un BPA de 0,90 redondeado al céntimo, el error máximo es del 0,56 %. Vale para capitalización, precio/ventas y precio/valor contable. No vale para el crecimiento de acciones diluidas, donde los dos redondeos pueden sumar 1,1 puntos. Los cupones de bonos híbridos o preferentes se restan antes de dividir.

**Efecto esperado en Iberdrola.** Parte de 10 de 20. Con las acciones derivadas pasaría a 13; con la deuda, a 17; con la media diluida, a 18; con el consenso, a 20. Es una proyección a partir de las dependencias de cada fórmula.

## Consenso y proveedores

Para empresas cotizadas en EE. UU. hay una vía gratuita por probar. Para el resto, ninguna de las revisadas es a la vez gratuita, general y permitida.

| Proveedor | Cobertura anunciada | Consenso | Precio | Derechos |
| --- | --- | --- | --- | --- |
| [Business Quant](https://businessquant.com/pricing) | Cotizadas en EE. UU. | Dos años en el plan gratuito, con 300 llamadas al día | 0 $ | Mostrar datos a clientes exige Enterprise, desde 249 $ al mes |
| [EODHD](https://eodhd.com/lp/fundamental-data-api) | Más de 150.000 símbolos en más de 60 bolsas | PER previsto, PEG y tendencia de BPA | Unos [60 $ al mes](https://us.fitgap.com/products/eodhd-financial-data-apis) | Personal. Uso comercial: 399 $ al mes (interno) o 2.499 $ (Enterprise), según el análisis de viabilidad del proyecto |
| [Eulerpool](https://eulerpool.com/financial-data-api/vs-intrinio) | 56.700 empresas en 109 bolsas | Desde el plan Pro | 100 $ al mes, o 500 $ con uso comercial | Pro: uso no comercial o ingresos inferiores a 1.000 $ al mes |
| [FMP](https://massive.com/compare/massive-vs-financial-modeling-prep.md) | Mundial solo en el plan superior | Sí | 139 $ al mes | Mostrar datos exige un contrato aparte |

- **Business Quant** pone como ejemplo Spotify, que es extranjera, pero su [documentación](https://businessquant.com/docs/api/estimates) no indica cobertura ni divisa.
- **Eulerpool** publica límites distintos para su plan gratuito en varias páginas. Conviene pedir confirmación escrita.
- **Páginas de inversores.** No sirven como vía general. El consenso de [Repsol](https://www.repsol.com/en/shareholders-and-investors/analysts/results-consensus/index.cshtml) solo cubre un trimestre y no incluye BPA. Muchas alemanas remiten a [Vara Research](https://vara-services.com/?p=29), con portal gratuito y sin condiciones de reutilización localizadas.
- **Japón.** J-Quants calcula el PER previsto con la [previsión de la propia empresa](https://jpx-jquants.com/en/spec/release), no con analistas.

La clave pertenece a la aplicación, así que el usuario final no tiene que hacer nada.

## Alcance y elegibilidad

La elegibilidad debería partir de los índices y no del 10 % más capitalizado. Los tamaños son parecidos en los mercados principales y los índices son más fáciles de mantener.

| Mercado | Emisores nacionales | 10 % | Índice de referencia |
| --- | --- | --- | --- |
| EE. UU. (Nasdaq y NYSE) | 3.889 | 389 | S&P 500: 500 |
| Japón | 3.930 | 393 | Nikkei 225: 225 |
| Euronext | 1.628 | 163 | CAC 40, AEX 25 y BEL 20: 85 |
| Alemania | 432 | 43 | DAX: 40 |
| España | 269 | 27 | IBEX 35: 35 |
| Suiza | 205 | 20 | SMI: 20 |

El 10 % mundial serían unas 4.500 empresas, con tres inconvenientes: exige conocer la capitalización de todas, incluye cientos de valores que nadie tendrá en cartera y no garantiza el dato. El [MSCI ACWI](https://www.msci.com/indexes/index/892400/msci-acwi-index) cubre cerca del 85 % del mercado mundial invertible con 2.460 valores.

Una acción es elegible si pertenece a un índice admitido y supera una comprobación automática. El resultado es una lista blanca calculada, con tres niveles:

| Nivel | Qué incluye | Qué se promete |
| --- | --- | --- |
| 1. Completo | S&P 500 y empresas de otros índices con cuentas en la SEC: hasta 359 | 20 de 20 resueltos, cuando haya consenso |
| 2. Sin previsiones | IBEX 35, CAC 40, AEX, FTSE 100 y otros índices con ESEF | Hasta 18 de 20 |
| 3. Fuera de alcance | Alemania, Suiza, Asia y empresas pequeñas | Posición visible, sin fundamentales |

Las 729 empresas de otros índices se reparten así: 48 tienen cuentas vigentes en la SEC, 103 tienen CIK sin cuentas y 578 no figuran en su directorio. Unas 300 tienen sede en países del repositorio ESEF, 156 en Alemania o Suiza y 198 en Japón; 59 no tienen país asignado.

Ya alcanzan los 18 valores Unilever, Philips, Ericsson, Diageo, Smith & Nephew, Rio Tinto, AstraZeneca, Nokia, RELX, Rentokil, STMicroelectronics, ASML, SAP, Qiagen, GSK, ArcelorMittal, BAT, Shell, Ferrovial, Coca-Cola Europacific y Haleon.

El IBEX 35 quedaría casi entero en el nivel 2. Si la cartera objetivo es española, el proveedor deja de ser opcional.

## Otros productos, para más adelante

- **ETF y fondos.** Agregar los fundamentales de sus posiciones. PER, precio/ventas y precio/valor contable se combinan con media armónica ponderada, mostrando el porcentaje de cartera cubierto.
- **Comparables.** Guardar los fundamentales por emisor permite rellenar `peer_company_ids` por sector y país.

## Método y límites

- **Recuento en la SEC.** Se hizo el 29 de diciembre de 2026 sobre el S&P 500, una muestra aleatoria de 400 cotizadas y 151 empresas de otros índices. Las reglas de la rama se replicaron en el navegador y coinciden con los seis casos documentados: 18 indicadores en Microsoft, NVIDIA, Alphabet, Meta e IBM, y 17 en Apple.
- **Reglas corregidas.** Son un prototipo, no código de la rama.
- **Mide presencia, no exactitud.** Que haya valor no demuestra que sea correcto. Además, se supone un precio válido y la acción ordinaria.
- **La rama no se ha ejecutado contra las API reales.** El entorno no permitía esas conexiones desde el código.
- **ESEF sin medir**, porque su API no respondió.
- **Proveedores sin probar con clave.** Tampoco se ha usado el token de EODHD del proyecto.
- **Inditex.** Que OpenFIGI devuelva `IDEXF` para su ISIN se deduce de FinanceDatabase.
- **Mercados y licencias.** La clasificación combina la documentación de OpenFilings y búsquedas. La lectura de condiciones no es una opinión jurídica.

## Fuentes

- [API de datos XBRL de la SEC](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), con [Inditex](https://data.sec.gov/submissions/CIK0001438656.json) e [intereses de Apple](https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/us-gaap/InterestExpense.json)
- [Consulta del ISIN de Iberdrola en GLEIF](https://api.gleif.org/api/v1/lei-records?filter%5Bisin%5D=ES0144580Y14)
- [Estadísticas de la WFE](https://focus.world-exchanges.org/issue/march-2026/market-statistics) y [FinanceDatabase](https://github.com/JerBouma/FinanceDatabase)
- [Composición del S&P 500](https://github.com/datasets/s-and-p-500-companies) y [pytickersymbols](https://github.com/portfolioplus/pytickersymbols)
- [OpenFilings](https://github.com/ryanrodrigues25200525-svg/Openfilings) y [filings.xbrl.org](https://filings.xbrl.org/)
- [Business Quant](https://businessquant.com/pricing), [Eulerpool](https://eulerpool.com/financial-data-api/vs-intrinio) y [Repsol](https://www.repsol.com/en/shareholders-and-investors/analysts/results-consensus/index.cshtml)

Los datos de OCDE, LSEG, MSCI, EODHD, FMP, Yahoo, Alpha Vantage, Japón, ESAP y Vara Research proceden de extractos de búsqueda, no de la página completa.
