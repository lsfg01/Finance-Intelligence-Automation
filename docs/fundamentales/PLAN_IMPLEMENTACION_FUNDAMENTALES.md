# Fundamentales de emisores · Plan de implementación

**Fecha:** 29 de diciembre de 2026\
**Estado:** código de F0–F5 aplicado y revisado el 30 de diciembre de 2026, y F6 parcial, sin subir. La salida de F4 queda en 323 empresas resueltas (meta de 325). El contraste de F5 se hizo de forma automática sobre las entradas, sin preferentes. Lo pendiente está en [Plan y definiciones](PLAN_Y_DEFINICIONES.md)\
**Base:** rama `feature/fundamentales-cartera`, commit `26509e0` (local, sin subir)\
**Evidencia:** [informe de investigación](https://claude.ai/artifact/Uw8eqvbpP1Dz8a25kTUn9c) y `fundamentales_datos.xlsx`

## 1. Objetivo

Que cada acción de la cartera muestre sus 20 indicadores resueltos: con un valor trazable o con un motivo clasificado. El consenso de analistas se incorpora al final. Hasta entonces, `forward_pe` y `peg_ratio` quedan como pendientes de fuente.

| Medida, sobre los 18 indicadores sin consenso | Hoy | Meta |
|---|---|---|
| S&P 500, empresas resueltas | 148 de 500 | 325 o más |
| Otros índices con cuentas en la SEC, empresas resueltas | 15 de 48 | 34 o más |
| Empresas con CIK y sin cuentas en la SEC que acaban en 0 sin probar otra fuente | 103 | 0 |
| Indicadores vacíos sin estado | Todos | 0 |

Las metas salen de un prototipo que replica las reglas de la rama fuera de ella. El dato de «hoy» cuenta empresas con los 18 valores, porque la rama todavía no distingue lo que no aplica.

## 2. Reglas de diseño

1. **Mejor un hueco que un número dudoso.** Una etiqueta ausente significa «no lo sé», nunca «es cero».
2. **«No aplicable» nace de una regla escrita.** No se deduce de que falte el dato.
3. **No se mezclan cuentas.** Numerador y denominador contables salen de la misma presentación. Solo pueden venir de otra fuente el precio, el tipo de cambio, el número de acciones y el consenso.
4. **La fuente oficial tiene preferencia.** La siguiente solo entra si la anterior no resuelve.
5. **Cada cambio de fórmula o de selección sube `DEFINITIONS_VERSION`.** Los informes guardados no se recalculan.
6. **Sin IA en el cálculo**, con `Decimal` y con la traza actual.

## 3. Estados

| Código | Cuándo se asigna | ¿Cuenta en el total aplicable? |
|---|---|---|
| `value` | Hay valor. La traza indica si es publicado o derivado | Sí |
| `not_applicable` | Lo dice una regla de sector o de situación | No |
| `not_disclosed` | Se ha comprobado que el emisor no publica el dato | Sí |
| `not_found` | Debería estar y no se reconoce. Es el valor por defecto | Sí |
| `source_unavailable` | Servicio caído, cuota agotada o respuesta inválida | Sí |
| `source_pending` | Depende de una fuente sin incorporar, como el consenso | Sí |

Un indicador está **resuelto** si es `value`, `not_applicable` o, si el equipo lo acepta, `not_disclosed`.

En pantalla: «18 de 20 aplicables · 2 pendientes de consenso», con el detalle desplegable. En un banco: «8 de 10 aplicables · 2 pendientes de consenso · 10 no aplican».

## 4. Fases

Cada fase es una PR independiente. El tamaño es relativo entre ellas.

### F0 · Preparación (pequeña)

- Subir la rama y abrir una PR en borrador. Hoy solo existe en un equipo.
- Trabajar en un `git worktree` aparte: hay cambios sin confirmar en `feature/f10-fuentes-editoriales`.
- Acordar qué rama entra antes en `main`. Ambas tocan `.env.example`, `AGENTS.md` y `README.md`.
- Escribir el ADR 0003, que corrige el 0002: admite el precio de EODHD que ya está en la valoración y define la cascada de fuentes.
- Convertir los fallos de la auditoría en pruebas marcadas como `xfail`.

**Salida:** cada fallo de la sección 5 tiene una prueba que lo reproduce.

### F1 · Corregir cifras erróneas (mediana)

| Cambio | Dónde |
|---|---|
| Ajustar por desdoblamientos entre la fecha de cada dato y la del precio. Acciones y BPA se ajustan por separado, porque pueden venir de informes distintos | `formulas.py`: `shares()`, `eps()`, `comparable_share()`; consulta nueva en `sources.py` |
| No aceptar la deuda si solo se reconoce una parte. Quitar la nota «Sin deuda a largo plazo en el balance» cuando la etiqueta falta | `formulas.py`: `debt()` |
| Sumar bonos y préstamos en NIIF | `formulas.py`: `CONCEPTS["ifrs-full"]` |
| Restar los ingresos financieros al deducir el EBIT. Si no se conocen, dejarlo sin valor | `formulas.py`: `ebit()` |

**Fuente de desdoblamientos.** Los candidatos son EODHD y Alpha Vantage. Hay que confirmar que el plan contratado los incluye. Si la consulta falla, los indicadores que cruzan precio con acciones o BPA llevan el aviso «desdoblamientos sin comprobar».

**Salida:** el caso 10 por 1 devuelve un PER de 17,86 y las pruebas de deuda y EBIT pasan. La cobertura puede bajar en esta fase, porque desaparecen números que no eran fiables.

### F2 · Estados y aplicabilidad (mediana)

- Añadir `status` a `MetricTrace` en `contracts.py`, opcional para poder leer informes antiguos. `MetricTrace` pertenece a la aplicación, así que el contrato publicado no cambia.
- Sustituir los `Missing("texto")` por un motivo con código y texto. `missing_reason` conserva la frase.
- Crear `applicability.py` con las reglas y su versión.
- Actualizar `renderFundamentals` en `frontend/holdings.js`.

| Situación | Indicadores no aplicables | Cómo se detecta |
|---|---|---|
| Banca y seguros | Los tres márgenes operativos, EV, EV/EBITDA, deuda neta/EBITDA, cobertura, deuda/patrimonio, liquidez y prueba ácida | Código SIC de la SEC, contrastado con partidas propias del sector |
| Pérdidas | PER histórico | BPA menor o igual que cero |
| Patrimonio negativo | Precio/valor contable y deuda/patrimonio | Patrimonio menor o igual que cero |
| EBITDA negativo | EV/EBITDA y deuda neta/EBITDA | EBITDA menor o igual que cero |
| Sin deuda | Cobertura de intereses | Deuda e intereses confirmados como cero, no ausentes |

ESEF no trae sector. Para esos emisores, la regla se apoya en las partidas del balance. Ante la duda, `not_found`.

**Salida:** ningún indicador vacío queda sin código y un banco muestra «8 de 10 aplicables», no «8 de 20».

### F3 · Fuentes e identidad (grande)

| Cambio | Dónde |
|---|---|
| Resolver CIK y LEI siempre, y conservar los dos | `pipeline.py`: `resolve()` |
| Pasar a ESEF cuando la SEC no tenga cuentas o estén caducadas | `pipeline.py`: `_accounts()` |
| Seguir el CIK anterior de un emisor (Exxon) | `pipeline.py`, con una tabla de sucesión revisada a mano |
| Reconocer más conceptos de beneficio para fijar el ejercicio (Booking) | `facts.py`: `PROFIT_CONCEPTS` |
| Resolver por símbolo y plaza cuando falta el ISIN | `resolve()`: OpenFIGI con plaza, más una tabla local de símbolo + MIC → ISIN |
| Admitir el precio de EODHD ya guardado | `EXCLUDED_PRICE_PROVIDERS` y su prueba `test_snapshot_price_is_used_unless_paid_or_simulated` |
| Convertir cualquier divisa que publique el BCE, cruzando por EUR, y normalizar GBX | `market_data/ecb.py` y `_quote()` |
| Admitir preferentes y otras clases con derechos económicos | `EQUITY_TYPES`, con casos reales en las pruebas |
| Guardar sin caducidad los informes ESEF y avisar si el último no tiene JSON | `sources.py`: `CaptureStore`, `esef_filing()` |
| Calcular los ADR con su equivalencia | Tabla revisada al principio; lectura del 20-F o el F-6 después |

La tabla de símbolos se genera a partir de FinanceDatabase, que tiene errores puntuales. Una coincidencia múltiple se sigue rechazando.

**Salida:** Inditex y CaixaBank llegan a cuentas ESEF, y BBVA importada desde el CSV de Investing.com queda identificada.

### F4 · Cobertura de datos (mediana)

- Ampliar etiquetas de intereses, deuda, patrimonio, efectivo y amortizaciones, por orden de impacto.
- Derivar el número de acciones como beneficio de la dominante ÷ BPA básico, solo si falta el recuento y con nota. No usarlo para `diluted_shares_growth`.
- Usar el concepto estándar al que está anclada una etiqueta propia, si el informe lo indica.
- Elegir el valor más preciso cuando dos cifras solo difieren en el redondeo.
- Revisar las 93 empresas del S&P 500 a las que solo les falta el margen bruto y decidir cuáles son `not_disclosed`.

**Salida:** 325 empresas del S&P 500 resueltas o más, sin que ningún caso de F1 vuelva a fallar.

### F5 · Medición y lista blanca (mediana)

- Añadir `python -m app.fundamentals.coverage`, que recorre una lista de emisores y guarda el estado de cada indicador.
- Calcular el nivel de cada acción y mostrarlo en la cartera. Las posiciones de nivel 3 siguen visibles.
- Medir el IBEX 35 con ESEF, que quedó pendiente porque el servicio no respondió.
- Contrastar a mano 30 emisores con su informe oficial: grandes y pequeños, un banco, una preferente, un ADR, una empresa en pérdidas y una con desdoblamiento reciente.

| Nivel | Condición |
|---|---|
| 1 | Pertenece a un índice admitido y tiene los 20 resueltos |
| 2 | Pertenece a un índice admitido, tiene cuentas vigentes y le falta el consenso u otro dato |
| 3 | El resto |

Hasta F6 no habrá acciones en el nivel 1. La pantalla debe distinguir las que solo esperan el consenso.

**Salida:** informe de cobertura repetible y diferencia inferior al 2 % frente a las cuentas oficiales en los 30 emisores.

### F6 · Consenso de analistas (mediana)

1. Probar Business Quant con 20 empresas, 10 estadounidenses y 10 extranjeras. Comprobar divisa, cierre de ejercicio y los dos años previstos.
2. Si pasa la prueba, sustituir a Alpha Vantage como primera opción y dejar esta de respaldo.
3. Guardar cada previsión con su fecha y reutilizarla varios días, para no gastar la cuota.
4. Marcar `not_applicable` el PER previsto con beneficio esperado negativo, y el PEG sin crecimiento esperado.
5. Decidir con esos datos si hace falta un proveedor para Europa. EODHD es el primer candidato.

**Salida:** hasta 359 empresas en el nivel 1. Es un máximo teórico; la prueba dirá la cifra real.

## 5. De cada hallazgo a su fase

| Hallazgo | Fase |
|---|---|
| Desdoblamientos, deuda parcial, bonos NIIF, EBIT deducido | F1 |
| Huecos sin clasificar, banca tratada como fallo | F2 |
| Fuentes excluyentes, cambio de CIK, Booking, posiciones sin ISIN | F3 |
| Precio de EODHD, divisas, tipos de acción, ADR, caché ESEF, informe sin JSON | F3 |
| Etiquetas de intereses, deuda y patrimonio; redondeos; número de acciones | F4 |
| ESEF sin medir, exactitud sin comprobar | F5 |
| Cuota de Alpha Vantage y consenso | F6 |

## 6. Decisiones que necesita el equipo

| Decisión | Antes de | Recomendación |
|---|---|---|
| Usar el precio de EODHD en los fundamentales | F0 | Sí. Ya está en la valoración. Las condiciones de uso en equipo siguen pendientes en el ADR 0001 |
| Incluir los arrendamientos en la deuda con NIIF | F1 | Sí, para que deuda y EBITDA sean coherentes |
| Tratar «no publicado» como resuelto | F2 | Sí, si se ha comprobado y se muestra. Suma hasta 93 empresas del S&P 500 |
| Índices admitidos | F5 | S&P 500, IBEX 35, CAC 40, AEX y FTSE 100 |
| Aceptar el IBEX en 18 de 20 | F6 | Sí en la primera versión |
| Uso interno o con clientes | F6 | Decidir antes de contratar: cambia la licencia |

Conviene acordar también con Inteligencia cómo recibirá los estados. `not_applicable` no es una mala señal y `not_found` no permite sacar conclusiones.

## 7. Riesgos

| Riesgo | Respuesta |
|---|---|
| filings.xbrl.org deja de responder | Estado `source_unavailable`, caché sin caducidad y adaptador europeo aislado para pasar a ESAP cuando abra, en julio de 2027 |
| Una regla de sector oculta un fallo propio | Las reglas se versionan y F5 lista los `not_applicable` por sector para revisarlos |
| Más etiquetas traen valores mal interpretados | Contraste manual de F5 y comparación con la versión anterior antes de cada PR |
| La prueba de consenso no cubre empresas extranjeras | El nivel 1 queda en empresas estadounidenses y se reabre la decisión del proveedor |

## 8. Fuera de este plan

- Últimos doce meses con cuentas trimestrales.
- Lectura del informe original para empresas con varias clases de acciones o con financiera propia.
- Conectores de Japón, Corea y otros registros nacionales.
- ETF, fondos y comparables.

## 9. Cierre de cada PR

- Pasa la suite completa, con pruebas nuevas para cada cambio y sin salir a la red.
- La prueba en vivo se anota aparte, con fecha y emisores.
- Si cambian los resultados, sube `DEFINITIONS_VERSION` y se actualiza `docs/fundamentales/PLAN_Y_DEFINICIONES.md`.
- Se actualiza el estado en `AGENTS.md`.
