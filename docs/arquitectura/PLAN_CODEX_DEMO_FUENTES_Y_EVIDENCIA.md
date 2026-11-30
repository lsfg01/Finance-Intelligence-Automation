# Plan de desarrollo para Codex · Fuentes, noticias y evidencia de cartera

**Finance Intelligence Automation · Demo determinista · Revisión del 30 de noviembre de 2026**

El diseño inicial partió del commit [`d484db9`](https://github.com/lsfg01/Finance-Intelligence-Automation/commit/d484db98a1027041c430ef0b88f1e211e5f9aaf9). El registro de ejecución recoge la verificación hasta F4A en `feat/fuentes-evidencia`. F4B queda pendiente de coordinación con el responsable de inteligencia. [Acuerdo del proyecto sobre la integración compartida](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/ebd3326102763ec22b9cd54372fb1cf932d48df0/docs/arquitectura/PLAN_ARQUITECTURA.md#L158)

## Registro de ejecución

Rama `feat/fuentes-evidencia`. Estado inicial limpio. Base `631416b7a86b15d1f94a75c9a75e1528f45ac7fa`.

| Hito | Estado | Referencia de trabajo | Comando y resultado | Prueba observable | Siguiente paso |
|---|---|---|---|---|---|
| F0 | Verificado | Rama de trabajo, prueba `test_sources_baseline_import_refresh_analyze_original` | Comando enfocado de F0: 13 iniciales y 14 al cierre. Suite: 114 iniciales y 115 al cierre. | Importar y refrescar producen 2 valoraciones de las mismas posiciones y 0 trabajos/0 informes. El worker produce 1 trabajo completado y 1 informe de la valoración CSV con DOC-DEMO-001 y 20 SPY, 5 MSFT y 10 NVDA. El lector I0 abre su sobre v1.1 y el informe importado se relee idéntico. | F1 |
| F1 | Verificado | `backend/app/news/contracts.py`, ejemplos `evidence_bundle_v1_*.json` y lector de inteligencia | Comando enfocado de F1: 31 aprobadas. Suite: 126 aprobadas. | La muestra genera una tarjeta con Microsoft y NVIDIA. El paquete vacío devuelve cobertura y ninguna tarjeta. Un ID de posición con forma válida para el esquema se rechaza porque no existe en el snapshot. | F2 |
| F2 | Verificado | `backend/app/news/{sources,store,ingestion,routes}.py` | Comando enfocado de F2: 7 aprobadas. Suite: 131 aprobadas. | Dos PUT concurrentes devuelven 200 y 409. Tras reiniciar sigue la versión ganadora. Un fallo en la segunda página deja intactos documentos y cursor. El reintento deduplica, una corrección conserva la versión anterior y la migración doble preserva informe y valoración. | F3 |
| F3 | Verificado | `backend/app/news/{relevance,selection}.py`, `docs/ejemplos/composicion_spy_simulada.json` | Comando enfocado de F3: 12 aprobadas. Suite: 139 aprobadas. | Con K=2 aparecen D01/D02 y D03 por fecha de publicación. D04 asciende con K=3. Sin Investing quedan D03 y D04. El empate conserva orden y razones con entrada invertida. NVIDIA obtiene vínculo por SPY solo con composición admisible. Un sellado previo a la corrección conserva el título original. | F4 |
| F4A | Verificado | Rama `feat/fuentes-evidencia` sobre `bb0349f`. `backend/app/news/jobs.py` y `tests/test_news_history.py` | Pruebas enfocadas F0–F4A: 67 aprobadas. Suite offline: 146 aprobadas. | S1 y S2 se sellaron para la misma cartera y valoración. Tras reiniciar, S1 devolvió exactamente la misma respuesta HTTP y auditoría. La base de la prueba mantuvo 0 trabajos de análisis y 0 informes. El reintento tras un fallo de sellado dejó un solo manifiesto. | F4B |
| F4B | Pendiente de coordinación | `AGENTS.md` y sección «Trabajo en componentes compartidos» del plan de arquitectura | Pendiente | **Analizar cartera** consumirá exclusivamente la selección sellada que se veía al pulsar y vinculará su ID al informe. | Acordar la integración con el responsable de inteligencia |
| F5 | Bandeja verificada en navegador | Rama `feat/fuentes-evidencia` sobre `b1156e3`. `frontend/news.js` y `checks/browser/test_sources_dashboard.py` | Navegador: 4 aprobadas. Suite offline: 146 aprobadas. | A 390 px se verificó el acceso al selector, la importación del CSV y la reapertura de S1 después de S2. Se probaron la recuperación tras una petición de cartera bloqueada y la recarga tras un fallo de inicio de scripts. | Repetir el recorrido combinado de F5 tras F4B |
| F6 | Verificado en vivo para Microsoft. Integración simulada verificada para Microsoft y NVIDIA | Rama `feat/fuentes-evidencia` sobre `22fd245`. `backend/app/news/edgar.py` y `tests/test_news_edgar.py` | Enfocadas: 11 aprobadas. Suite offline: 153 aprobadas. Navegador: 4 aprobadas. Consulta al endpoint de Microsoft: HTTP 200. | El 30 de noviembre de 2026 a las 01:43:44 UTC, EDGAR devolvió MICROSOFT CORP, CIK 0000789019, con el 8-K `0001193125-26-448357`. En simulación se comprobó la deduplicación, la enmienda y la recuperación por CIK. | F7 offline |
| F7 | Evaluación offline verificada. Cierre integral pendiente de F4B | Rama `feat/fuentes-evidencia` sobre `4a231e5`. [Acta y protocolo](ACTA_F7_FUENTES.md) | Evaluación: 4 aprobadas. Suite offline: 157 aprobadas. Chromium: 4 aprobadas. | Con 48 publicaciones, reglas + NLP obtuvo 10/10 de precisión top 5 y 10/11 de cobertura directa antes de K en la reserva. Ticker obtuvo 3/10 y 3/11. | Contrastar etiquetas con el gestor y completar la aceptación del análisis tras F4B |

F0 usó Python 3.14.4 del entorno `.venv`, SQLite temporal y `INTELLIGENCE_PROVIDER=mock`. El directorio temporal predeterminado dio 8 errores de permisos al preparar las pruebas, con 5 aprobadas. Se repitieron con `--basetemp` único bajo `.local` y `-p no:cacheprovider` para la caché local restringida. Persiste un aviso de deprecación de Starlette. La prueba nueva bloquea conexiones externas y permite los sockets loopback internos de asyncio.

F3 añadió al contrato independiente el tipo de activo de la posición para comprobar que las rutas de composición apunten a fondos. El esquema publicado incluye el campo opcional y la suite verifica ambos JSON de intercambio. Las reglas usan alias explícitos del escenario, sujetos en titulares y participantes con marcadores ES/EN. Los recuentos y descartes de selección quedan en el resultado de auditoría de la aplicación. En el CSV de referencia, SPY se marca sin componentes identificados. El ejemplo lateral es ficticio y conserva su fuente y sus cortes. La suite completa también aprobó 139 pruebas con conexiones TCP limitadas a loopback.

El 30 de noviembre se repitieron los comandos enfocados de F0–F3, con 14, 31, 7 y 12 pruebas aprobadas. La suite completa volvió a aprobar 139. Todas las ejecuciones limitaron las conexiones a loopback. En Windows, `PYTEST_ADDOPTS` interpretó la barra inversa de la ruta relativa de `--basetemp` como escape y dejó directorios `.localpytest-*` en la raíz. Se limpiaron los temporales de estas ejecuciones. La repetición pasó `--basetemp .local/pytest-news-<id>` como argumentos directos y desactivó la caché con `-p no:cacheprovider`.

La base indicada en el plan era `d484db9`. `631416b` añade el CSV nativo en inglés y amplía su aceptación. El escenario A1–A10 conserva `tests/fixtures/investing_holdings_demo_25112026.csv` como entrada de tres posiciones. Para fuentes y ranking, inicio excluido 20 de noviembre de 2026 a las 10:00 UTC, corte incluido 27 de noviembre a las 10:00 UTC y reloj de sellado a las 10:05 UTC. Las entradas y salidas esperadas por caso están en la sección 8. El reloj de la prueba de cartera F0 permanece a las 12:00 UTC para reproducir su fixture existente.

La verificación de F4A ejecutó juntas las pruebas enfocadas de F0–F3, `tests/test_news_worker.py` y `tests/test_news_history.py`, además de la suite completa. Usó SQLite temporal, reloj inyectado, adaptadores simulados y conexiones TCP limitadas a loopback. La prueba `test_s1_survives_s2_and_application_restart_without_analysis` cerró la aplicación tras preparar S2, reabrió la misma base y bloqueó la ingesta y el selector durante las lecturas.

- S1 `ede8f2c5-b9aa-4b4c-8ebf-d3ed7c66610b`, orden D01/D02 → D03 y versiones `5ca1a17f8582…`, `613c1a7a34fa…` y `8e0793d2716c…`. La respuesta HTTP antes y después del reinicio tuvo SHA-256 `9df997e7b4945d2e90517cf61938cd7fdd70e88ad9aa31d9d9b06df1acca6104`. El JSON exportado de la prueba se validó con `read_evidence`. [Paquete S1](../ejemplos/evidence_bundle_v1_f4a_s1.json)
- S2 `fa2f2575-ad0f-4b78-95ea-2478bcc59ceb`, orden D03 → D01/D02 tras cambiar la prioridad y capturar la corrección de D01, versión `d279b16f6034…`.

### F8. Identidad de cartera

Rama `feat/f8-identidad-noticias`, creada desde `main` en `9e16521`. F8A añade referencias opcionales por posición y versión a los snapshots. Conserva el símbolo de origen junto al normalizado cuando se aplica una convención de plaza, como `AAPL.O` en Nasdaq. Conserva el punto de clase de `ORBX.B`. El ISIN, la plaza y el identificador del proveedor tienen campos propios. Las carteras anteriores recuperan el nombre, la etiqueta y la plaza que se guardaron en la importación, o el identificador y símbolo que constan en la clave histórica de Alpaca. Una referencia ausente queda sin valor.

F8B construye alias desde la cartera y fija las correspondencias EDGAR antes de calcular las ventanas por CIK. El worker guarda una copia del directorio por huella SHA-256. La solicita al resolver un emisor que carece de correspondencia local y la reutiliza entre carteras durante 24 horas. Microsoft y NVIDIA conservan las correspondencias locales de la demo. La auditoría registra la huella, la procedencia de cada CIK y las posiciones sin alias ni CIK. El contrato público de evidencia sigue en v1 y registra la revisión 2 de los alias para las selecciones nuevas. [Directorio de la SEC](https://www.sec.gov/files/company_tickers_exchange.json) · [Activación del conector](#f6-conector-opcional-sec-edgar)

El recorrido de navegador importó `tests/fixtures/f8_holdings.csv`, habilitó las dos fuentes en **Configurar fuentes** y pulsó **Actualizar noticias** sobre la valoración del CSV. La bandeja `241297a7-6309-4d30-8e67-802ff9b1d6da` mostró cuatro tarjetas, con citas literales de Apple y Orion y citas de los CIK `0000320193` y `0001234567`. Tras recargar se abrió el mismo ID. Chromium se ejecutó mediante Playwright con el canal Chrome instalado y Uvicorn, worker y SQLite locales. El directorio, las presentaciones y los titulares de la prueba fueron simulados. La comprobación del expediente de Apple en vivo queda pendiente.

La suite aprobó 165 pruebas con `python -m pytest -q -p no:cacheprovider --basetemp .local/pytest-f8-<id>`. Las cinco pruebas de `checks/browser/test_sources_dashboard.py` aprobaron en Chrome. La prueba histórica abre el paquete sellado de F4A y comprueba que conserva exactamente el mismo contenido. F9 parte de esta resolución de emisores para obtener un titular respaldado por texto del expediente.

### F9. Titulares con evidencia literal

La implementación parte de `a3f4ea8` en `feat/f8-identidad-noticias`. SEC EDGAR recupera el documento principal de los 8-K y 8-K/A admitidos y, cuando lo identifica inequívocamente, un anexo de prensa del mismo expediente. Prefiere el encabezado informativo del emisor. Si el apartado 5.02 acredita una sola acción de nombramiento, restitución, elección, dimisión o jubilación, el selector puede elaborar un titular en inglés y mostrarlo con esa indicación. Cuando falta una cita suficiente, conserva el texto genérico del formulario.

La política de fuente v2 admite un encabezado o un pasaje breve por expediente. Conserva el texto original con el espaciado del HTML normalizado, la sección, el enlace, la huella SHA-256 y la fecha de captura. Guarda la fecha del hecho cuando una declaración explícita la vincula al titular. Si la fecha procede del documento principal y el titular procede del anexo, conserva ambos orígenes. El enriquecimiento tiene un presupuesto separado de la consulta de metadatos y se intenta para hasta cuatro expedientes recientes por emisor y actualización. La selección entrega el pasaje y su localizador mediante el contrato de evidencia v1. Las selecciones pendientes con la política v1 se procesan con metadatos y las bandejas selladas conservan su contenido.

La ficha oficial confirma que el expediente `0001045810-26-000090` se presentó el 23 de noviembre de 2026 y que el hecho ocurrió el 22 de noviembre. El recorrido en Chrome, desde **Actualizar noticias**, reprodujo el titular de restitución de Jensen Huang, las fechas y el enlace al anexo 99.1. La bandeja `5de8c7cc-4cea-4fa9-b875-fab7dd34684c` se reabrió tras recargar. El worker usó un transporte simulado en esta prueba. La verificación en vivo del worker queda pendiente porque requiere enviar el contacto local configurado en el encabezado `User-Agent`. [Índice oficial](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000090/0001045810-26-000090-index.html) · [8-K](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000090/nvda-20261122.htm) · [Anexo 99.1](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000090/nov23pressrelease.htm)

La suite offline aprobó 173 pruebas con `python -m pytest -q -p no:cacheprovider --basetemp .local/pytest-f9-<id>`. Las seis pruebas de `checks/browser/test_sources_dashboard.py` aprobaron en Chrome. Las pruebas de F9 cubren también un nombramiento distinto en el apartado 5.02, el metadato de respaldo con un anexo inaccesible y la relectura del histórico.

## 1. Resultado que debe poder ver el inversor

El inversor importa la cartera, configura sus fuentes y pulsa **Actualizar noticias**. Puede revisar qué publicaciones se han seleccionado, su orden y el motivo de inclusión. **Analizar cartera** utiliza la bandeja sellada que se muestra y la valoración visible. El informe permite reabrir esa misma evidencia. Para incorporar noticias posteriores, el inversor vuelve a **Actualizar noticias** y obtiene otra selección.

| Pregunta | Responsable | Resultado verificable |
|---|---|---|
| ¿Qué ha entrado en el corpus y con qué cobertura? | Fuentes e ingesta | Sección consultada, modo de acceso, versión de la publicación, fechas y resultado de cada intento. |
| ¿Qué aparece, en qué puesto y por qué queda otra noticia fuera? | Motor de selección | Vínculo documental con la cartera, evidencia literal o estructurada, regla de orden y motivo del descarte dentro del universo permitido. |
| ¿Qué exposición está demostrada por las tenencias? | Dominio de cartera | Identidad de posición, componente y peso conocido con fecha y procedencia. La selección consume estos datos. |
| ¿Qué puede implicar el hecho para los mercados o para mi cartera? | Inteligencia | Interpreta los artefactos que la aplicación entrega y puede decidir o abstenerse. El consumidor financiero de prueba de la cartera importada calcula hoy su salida a partir de la valoración. F4B verificará la entrega de la evidencia. |

La misma frontera rige para una futura incorporación de IA. Un clasificador podría proponer la entidad mencionada o su papel en el texto. La interpretación de consecuencias, el sentimiento de mercado y las propuestas de inversión pertenecen a inteligencia.

### Mapa de hitos

| Hito | Punto de control que deja disponible | Estado de la revisión |
|---|---|---|
| F0 | Base reproducible y casos esperados | Verificado según el registro local |
| F1 | JSON, validador y consumidor mínimo | Verificado según el registro local |
| F2 | Configuración persistente e ingesta simulada | Verificado según el registro local |
| F3 | Top determinista explicable | Verificado según el registro local |
| F4A | Preparación, sellado y lectura por `selection_id` en Fuentes | Verificado según el registro local |
| F4B | Entrega de la selección visible a análisis y vínculo con el informe | Pendiente del acuerdo con el responsable del consumidor |
| F5 | Bandeja operable tras F4A y recorrido de análisis tras F4B | Bandeja verificada. Recorrido de análisis pendiente de F4B |
| F6 | Conector EDGAR comprobable de forma aislada | Verificado en vivo para Microsoft |
| F7 | Evaluación reproducible y entrega a inteligencia | Evaluación offline verificada. Cierre integral pendiente de F4B |

## 2. Qué se congela y cuándo

| Acción | Comportamiento comprobado en la base | Comportamiento previsto en la demo |
|---|---|---|
| **Importar cartera** | Al confirmar el CSV se guardan posiciones, lotes y valoración de origen. Reimportar el mismo archivo en la misma cuenta es idempotente. | Cero consultas editoriales y cero trabajos de análisis. |
| **Actualizar precios** | Un refresco satisfactorio guarda otra valoración de la misma versión de posiciones. | Sigue siendo una acción secundaria de mercado. Cero consultas editoriales. |
| **Guardar fuentes** | La base parte de un documento ficticio inicial en SQLite. | Se guarda una versión de las preferencias de fuentes del usuario. Guardar preferencias no provoca consultas externas. |
| **Actualizar noticias** | Nueva acción dentro de la vista de noticias. | Fuentes recupera, filtra, ordena y guarda la selección para la cartera y valoración elegidas. Publica el `selection_id` cuando el paquete está sellado. Cero informes financieros. |
| **Analizar cartera** | `create_run` toma los documentos disponibles en SQLite en los recorridos históricos. | En el recorrido con evidencia, la aplicación vincula el trabajo a la cartera, valoración, perfil y `selection_id` visibles. El worker lee el paquete por ID y conserva el vínculo en el informe. Cero consultas a fuentes y cero ejecuciones del selector. |

**Ejemplo.** El inversor pulsa **Analizar cartera** con la versión P1, la valoración V1 y la selección sellada S1 en pantalla. Mientras el trabajo espera, otro refresco guarda V2 o genera S2. Tanto el consumidor como la lectura posterior del informe reciben P1/V1/S1 y la versión de perfil fijada al solicitar el análisis. S2 puede utilizarse en otro análisis cuando sea la selección visible para la valoración elegida.

**Comprobación realizada para preparar este plan.** En una base SQLite temporal, con el CSV del repositorio, el modo de precios simulado y las conexiones de red bloqueadas, importar y refrescar dejaron 0 trabajos y 0 informes. Analizar la valoración original después del refresco produjo 1 trabajo y 1 informe con `DOC-DEMO-001`, 20 SPY, 5 MSFT y 10 NVDA. La base contiene dos recorridos. I0 usa `AnalysisEnvelope` v1.1. La cartera importada usa `PortfolioAnalysisView` v1 y el consumidor de prueba. El acta anterior registra 113 pruebas superadas. La comprobación de esta planificación fue el recorrido API/worker descrito. [Guía del proyecto](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/AGENTS.md) · [Persistencia y cola](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/backend/app/db.py) · [Acta del CSV](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/docs/historico/cartera/CIERRE_DEMO_INVESTING.md)

## 3. Alcance, acceso y decisiones iniciales

- Demo local de un usuario, con **FastAPI, Pydantic, SQLite, el worker y el dashboard existentes**. La selección funciona sin modelos, claves de IA ni servicios de búsqueda. Python resuelve alias, segmentación, contexto y reglas ES/EN. Los extractos se muestran en el idioma original y los motivos de selección en español.
- Cuatro preferencias iniciales editables. Cada fuente se puede activar o desactivar, acotar por sección y tipo, y priorizar. Los temas son de adhesión expresa. Añadir una fuente soportada la incorpora al catálogo del usuario. Una URL nueva puede guardarse para lectura manual, con estado visible y cero peticiones automáticas hasta disponer de adaptador y permiso.
- La **demo editorial offline** usa publicaciones de redacción propia. Las cuatro marcas identifican la configuración de referencia del inversor. Cada muestra se rotula «Simulada» y tiene un detalle local. El enlace a la sección real se distingue del enlace a la publicación. La capacidad efectiva de recuperar, conservar, mostrar o citar un campo la define la política del adaptador, independientemente del interruptor de preferencias.
- **SEC EDGAR** es el conector real propuesto para validar esta primera arquitectura. Se entrega con transporte simulado en las pruebas y opción de consulta en vivo desactivada al inicio. Es una quinta fuente independiente y explícita. Una caída de la SEC o la falta de autorización editorial para alguno de los cuatro medios no impide mostrar ni evaluar la demo offline.
- El punto de partida propuesto es un máximo de cinco resultados, prioridades iguales y una primera ventana de siete días. Guardar dichos parámetros y las versiones de reglas y vocabulario en el paquete. La evaluación de F7 orientará cualquier cambio.

| Preferencia inicial | Sección de referencia | Modo inicial |
|---|---|---|
| Citadel Securities | Market Insights | Muestra macro o de estructura de mercado y enlace a la sección. [Sección](https://www.citadelsecurities.com/news-and-insights/market-insights/) · [Condiciones](https://www.citadelsecurities.com/terms-of-use/) |
| Andreessen Horowitz | News & Content, con artículos y anuncios de inversión diferenciados | Muestra de contenido editorial o de inversión y enlace. [Sección](https://a16z.com/news-content/) · [Condiciones](https://a16z.com/terms-of-use/) |
| Sequoia Capital | Stories, con filtro Perspective | Muestra de tesis editorial y enlace. [Sección](https://sequoiacap.com/stories) · [Condiciones](https://sequoiacap.com/legal) |
| Investing.com | Noticias y análisis como tipos distintos | Muestra de noticia propia o sindicada y enlace. La integración editorial se contrastará con el canal de suministro y sus condiciones. [Suministro de noticias](https://www.investing.com/webmaster-tools/real-time-news-feed) · [Condiciones](https://cdn.investing.com/about-us/terms_and_conditions.pdf) |

## 4. Contrato de evidencia que desarrollará Codex

El contrato propuesto, `EvidenceBundleV1`, es un objeto tipado, independiente de SQLite, que un consumidor puede validar a partir de JSON. La versión de cartera y el informe tienen sus propias identidades. Un mismo paquete puede alimentar más de un análisis explícito compatible.

| Parte | Mínimo que debe conservar |
|---|---|
| Identidad y alcance | `schema_version`, `selection_id`, cartera, versión y `valuation_id`, versión y contenido efectivo de la configuración, ventana UTC, K, versiones de reglas, catálogo de alias, política y composición usada. El informe añade `run_id` y versión de perfil. |
| Tiempo y cobertura | Hora de petición, límite de publicación, hora de sellado, intentos por fuente/sección, modo, intervalo cubierto, contadores, errores y lagunas. Distinguir «consulta correcta sin novedades», «solo enlace», «fallo parcial» y «fuentes desactivadas». |
| Documentos | Identidad lógica estable y versión inmutable, fuente y sección, editor que distribuye y autor/agencia de origen cuando consten, URL canónica autorizada o referencia local, clase de contenido, origen simulado/externo, idioma, publicación, captura, hecho si consta y hash de los campos permitidos. Una corrección crea otra versión. |
| Evidencia de selección | Referencia a versión documental, campo, fragmento literal o valor estructurado verificable. Para texto, guardar posiciones de inicio y fin sobre el campo original o un identificador inequívoco de fragmento. Para registros oficiales, conservar el campo de origen. El localizador debe resolver contra los datos congelados y respetar el permiso del campo. |
| Relación con la cartera | Entidad resuelta y regla aplicada, `position_id` del snapshot cuando exista una ruta a posición, tipo directa/por composición/temática, papel en el texto y evidencia. La ruta indirecta añade identificador, fecha y procedencia de la composición. El tema puede tener `position_id` vacío y debe estar en las preferencias. |
| Orden y auditoría | El paquete entrega grupos seleccionados, procedencias, coincidencias por posición, puesto, clave de orden y motivo legible. Una auditoría interna enlazada por `selection_id` conserva el universo permitido, los descartes y sus causas. El gestor puede inspeccionar el primer resultado fuera del top. Inteligencia recibe el top y la cobertura. |

**Tiempo.** Al aceptar **Actualizar noticias** se fijan cartera, valoración, preferencias, periodo y versiones de las reglas. En una consulta actual `T0` es el límite para la publicación y `Ts` el instante posterior en que termina la preparación y se sella la evidencia. Una pieza publicada antes de `T0` puede recuperarse entre `T0` y `Ts`. Se admite si su publicación cae en la ventana (inicio excluido, fin incluido) y la captura es anterior o igual a `Ts`. Para el mismo documento elegir una única versión elegible sobre la lista de versiones efectivamente admitidas por ese intento. La fecha del hecho puede faltar o referirse a un evento anunciado para el futuro. Una ventana manual filtra por publicación. El análisis tiene su propio instante de petición `Ta`. Una selección apta para el análisis ya está sellada a esa hora (`Ts ≤ Ta`). Para reconstruir lo que conocía una ejecución anterior, se abre su paquete sellado. Los escenarios offline usan un reloj inyectado y visible que permite repetirlos en cualquier fecha.

**Límites de compatibilidad.** `EvidenceRef` de inteligencia v1.1 admite `title` o `summary` y comprueba coincidencia literal. Una cita de un resumen acredita lo que dice ese resumen. El paquete nuevo identifica explícitamente texto original autorizado, metadato de la fuente o muestra. La aplicación publicará una proyección compatible donde se pueda representar fielmente. Los metadatos sin resumen se entregan mediante el nuevo contrato, sin fabricar un `summary`. Los campos nuevos se colocan en un recurso o envoltorio versionado, fuera de los objetos estrictos ya publicados. En F4B, `queued_at` es la hora de encolado del análisis y `Ts` es el corte de la bandeja elegida. Cuando se use `AnalysisContext.as_of`, comprobar publicación y captura contra ese corte de contexto y respetar los cortes ya contenidos en el paquete. [Contrato de inteligencia](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/docs/inteligencia/CONTRATO_DATOS_UNIFICADO.md) · [Entrada de la cartera importada](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/backend/app/intelligence/portfolio_test.py)

**Ejemplo de una relación dentro del paquete.** El campo congelado `title` de la muestra D01-v1 dice «Microsoft presenta novedades de Azure». Los índices de texto son de base cero, con el final excluido. La identidad financiera procede del catálogo.

```json
{
  "document_version_id": "D01-v1",
  "relation": "direct",
  "issuer_id": "MICROSOFT",
  "instrument_id": "A02",
  "reason_code": "issuer_is_subject_in_title",
  "evidence": {
    "kind": "fixture_text",
    "field": "title",
    "start": 0,
    "end": 9,
    "excerpt": "Microsoft"
  }
}
```

La prueba de contrato debe validar la cita y comprobar con el catálogo y el snapshot que A02 pertenece a la cartera. La prueba de selección debe justificar el papel de la empresa en la oración. Una coincidencia literal por sí sola solo demuestra que ese texto está presente.

## 5. Orden determinista de la primera versión

1. Acotar por fuentes/secciones activas, modo de acceso, permisos, tipo de contenido y ventana. Operar sobre una lista explícita de versiones documentales. Guardar recuentos por etapa. En una fuente desactivada se registra que se omitió, sin consultar su contenido para esa ejecución.
2. Extraer menciones mediante normalización de mayúsculas, acentos y límites de palabra, nombres y alias ES/EN. Usar identificador estable de emisor/instrumento y, cuando corresponda, ticker y plaza. Conservar la correspondencia con el texto original. El ticker inglés `SPY` requiere contexto financiero o metadatos de instrumento. Una mención incidental y una identidad ambigua tienen motivo de descarte. Resolver por instrumento los activos sin emisor, por ejemplo una criptomoneda. Un instrumento importado sin identidad suficiente se señala como cobertura pendiente. La mera mención de una gestora no vincula sus fondos.
3. Construir relaciones directas cuando hay sujeto o participante documentado. Para ETF/fondos, consultar únicamente componentes identificados y fechados, admisibles según el corte de la valoración. La base I1 guarda `known_weight`, pero no identifica a qué empresas corresponde. Usar un snapshot lateral de componentes con procedencia y pesos opcionales para la demostración indirecta. Validar que pertenece al fondo y a los cortes de la vista. El CSV de SPY por sí solo mantiene exposición indirecta desconocida. [Modelo de composiciones](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/backend/app/portfolio/models.py) · [Cortes de la vista](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/backend/app/portfolio/analysis_view.py)
4. Enlazar por tema solo si el usuario lo eligió y el documento contiene un concepto o sinónimo admitido. Un texto sobre centros de datos puede entrar como contexto aunque no identifique un emisor. Conservar el término que activó la regla. Si una noticia tiene dos rutas válidas, conservar ambas y ordenar por la de mayor prioridad.
5. Deduplicar por identificador del proveedor, URL canónica o contenido idéntico. Agrupar piezas distintas de un mismo hecho solo con referencia común comprobable o una regla conservadora sobre entidad, tipo de hecho y fecha. Guardar qué regla las unió y distinguir un comunicado republicado de una opinión editorial independiente. En caso de duda, mantener entradas separadas.
6. Después de los filtros, ordenar de forma lexicográfica por clase de relación (directa focal, por composición focal, temática solicitada), fuerza de evidencia dentro de cada clase (identificador estructurado o sujeto del titular antes de participante confirmado en extracto), prioridad de fuente configurada, publicación más reciente y, al final, identificador estable ascendente. Para un grupo, elegir la publicación representante mediante ese mismo orden y conservar el resto como procedencias. El peso monetario de la cartera no participa en el ranking inicial. Un test orquesta la misma entrada en distinto orden de inserción y exige el mismo top y las mismas razones.

Para el tamaño de la demo basta una búsqueda léxica determinista sobre las publicaciones admitidas. FTS5/BM25 puede acelerar la recuperación si un ensayo demuestra que conserva candidatos y orden final. Las cifras de orden representan reglas de relevancia. Cualquier mejora posterior se compara contra esta versión congelada.

## 6. API, almacenamiento y ejecución

Las rutas de Fuentes pertenecen a F4A. Las rutas de análisis e informe se describen como propuesta de F4B para revisión conjunta. Los clientes históricos conservan sus formas de llamada, incluido `AnalysisSelection` con tres campos y el POST sin cuerpo. El nuevo recorrido lleva una referencia explícita a la selección sellada.

| Operación propuesta | Efecto |
|---|---|
| `GET /api/sources` y `GET/PUT /api/sources/config` | Catálogo, capacidades y preferencias versionadas. El PUT incluye la versión esperada. Una edición concurrente obsoleta devuelve 409 y permite recargar la vigente. |
| `POST /api/news/selections` y `GET /api/news/selections/{id}` | Actualizar solo noticias y consultar preparación, cobertura, top o error. La petición devuelve 202 e identificador. El detalle del descarte se consulta en `GET /api/news/selections/{id}/audit` dentro del mismo ámbito. |
| `POST /api/analyses` en el recorrido con evidencia (F4B) | Encola el análisis con la referencia explícita a una selección sellada, la cartera, su valoración y el perfil fijado. Estado en `GET /api/analyses/{run_id}`. |
| `GET /api/reports/{report_id}/evidence` (F4B) | Resuelve la selección de ese informe. El informe histórico sin este contrato conserva la lectura de su propio snapshot documental. |

Ejemplo propuesto para F4B, pendiente de acuerdo sobre la forma exacta del mensaje. `evidence_selection_id` contiene el `selection_id` del paquete que se ve en pantalla. Los marcadores representan identidades ilustrativas. La interfaz conserva la misma `Idempotency-Key` al reintentar la misma petición.

```json
{
  "portfolio_selection": {
    "portfolio_id": "cartera-demo",
    "portfolio_version": 1,
    "valuation_id": "valoracion-del-csv"
  },
  "evidence_selection_id": "S1",
  "profile_version": 4
}
```

En el formato nuevo, el identificador es obligatorio. La aplicación verifica que el paquete esté sellado, autorizado y ligado a la cartera, versión y valoración que constan en la petición. La configuración del paquete es la que se muestra junto a la bandeja. Cuando falta una selección válida, la interfaz ofrece **Actualizar noticias** y el servidor rechaza una solicitud incompleta o incompatible antes de encolar. Una selección sellada con cero noticias sí es una entrada válida y conserva el motivo de la ausencia. Abrir el histórico resuelve el ID guardado.

Cada operación tiene su propia clave de idempotencia. Repetir la misma intención con el mismo cuerpo recupera la misma identidad y reutilizar la clave para otro cuerpo devuelve 409. Un fallo recuperable en Fuentes se reintenta en la preparación de noticias. Un reintento del análisis lee el paquete sellado que ya tenía asociado. Los datos descargados después de un sellado se podrán incorporar en otra selección.

**Persistencia y fallos.** Reutilizar el almacén de cartera. Añadir de forma aditiva preferencias versionadas, versiones documentales, cursor/intentos por canal y partición, peticiones de selección, manifiestos sellados y relación con el informe. Los nombres SQL se adaptan al repositorio. Una versión documental se identifica por origen, identificador estable y hash de los campos que intervienen en identidad, evidencia u orden. Deduplicar entre intentos y conservar versiones anteriores. El manifiesto fija las versiones efectivamente usadas desde caché o admitidas por ese intento, el top, las razones, la configuración y las referencias inmutables necesarias para reproducirlo. La auditoría enlazada contiene los candidatos descartados. La relectura no necesita la red ni el catálogo vigente.

**F4A.** El POST de noticias fija cartera, valoración, preferencias y ventana antes de iniciar la captura. Publicar el manifiesto y el estado sellado en una transacción. La E/S de red se realiza fuera del bloqueo SQLite. Un intento repetido o recuperado después de una interrupción produce como máximo una selección sellada para esa intención. Reutilizar la persistencia y los mecanismos aplicables del módulo de fuentes. El procesamiento de noticias puede demostrarse con sus propias pruebas de servicio.

**F4B.** Al encolar se valida la selección sellada y se fija la asociación con `run_id`, cartera, valoración y versión de perfil. El worker recupera estas referencias y entrega al consumidor la evidencia elegida, en su orden original. En la misma transacción se guarda el informe y su vínculo con la ejecución completada. Un reintento de consumo reutiliza la misma selección. La prueba `python -m app.worker --once` parte de una selección ya sellada.

**Ventanas y cursores.** Conservar por separado el cursor de captura y el límite de novedades entregadas. Una fuente tiene ámbito propio por adaptador, sección y, si consulta por emisor, CIK. Persistir documentos y cursor de captura solo tras éxito completo del ámbito. Fallo de página o límite de descarga implica cobertura parcial y un reintento idempotente. Leer con solapamiento acotado para correcciones o publicaciones tardías. Cuando el adaptador suministre un documento nuevo con publicación anterior al inicio de la ventana, guardarlo con su primera captura y señalarlo como llegada tardía, recuperable en una ventana manual ampliada. Evitar presentarlo como un hecho nuevo dentro de la ventana. Limitar páginas, bytes y tiempo por origen. Un límite alcanzado se refleja en la cobertura. El último límite mostrado solo avanza al entregar la selección satisfactoria de ese ámbito. Una ventana manual relee las versiones elegibles aunque ya estén en caché y no consume las novedades de la vista automática. Una cartera, fuente o partición recién añadida aplica la ventana inicial. Si cambian cartera o filtros, la siguiente acción **Actualizar noticias** vuelve a evaluar el corpus autorizado de la ventana aplicable. Lo ya descargado y elegible se reutiliza.

**Estados observables.** Con al menos un canal consultado correctamente y otro fallido, sellar resultado parcial con su detalle. Si fallan todos los canales consultables, exponer selección fallida, admitir reintento y conservar el último informe. Con todas las fuentes desactivadas o solo de lectura manual, devolver selección vacía con la causa. Un canal que responde correctamente con cero entradas se muestra como consultado. Un fallo del consumidor posterior puede dejar un paquete válido para reintento, pero no publica un informe incompleto.

## 7. Incrementos y pruebas de salida

Cada hito debe poder demostrarse en una rama de trabajo. Los archivos de prueba con prefijo `test_news_` y el recorrido de navegador son entregables **propuestos**. Las pruebas de cartera e inteligencia enlazadas ya existen. A continuación se indica el comando enfocado de cada hito. Al finalizarlo debe pasar también `python -m pytest -q` desde la raíz. En las pruebas offline bloquear la red saliente a proveedores, usar relojes inyectados y bases temporales. El navegador de pruebas solo necesita el servidor local.

### F0. Línea de base y ejemplos de aceptación

**Entrada y trabajo.** Leer `AGENTS.md`, este plan y las rutas de la fase. Registrar `git rev-parse HEAD` y revisar `git status --short` para respetar el trabajo local. Usar Python 3.11+ y el entorno del proyecto. En una instalación nueva, `python -m pip install -e '.[dev]'`. Ejecutar la suite y definir un conjunto mínimo con reloj, ventanas y respuestas esperadas para los casos de la sección 8. Usar base temporal y proveedores simulados.

**Aceptación.** Reproducir importar → refrescar simulado → analizar la valoración original. Comprobar dos valoraciones de las mismas posiciones, cero análisis durante las dos primeras acciones y un informe tras el worker. Un informe I0 anterior sigue legible. Si la rama actual difiere de la base indicada, registrar la diferencia que afecta a las pruebas y adaptar las rutas.

**Prueba.** `python -m pytest -q tests/test_investing_acceptance.py tests/test_worker_intelligence.py tests/test_portfolio_analysis_view.py`. Guardar SHA, comandos, recuentos y resultado inicial. [Prueba E2E del CSV](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/tests/test_investing_acceptance.py)

### F1. Contrato de evidencia y consumidor mínimo

**Entrada y trabajo.** Sobre F0, implementar modelos Pydantic, serialización estable, JSON Schema y un ejemplo pequeño completo. Añadir un consumidor en memoria que valide referencias, reconstruya la tarjeta del ejemplo y devuelva sus identificadores. Compartir con inteligencia el ejemplo mediante el propio repositorio durante la implementación. Acordar cualquier cambio del contrato compartido antes de sustituir un lector existente.

**Aceptación.** JSON → modelo → JSON conserva el significado. Se rechazan versión de contrato desconocida, IDs huérfanos, cita alterada, campo sin permiso, referencia a otra posición y documento que excede los cortes. El ejemplo incluye una noticia con dos activos y otro paquete válido vacío. El esquema publicado coincide con el generado por los modelos. Las validaciones entre campos se ejercitan con Pydantic.

**Prueba.** `python -m pytest -q tests/test_news_contract.py tests/test_intelligence_contract.py tests/test_intelligence_unified.py`. Demostrar al menos un caso inválido que el JSON Schema por sí solo no detecte.

### F2. Configuración e ingesta offline

**Entrada y trabajo.** Sobre F1, implementar catálogo, preferencias versionadas, adaptador de muestras, política de campos, versiones documentales y cursores. Añadir las cuatro secciones iniciales. Preparar fallos controlados por canal y páginas repetidas. Las muestras tienen reloj fijo y fuente de procedencia inequívoca.

**Aceptación.** Cambiar ajustes persiste una nueva versión visible después de reiniciar. Desactivar una fuente genera cero llamadas a su adaptador. Una URL personalizada en modo lectura genera cero peticiones. En los conectores en vivo, validar destino y redirecciones contra el canal permitido. Un enlace externo de un artículo se ofrece para apertura por el usuario. Repetir la captura no duplica versiones. Una corrección conserva el original. Un fallo en la segunda página no pierde novedades ni consume el cursor. Una migración aditiva aplicada dos veces sobre una copia de la base anterior conserva informes y valoraciones.

**Prueba.** `python -m pytest -q tests/test_news_sources.py tests/test_news_ingestion.py tests/test_api.py`. Ejercitar éxito vacío, duplicado, cambio de sección, conflicto concurrente de configuración y reintento tras fallo.

### F3. Relevancia, deduplicación y explicación del top

**Entrada y trabajo.** Sobre F1 y F2, implementar un selector determinista que reciba una cartera congelada, versiones documentales y preferencias. Aplicar las reglas de la sección 5. Añadir el ejemplo separado de composición simulada de SPY y conservar el comportamiento del CSV real. Generar un registro de inclusión, agrupación y exclusión con el primer criterio que decidió cada desempate.

**Aceptación.** Con K=5, el máximo son cinco hechos agrupados para la cartera completa. Cada tarjeta enumera las posiciones y temas pertinentes. Variar K, temas, fuente, idioma o composición produce el cambio esperado de la sección 8. Un artículo sobre dos posiciones ocupa una tarjeta. Un empate produce el mismo orden con inserciones invertidas. Un documento ajeno, ambiguo o sin permiso no genera vínculos. La explicación de un puesto puede citar el criterio que lo sitúa sobre el siguiente.

**Prueba.** `python -m pytest -q tests/test_news_relevance.py tests/test_news_ranking.py tests/test_portfolio_analysis_view.py`. Aislar pruebas de resolución, agrupación, ranking y cobertura indirecta. Comparar el resultado completo salvo IDs de ejecución y horas administrativas.

### F4A. Preparar y sellar la bandeja en Fuentes

**Entrada y trabajo.** Continuar en `feat/fuentes-evidencia` con las implementaciones y el registro de F0–F3. Conectar las preferencias, el adaptador y el selector existentes a la operación **Actualizar noticias**. Publicar el paquete sellado y su auditoría para lectura por `selection_id`. La tarea comprende las rutas y la persistencia propias de Fuentes. Los cambios en `POST /api/analyses`, `analysis_runs`, los estados del trabajo de análisis, el formato del informe y el contrato del consumidor corresponden a F4B.

El POST en `/api/news/selections` recibe `portfolio_selection` y `evidence_request`, con versión de preferencias, ventana y K opcional. Admite `since_last_success` y `manual`, que requiere `start` y `end` UTC. Devuelve 202 con `id` y `Location`. El GET entrega el paquete una vez sellado. La ventana automática congela el límite entregado de cada canal por cartera, versión y configuración. La captura solapa un día y la entrega aplica su propio corte.

**Aceptación.** Generar S1 para P1/V1, abrirla por identificador y comprobar orden, versiones documentales, motivos y cobertura. Cambiar una publicación o las preferencias y generar S2. Tras reiniciar, volver a abrir S1 y obtener su mismo contenido y orden. El mismo reintento produce un único sellado. Las selecciones vacías y parciales muestran su causa. Preparar o leer noticias produce cero trabajos de análisis y cero informes financieros.

**Prueba.** Usar los nombres reales de las pruebas de F0–F3 que consten en el registro. Añadir cobertura enfocada a persistencia y lectura inmutable, reintentos, fallos parciales y aislamiento entre selecciones. Ejecutar estas pruebas y `python -m pytest -q` con la red externa bloqueada. Registrar el resultado observado, el identificador del ejemplo y una referencia al paquete que puede consumir el compañero.

### F4B. Consumir la selección visible y vincularla al informe

**Entrada y trabajo.** Acordar con el responsable de inteligencia un ejemplo de petición, la proyección del paquete y las pruebas de compatibilidad. Integrar mediante PR específica con revisión de ambos conforme al acuerdo del repositorio. En el nuevo recorrido, validar al encolar la selección sellada explícita y congelar las referencias. El worker entrega únicamente sus versiones documentales autorizadas y conserva su orden. La auditoría de candidatos descartados corresponde a la aplicación. El informe posterior remite a la misma selección. [Acuerdo sobre componentes compartidos](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/ebd3326102763ec22b9cd54372fb1cf932d48df0/docs/arquitectura/PLAN_ARQUITECTURA.md#L158)

**Aceptación.** Con P1/V1/S1 visible, encolar un análisis y, antes del worker, preparar S2, editar preferencias o refrescar a V2. La bandeja al pulsar, la entrada efectivamente recibida por el consumidor y la evidencia histórica del informe deben coincidir en `selection_id`, versiones y orden de documentos, motivos y cobertura, o en su referencia inmutable para campos que el adaptador no represente. Un consumidor espía o de prueba permite comprobar la entrega incluso si el resultado financiero de la demo es el mismo. Un paquete pendiente, ajeno o incompatible impide encolar. Un paquete vacío sellado conserva su identidad. La consulta posterior y el reintento usan S1. El análisis registra cero capturas, cero llamadas al selector y cero consultas de precios.

**Prueba.** Cubrir la carrera S1/S2 por API y worker, la idempotencia por intención, el fallo del consumidor y la recuperación histórica de I0 e I1. Ejecutar `python -m pytest -q tests/test_investing_acceptance.py tests/test_worker_intelligence.py`, las nuevas pruebas de integración y `python -m pytest -q`. Para el visto bueno del consumidor, entregar un ejemplo serializado con las referencias y el resultado de esa prueba.

### F5. Dashboard y aceptación de usuario de extremo a extremo

**Entrada y trabajo.** F4A permite construir y probar la bandeja, el editor de fuentes, **Actualizar noticias**, las tarjetas y la explicación de descartes. F4B habilita la prueba de **Analizar cartera** sobre la bandeja visible. Si falta una selección sellada compatible con la cartera y valoración mostradas, ofrecer **Actualizar noticias**. Mostrar procedencia, fecha, extracto permitido, relación, orden y cobertura.

**Aceptación.** En un navegador, importar el CSV, seleccionar las fuentes y pulsar **Actualizar noticias**. Abrir una tarjeta y verificar S1. Tras integrar F4B, analizar S1, cambiar los filtros y volver a pulsar **Actualizar noticias** para generar S2. Reabrir el primer informe y comprobar que sigue mostrando S1. La bandeja vacía y un fallo de fuente se distinguen. Probar teclado y el ancho móvil de la demo.

**Prueba.** Añadir un test de navegador repetible con Chromium, API y worker reales, SQLite temporal y conectores offline. Si el repo sigue sin infraestructura de navegador, usar Playwright como dependencia **solo de desarrollo** en el extra `ui`. Preparación única `python -m pip install -e '.[dev,ui]'` y `python -m playwright install chromium`. Ejecutar `python -m pytest -q checks/browser/test_sources_dashboard.py`. Conservar los pasos manuales, ID de los dos informes y resultado del recorrido. La validación de navegador debe ejecutarse explícitamente al cerrar F5 y F7.

**Recorrido de la bandeja.** Con la API y el worker en ejecución, abrir el dashboard e importar `tests/fixtures/investing_holdings_demo_25112026.csv` desde **Importar cartera**. En **Noticias**, abrir **Configurar fuentes**, desactivar Citadel Securities, activar Centros de datos, fijar el máximo en dos y guardar. Elegir **Escenario de demo · 20–27 nov 2026** y pulsar **Actualizar noticias**. Abrir la evidencia de Microsoft, la cobertura y **Por qué quedó fuera** para ver la tarjeta de Centros de datos. Desactivar Investing.com, guardar y actualizar para obtener S2. Elegir la primera bandeja en **Bandejas guardadas** y recargar para comprobar que conserva S1.

**Selección de cartera.** En **Noticias**, **Elegir cartera** o **Cambiar cartera** lleva el foco al selector **Cartera activa**. La bandeja muestra el nombre y el tipo de valoración. Si falta una valoración para **Demo multiactivo I1**, **Crear valoración simulada** guarda una y habilita **Actualizar noticias**. La alternativa **Importar CSV** abre el diálogo de importación y la confirmación selecciona la cartera con la valoración del CSV. El test de navegador también verifica que preparar la valoración simulada deja cero trabajos de noticias.

**Recuperación de la carga.** El dashboard usa una versión derivada del contenido de cada script y solicita revalidar el HTML para cargar las versiones correspondientes. Chromium verificó que un script que no inicializa la cartera muestra **Recargar dashboard**. Una petición de cartera interrumpida por el límite de espera muestra **Reintentar carga**. Una segunda petición satisfactoria vuelve a habilitar el selector.

**Evidencia de navegador.** Playwright 1.65.2 y Chromium 159.0.8154.6, viewport de 390 × 844, Uvicorn y entrada real del worker `--once`, SQLite temporal y fuentes simuladas. La prueba accionó controles con teclado y bloqueó las peticiones web externas. S1 `8a76d65e-8d68-47a9-8ac5-92b9734811e2` mostró Microsoft → NVIDIA. S2 `9afc6b68-25c3-4c12-84b5-bd8f72b875c3` mostró NVIDIA → Centros de datos. Reabrir S1 recuperó Microsoft → NVIDIA con el mismo ID y cero POST nuevos. Se verificaron también la bandeja vacía, el enlace de lectura con cero peticiones automáticas y la cobertura parcial con un error simulado. La base mantuvo cero trabajos de análisis y cero informes. Los IDs de informe y su reapertura quedan para el recorrido con F4B.

### F6. Conector opcional SEC EDGAR

**Entrada y trabajo.** Sobre la configuración de F2 y la preparación de fuentes de F4A, incorporar la consulta de presentaciones por CIK para Microsoft y NVIDIA ya identificadas en el catálogo de demo. Limitar formularios por configuración, p. ej. 8-K y 10-Q. Conservar CIK, número de acceso, formulario, procedencia y localizador oficial. Distinguir fecha de presentación, instante de aceptación cuando conste y hora real de captura. Un hecho financiero solo puede citarse si figura en un campo admitido que lo respalde. Los metadatos acreditan que hubo una presentación.

**Aceptación.** Desactivado por defecto. Activado con transporte de prueba, solo consulta los CIK admitidos, mantiene el cursor por CIK y deduplica por número de acceso. Una enmienda con número propio se conserva. Si añade un emisor después, recupera su ventana inicial aunque otro ya tenga cursor. Gestiona 429 con espera acotada y `Retry-After` cuando conste, errores de red, datos incompletos y resultados parciales. Aplicar identificación de cliente y límites de acceso de la SEC. Para probar en vivo, usar un contacto autorizado en la configuración local.

**Prueba.** `python -m pytest -q tests/test_news_edgar.py tests/test_news_worker.py` con respuestas guardadas y transporte inyectado. Para cerrar el conector como **verificado en vivo**, ejecutar aparte una consulta acotada con la fuente activada y anotar fecha UTC, CIK, estado y número de acceso comprobado, sin guardar datos privados. Si la red no lo permite, el acta distinguirá «integración simulada verificada» y «prueba en vivo pendiente». [API de la SEC](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [Política de acceso](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

**Activación local.** La fuente aparece desactivada en **Configurar fuentes**. Para consultar en vivo, configurar `ENABLE_LIVE_EDGAR=1` y un correo de contacto autorizado en `EDGAR_CONTACT` en el entorno local del worker. Para Docker, usar el `.env` local y recrear el worker. Activar **SEC EDGAR · Presentaciones**, seleccionar los formularios y guardar la configuración. Una petición **Actualizar noticias** consulta únicamente los CIK admitidos de esa cartera. El conector usa el endpoint de presentaciones de la SEC, el contacto en `User-Agent` y cuatro peticiones por segundo como máximo por proceso. Admite un reintento acotado para HTTP 429. Si `Retry-After` supera la espera permitida, aplaza la consulta sin adelantar el cursor. [API oficial de presentaciones](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [Acceso equitativo de la SEC](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

**Evidencia simulada.** Los metadatos se almacenan por número de acceso con el CIK, formulario, fecha de presentación, instante de aceptación si consta, enlace al índice oficial y hora de captura. Cuando solo consta la fecha, el corte temporal usa el fin conservador del día de presentación en EST. La bandeja identifica la fecha original y omite la hora de aceptación. La prueba guardada es `tests/fixtures/edgar_submissions_demo.json`, con números y fechas ficticios. Los ejemplos `0000789019-26-000102` y `0000789019-26-000104` se conservaron como presentaciones distintas. La prueba offline bloqueó las conexiones externas.

**Evidencia en vivo.** El 30 de noviembre de 2026 a las 01:43:44 UTC, el adaptador consultó el endpoint oficial de presentaciones con el identificador `Finance-Intelligence-Automation` y el contacto autorizado de la configuración local. Recibió HTTP 200. La respuesta identificó a `MICROSOFT CORP` con CIK `0000789019`. El conector encontró el formulario 8-K con número de acceso `0001193125-26-448357`. [Presentación oficial](https://www.sec.gov/Archives/edgar/data/789019/000119312526448357/0001193125-26-448357-index.htm)

### F7. Evaluación, decisión sobre IA y cierre

**Entrada y trabajo.** La evaluación del selector puede avanzar con F3/F4A y las pruebas offline de las fuentes disponibles. Para el cierre integral, completar también la aceptación del análisis de F4B/F5. Preparar 40–60 publicaciones propias o autorizadas. Etiquetar relevancia por cartera y configuración, papel de entidad, relaciones, hechos compartidos, irrelevantes e imprescindibles. Separar por fecha un conjunto de ajuste y otro de evaluación. Mantener las republicaciones de cada hecho en el mismo conjunto. Etiquetar también documentos que el motor no devuelve. El gestor puede revisar una muestra a ciegas. Identificar las etiquetas provisionales del equipo cuando ese contraste aún no exista.

**Aceptación.** Comparar búsqueda por ticker con reglas + NLP usando exactamente las mismas fuentes, ventanas y ejemplos reservados. Guardar numeradores, denominadores y errores por relación y fuente. Se proponen dos umbrales de producto para el piloto. La precisión media en el top 5 debe alcanzar 0,80 en ventanas con cinco o más hechos pertinentes distintos. La cobertura de candidatos de hechos directos debe alcanzar 0,90. Para la primera métrica dividir los aciertos únicos del top por cinco, incluso si el motor devuelve menos. Para la segunda, dividir los hechos directos pertinentes recuperados **antes** del corte de K por todos los directos pertinentes etiquetados en fuentes permitidas. Medir también imprescindibles presentes en el top, falsas alarmas en ventanas vacías, casos con menos de cinco pertinentes, latencias p50/p95 en el entorno documentado y llamadas por canal. El corpus debe incluir varias ventanas con cinco o más hechos pertinentes y casos directos en el bloque reservado. Un denominador vacío se informa como métrica no evaluable. La ejecución offline registra cero llamadas a servicios de IA y cero consultas de precios desde el selector. Las pruebas de invariantes exigen cero fuentes desactivadas consultadas, cero citas rotas, cero cifras atribuidas a componentes desconocidos y cero duplicados confirmados en el top de referencia.

**Prueba.** `python -m pytest -q tests/test_news_evaluation.py`, `python -m pytest -q` y el test de navegador de F5. El evaluador debe producir una tabla reproducible con ambas variantes y una lista de errores. La prueba puede emitirla con `python -m pytest -q -s tests/test_news_evaluation.py`. Si falla un umbral, registrar el fallo concreto e iterar sobre reglas o cobertura en el conjunto de ajuste. Una nueva calibración formal requiere otro bloque reservado. Al cierre, actualizar `AGENTS.md` con el estado y enlace al acta, registrar los límites y dejar al compañero el JSON verificable del contrato.

**Criterio para estudiar IA.** Considerarla cuando, con fuentes y composiciones suficientes, persistan errores semánticos relevantes para el gestor. Si faltan publicaciones o componentes, registrar la carencia en su origen. Una futura variante con IA deberá superar a la determinista en el mismo protocolo y conservar los invariantes de procedencia, coste y trazabilidad.

## 8. Casos de aceptación transversales

Fijar en las pruebas la cartera de 20 SPY, 5 MSFT y 10 NVDA y una ventana manual del 20 al 27 de noviembre de 2026, con corte el día 27 a las 10:00 UTC. Para la interfaz offline, ofrecer esa ventana de escenario o una forma equivalente de repetir la demo. El escenario de referencia usa igual prioridad de fuentes. D01 y D03 tienen la misma fuerza de evidencia y son casos de sujeto en titular.

| Caso | Preparación | Resultado esperado |
|---|---|---|
| A1 · Top explicable (F3) | D01, Microsoft, día 26, en el canal de muestra Investing. D02, copia del mismo comunicado y canal, día 25. D03, NVIDIA, día 24, en la muestra a16z. D04, centros de datos, día 23, en la muestra Sequoia. Tema activado. | Con K=2 aparecen el grupo D01/D02 y D03, en ese orden. D01 representa el grupo. D04 queda fuera por corte y aparece como tercera con K=3. La diferencia entre los primeros dos puestos se explica por la publicación más reciente. |
| A2 · Preferencia efectiva (F2–F5) | Desactivar la muestra Investing y repetir la misma ventana. | D01/D02 desaparece, D03 sube al primer puesto y D04 al segundo. Cero llamadas al canal desactivado. El informe de A1 conserva su top. |
| A3 · Ambigüedad y contexto (F3) | Incorporar `spy` como palabra inglesa, una mención incidental en una lista y un texto sectorial sin emisor. Desactivar el tema. | Los dos primeros quedan descartados con su razón. El texto sectorial solo puede volver a entrar cuando se active un tema coincidente. |
| A4 · Exposición indirecta (F3) | Ejecutar con el CSV original y después con un escenario separado de composición simulada que identifique a NVIDIA dentro de SPY, fechada a más tardar en `valuation.as_of` y recuperada a más tardar en `valuation.calculated_at`. Repetir con peso desconocido y con composición posterior al corte. | Con el CSV, NVDA es directa y SPY queda sin desglose. Con la composición admisible, una tarjeta muestra la ruta directa y la ruta por SPY. Si falta peso, la pertenencia acreditada es visible y el importe queda indeterminado. Una composición posterior queda fuera. |
| A5 · Tiempos y correcciones (F1/F4A/F4B) | Publicación antes de T0 capturada durante la preparación, otra después de T0, otra recuperada después de Ts y una corrección posterior al sellado. | Solo la primera es elegible en la selección original. Abrir el informe conserva el fragmento inicial. Una nueva actualización de noticias con cortes adecuados puede incorporar la corrección. |
| A6 · Fuentes y procedencias (F2/F3) | Dos editores admitidos publican el mismo comunicado con referencia común. Otro autor aporta una opinión independiente. Desactivar uno de los primeros y repetir. | El hecho se muestra una vez con las procedencias elegibles. La opinión conserva su identidad. Al cambiar la configuración sobrevive la publicación del editor aún autorizado. |
| A7 · Cobertura y reintento (F2/F4/F6) | Una fuente sin novedades, otra con fallo y otra con éxito. Después, todas fallan. Reintentar con la misma clave. | El primer resultado es parcial, con contadores por fuente. El fallo total es visible y el informe previo sigue accesible. Un reintento seguro evita documentos e informes duplicados. |
| A8 · Interfaz entre módulos (F1/F4B) | Comparar la bandeja al pulsar, la entrada efectiva del consumidor de prueba y la evidencia del informe. Bloquear captura, selector y precios durante el análisis. | Las tres vistas identifican S1 y conservan orden y versiones. Motivos y cobertura son comprobables a través del mismo paquete. Cero llamadas a los servicios bloqueados. |
| A9 · Reconfiguración y aislamiento (F4A/F4B/F5) | Sellar S1 en P1/V1/C1 y encolar el análisis de S1. Generar S2 con C2, refrescar a V2 o importar otra versión antes del worker. Probar un paquete de otra cartera. | El informe y el consumidor conservan P1/V1/S1, su cobertura y el perfil fijado. La referencia incompatible se rechaza. El histórico se abre sin consultas de red. |
| A10 · Cero y empate (F3–F5) | Ninguna fuente activa, respuesta vacía con fuente activa, empate completo entre dos grupos, misma noticia para dos activos directos. | El estado explica el motivo del vacío. El empate se resuelve por ID estable. La noticia multiactivo ocupa un puesto con sus dos vínculos. |

## 9. Instrucciones para trabajar con Codex

**Lectura mínima por hito.** Empezar por `AGENTS.md` y la fase seleccionada. Para F1/F4B, seguir los contratos de cartera e inteligencia y las pruebas de integración. Para F2/F4A/F6, seguir el módulo de fuentes y sus pruebas. Para F3, abrir modelos, catálogo y vistas de composición. Para F5, leer `frontend/index.html`, `frontend/holdings.js` y el comportamiento de las rutas en la API. Usar las convenciones que ya existan en la rama de trabajo.

**Ciclo por hito.** Registrar la base y la salida observable esperada. Escribir la prueba que reproduce el requisito o el defecto, implementar el cambio mínimo y ejecutar la prueba enfocada y la suite offline. En F5/F7 añadir navegador. Revisar el diff contra el alcance y comprobar migración, reintento e histórico donde corresponda. Dejar un cambio revisable y un punto de reanudación por hito. Una etapa que falla se corrige y repite antes de depender de ella. Los cambios ajenos o de otro módulo permanecen en su rama de trabajo.

**Registro para reanudar.** Usar este mismo plan como documento vivo, manteniendo por hito los campos `estado`, `SHA o referencia de trabajo`, `comando y resultado`, `prueba observable` y `siguiente paso`. Anotar decisiones que cambien una regla o el contrato, su motivo y el caso que las motivó. Registrar hallazgos, bloqueos reales y limitaciones de acceso como tales. Mantener en `AGENTS.md` solo un enlace corto al estado vigente. En el cierre distinguir ejecución local, navegador, simulación de HTTP, consulta en vivo y revisión por el gestor.

**Encargo de reanudación para Codex**

> Continúa en `feat/fuentes-evidencia` desde el cierre local de F3. Incorpora en tu plan la revisión de F4A/F4B y sus criterios asociados conservando el registro de ejecución y los cambios de F0–F3. Implementa y verifica F4A. **Actualizar noticias** busca, ordena y sella una selección inmutable por cartera y valoración. Prueba que puedo generar S2 y seguir abriendo S1 con idénticos documentos y orden, y que preparar selecciones genera cero análisis. Ejecuta la suite offline y actualiza el registro. Deja F4B documentada para la PR acordada con el responsable de inteligencia. **Analizar cartera** consumirá únicamente la selección sellada que se veía al pulsar.

El formato adapta las prácticas de Codex de mantener instrucciones de repositorio breves y un plan ejecutable con hitos observables, verificaciones explícitas, decisiones y puntos de reanudación. Los umbrales de producto son propuestas para esta demo. [Guía de planes de ejecución de OpenAI](https://developers.openai.com/cookbook/articles/codex_exec_plans) · [Instrucciones por repositorio](https://learn.chatgpt.com/docs/agent-configuration/agents-md) · [Prácticas de trabajo con Codex](https://learn.chatgpt.com/guides/best-practices)
