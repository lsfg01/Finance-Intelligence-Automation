# Plan de desarrollo para Codex · Fuentes, noticias y evidencia de cartera

**Finance Intelligence Automation · Demo determinista · 29 de noviembre de 2026**

La tabla de ejecución recoge el estado vigente.

## Registro de ejecución

Rama `feat/fuentes-evidencia`. Estado inicial limpio. Base `631416b7a86b15d1f94a75c9a75e1528f45ac7fa`.

| Hito | Estado | Referencia de trabajo | Comando y resultado | Prueba observable | Siguiente paso |
|---|---|---|---|---|---|
| F0 | Verificado | Rama de trabajo, prueba `test_sources_baseline_import_refresh_analyze_original` | Comando enfocado de F0: 13 iniciales y 14 al cierre. Suite: 114 iniciales y 115 al cierre. | Importar y refrescar producen 2 valoraciones de las mismas posiciones y 0 trabajos/0 informes. El worker produce 1 trabajo completado y 1 informe de la valoración CSV con DOC-DEMO-001 y 20 SPY, 5 MSFT y 10 NVDA. El lector I0 abre su sobre v1.1 y el informe importado se relee idéntico. | F1 |
| F1 | Verificado | `backend/app/news/contracts.py`, ejemplos `evidence_bundle_v1_*.json` y lector de inteligencia | Comando enfocado de F1: 31 aprobadas. Suite: 126 aprobadas. | La muestra genera una tarjeta con Microsoft y NVIDIA. El paquete vacío devuelve cobertura y ninguna tarjeta. Un ID de posición con forma válida para el esquema se rechaza porque no existe en el snapshot. | F2 |
| F2 | Verificado | `backend/app/news/{sources,store,ingestion,routes}.py` | Comando enfocado de F2: 7 aprobadas. Suite: 131 aprobadas. | Dos PUT concurrentes devuelven 200 y 409. Tras reiniciar sigue la versión ganadora. Un fallo en la segunda página deja intactos documentos y cursor. El reintento deduplica, una corrección conserva la versión anterior y la migración doble preserva informe y valoración. | F3 |
| F3 | Verificado | `backend/app/news/{relevance,selection}.py`, `docs/ejemplos/composicion_spy_simulada.json` | Comando enfocado de F3: 12 aprobadas. Suite: 139 aprobadas. | Con K=2 aparecen D01/D02 y D03 por fecha de publicación. D04 asciende con K=3. Sin Investing quedan D03 y D04. El empate conserva orden y razones con entrada invertida. NVIDIA obtiene vínculo por SPY solo con composición admisible. Un sellado previo a la corrección conserva el título original. | F4 |
| F4 | Pendiente de acuerdo | `AGENTS.md` y sección «Trabajo en componentes compartidos» del plan de arquitectura | Pendiente | Revisar con el responsable del consumidor la entrada optativa, la reclamación recuperable y el recurso de evidencia del informe. Los formatos históricos se siguen probando con la suite de F3. | Confirmar el acuerdo, después implementar F4 y ejecutar sus pruebas |
| F5 | Pendiente | — | — | — | Dashboard y Chromium |
| F6 | Pendiente | — | — | — | EDGAR con transporte inyectado |
| F7 | Pendiente | — | — | — | Evaluación y cierre |

F0 usó Python 3.14.4 del entorno `.venv`, SQLite temporal y `INTELLIGENCE_PROVIDER=mock`. El directorio temporal predeterminado dio 8 errores de permisos al preparar las pruebas, con 5 aprobadas. Se repitieron con `--basetemp` único bajo `.local` y `-p no:cacheprovider` para la caché local restringida. Persiste un aviso de deprecación de Starlette. La prueba nueva bloquea conexiones externas y permite los sockets loopback internos de asyncio.

F3 añadió al contrato independiente el tipo de activo de la posición para comprobar que las rutas de composición apunten a fondos. El esquema publicado incluye el campo opcional y la suite verifica ambos JSON de intercambio. Las reglas usan alias explícitos del escenario, sujetos en titulares y participantes con marcadores ES/EN. Los recuentos y descartes de selección quedan en el resultado de auditoría de la aplicación. En el CSV de referencia, SPY se marca sin componentes identificados. El ejemplo lateral es ficticio y conserva su fuente y sus cortes. La suite completa también aprobó 139 pruebas con conexiones TCP limitadas a loopback.

El 30 de noviembre se repitieron los comandos enfocados de F0–F3, con 14, 31, 7 y 12 pruebas aprobadas. La suite completa volvió a aprobar 139. Todas las ejecuciones limitaron las conexiones a loopback. En Windows, `PYTEST_ADDOPTS` interpretó la barra inversa de la ruta relativa de `--basetemp` como escape y dejó directorios `.localpytest-*` en la raíz. Se limpiaron los temporales de estas ejecuciones. La repetición pasó `--basetemp .local/pytest-news-<id>` como argumentos directos y desactivó la caché con `-p no:cacheprovider`.

La base indicada en el plan era `d484db9`. `631416b` añade el CSV nativo en inglés y amplía su aceptación. El escenario A1–A10 conserva `tests/fixtures/investing_holdings_demo_25112026.csv` como entrada de tres posiciones. Para fuentes y ranking, inicio excluido 20 de noviembre de 2026 a las 10:00 UTC, corte incluido 27 de noviembre a las 10:00 UTC y reloj de sellado a las 10:05 UTC. Las entradas y salidas esperadas por caso están en la sección 8. El reloj de la prueba de cartera F0 permanece a las 12:00 UTC para reproducir su fixture existente.

## 1. Resultado que debe poder ver el inversor

El inversor importa la cartera de muestra, elige fuentes y pulsa **Analizar cartera**. Obtiene una bandeja de noticias ordenadas y un informe ligado exactamente a esa bandeja. Cada tarjeta identifica la publicación, las posiciones o temas que justifican su inclusión y el criterio que determina su puesto. El inversor puede abrir el original autorizado o, en contenido ficticio, leer la muestra local identificada como tal. Si cambia sus preferencias, puede comparar la nueva selección con el informe anterior.

| Pregunta | Responsable | Resultado verificable |
|---|---|---|
| ¿Qué ha entrado en el corpus y con qué cobertura? | Fuentes e ingesta | Sección consultada, modo de acceso, versión de la publicación, fechas y resultado de cada intento. |
| ¿Qué aparece, en qué puesto y por qué queda otra noticia fuera? | Motor de selección | Vínculo documental con la cartera, evidencia literal o estructurada, regla de orden y motivo del descarte dentro del universo permitido. |
| ¿Qué exposición está demostrada por las tenencias? | Dominio de cartera | Identidad de posición, componente y peso conocido con fecha y procedencia. La selección consume estos datos. |
| ¿Qué puede implicar el hecho para los mercados o para mi cartera? | Inteligencia | Escenarios, interpretación y posibles propuestas posteriores. En la demo recibe el paquete mediante un consumidor determinista de prueba. |

La misma frontera rige para una futura incorporación de IA. Un clasificador podría proponer la entidad mencionada o su papel en el texto. La interpretación de consecuencias, el sentimiento de mercado y las propuestas de inversión pertenecen a inteligencia.

### Mapa de hitos

| Hito | Punto de control que deja disponible | Estado a la entrega del plan |
|---|---|---|
| F0 | Base reproducible y casos esperados | Pendiente |
| F1 | JSON, validador y consumidor mínimo | Pendiente |
| F2 | Configuración persistente e ingesta simulada | Pendiente |
| F3 | Top determinista explicable | Pendiente |
| F4 | Un clic, worker, evidencia e histórico | Pendiente |
| F5 | Demo utilizable desde el dashboard | Pendiente |
| F6 | Conector EDGAR comprobable de forma aislada | Pendiente |
| F7 | Evaluación reproducible y entrega a inteligencia | Pendiente |

## 2. Qué se congela y cuándo

| Acción | Comportamiento comprobado en la base | Comportamiento previsto en la demo |
|---|---|---|
| **Importar cartera** | Al confirmar el CSV se guardan posiciones, lotes y valoración de origen. Reimportar el mismo archivo en la misma cuenta es idempotente. | Cero consultas editoriales y cero trabajos de análisis. |
| **Actualizar precios** | Un refresco satisfactorio guarda otra valoración de la misma versión de posiciones. | Sigue siendo una acción secundaria de mercado. Cero consultas editoriales. |
| **Guardar fuentes** | La base parte de un documento ficticio inicial en SQLite. | Se guarda una versión de las preferencias de fuentes del usuario. Guardar preferencias no provoca consultas externas. |
| **Actualizar noticias** | Nueva acción dentro de la vista de noticias. | Prepara y guarda una selección. Permite leerla sin generar un informe de inteligencia ni consultar precios. |
| **Analizar cartera** | `create_run` toma todos los documentos de SQLite. La petición fija cartera, valoración y perfil. El worker guarda el informe y su entrada. | Un solo clic prepara la selección o utiliza la selección visible identificada expresamente. Guarda el vínculo entre el informe y el paquete sellado. |

**Ejemplo.** La versión de posiciones P1 puede tener V1, la valoración del CSV, y V2, la del refresco. Dos análisis de P1/V1 pueden producir E1 y E2 si el usuario cambia las fuentes o el periodo. El primer informe siempre abre E1. Los documentos se versionan una vez según su origen y permisos. El vínculo informe–evidencia se establece por ejecución, sin copiar noticias en cada fila de posición.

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

**Tiempo.** Al aceptar la petición se fijan cartera, valoración, preferencias, periodo y versiones de las reglas. En una consulta actual `T0` es el límite para la publicación y `Ts` el instante posterior en que termina la preparación y se sella la evidencia. Una pieza publicada antes de `T0` puede recuperarse entre `T0` y `Ts`. Se admite si su publicación cae en la ventana (inicio excluido, fin incluido) y la captura es anterior o igual a `Ts`. Para el mismo documento elegir una única versión elegible sobre la lista de versiones efectivamente admitidas por ese intento. La fecha del hecho puede faltar o referirse a un evento anunciado para el futuro. Una ventana manual filtra por publicación. Para reconstruir lo que conocía una ejecución anterior, se abre su paquete sellado. Los escenarios offline usan un reloj inyectado y visible que permite repetirlos en cualquier fecha.

**Límites de compatibilidad.** `EvidenceRef` de inteligencia v1.1 admite `title` o `summary` y comprueba coincidencia literal. Una cita de un resumen acredita lo que dice ese resumen. El paquete nuevo identifica explícitamente texto original autorizado, metadato de la fuente o muestra. La aplicación publicará una proyección compatible donde se pueda representar fielmente. Los metadatos sin resumen se entregan mediante el nuevo contrato, sin fabricar un `summary`. Los campos nuevos se colocan en un recurso o envoltorio versionado, fuera de los objetos estrictos ya publicados. La hora de petición conserva su significado en `queued_at`. Si un adaptador usa `AnalysisContext.as_of` para documentos, debe emplear un corte compatible con su captura. Un documento recuperado después de la petición no puede proyectarse como evidencia ya conocida a esa hora. [Contrato de inteligencia](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/docs/inteligencia/CONTRATO_DATOS_UNIFICADO.md) · [Entrada de la cartera importada](https://github.com/lsfg01/Finance-Intelligence-Automation/blob/d484db98a1027041c430ef0b88f1e211e5f9aaf9/backend/app/intelligence/portfolio_test.py)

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

Se propone mantener la familia `/api` existente. Los nombres siguientes corresponden a la ampliación. `AnalysisSelection` con sus tres campos y el POST sin cuerpo siguen siendo entradas válidas de los dos recorridos existentes.

| Operación propuesta | Efecto |
|---|---|
| `GET /api/sources` y `GET/PUT /api/sources/config` | Catálogo, capacidades y preferencias versionadas. El PUT incluye la versión esperada. Una edición concurrente obsoleta devuelve 409 y permite recargar la vigente. |
| `POST /api/news/selections` y `GET /api/news/selections/{id}` | Actualizar solo noticias y consultar preparación, cobertura, top o error. La petición devuelve 202 e identificador. El detalle del descarte se consulta en `GET /api/news/selections/{id}/audit` dentro del mismo ámbito. |
| `POST /api/analyses` con el nuevo formato | Un único trabajo público para cartera, valoración y perfil fijados. Acepta una petición de evidencia nueva o una selección sellada explícita. El GET de estado sigue siendo `/api/analyses/{run_id}`. |
| `GET /api/reports/{report_id}/evidence` | Recupera el paquete del informe. Para un informe histórico sin este contrato, indicar que conserva el snapshot documental de su formato original. |

Ejemplo de cuerpo nuevo para analizar desde el dashboard. El ID de la valoración es ilustrativo. La petición puede llevar `Idempotency-Key`. La interfaz genera una clave por intención del usuario y la conserva en el reintento de esa misma petición.

```json
{
  "portfolio_selection": {
    "portfolio_id": "cartera-demo",
    "portfolio_version": 1,
    "valuation_id": "valoracion-del-csv"
  },
  "evidence_request": {
    "source_config_version": 3,
    "window": {"mode": "since_last_success"},
    "top_k": 5
  }
}
```

Para analizar la selección visible, el nuevo cuerpo sustituye `evidence_request` por `evidence_selection_id` y declara la `source_config_version` visible. Validar exclusividad de ambas alternativas, pertenencia de la valoración a la cartera y coincidencia de ámbito con lo que muestra la UI. Una selección pendiente, de otra cartera/valoración o incompatible con las preferencias visibles devuelve 409. Abrir informes previos accede a su propio contexto. Dos solicitudes con la misma clave y cuerpo devuelven la misma identidad. Reutilizarla con otro cuerpo devuelve 409. Una nueva pulsación deliberada permite un nuevo análisis. Si la petición falla antes de sellar por un error recuperable, repetirla con la misma clave reactiva el mismo intento lógico. Si falla el consumidor después del sellado, ese reintento solo ejecuta el consumo sobre el mismo paquete. Un paquete parcial ya sellado se conserva y la recuperación de la fuente produce otra selección.

**Persistencia y fallos.** Reutilizar el almacén de cartera. Añadir de forma aditiva preferencias versionadas, versiones documentales, cursor/intentos por canal y partición, peticiones de selección, manifiestos sellados y relación con el informe. Los nombres SQL se adaptan al repositorio. Una versión documental se identifica por origen, identificador estable y hash de los campos que intervienen en identidad, evidencia u orden. Deduplicar entre intentos y conservar versiones anteriores. El manifiesto fija las versiones efectivamente usadas desde caché o admitidas por ese intento, el top, las razones, la configuración y las referencias inmutables necesarias para reproducirlo. La auditoría enlazada contiene los candidatos descartados. La relectura no necesita la red ni el catálogo vigente.

El POST congela la entrada y devuelve 202 antes de la E/S de red. El worker existente adquiere el trabajo y pasa por preparación, selección sellada y consumo. Para la ruta combinada, una invocación `python -m app.worker --once` debe poder completar un trabajo compuesto de la demo. La petición de solo noticias termina al sellar. No mantener transacciones SQLite durante la red. Escribir el manifiesto y su estado en una transacción y vincular informe/ejecución completada en otra. Impedir mediante restricciones de unicidad un segundo manifiesto para el mismo intento lógico o un segundo informe para el mismo `run_id`. Un reintento tras el sellado reutiliza el paquete y tras una interrupción recupera el trabajo reclamado con marca de tiempo de reclamación. Probar con dos reclamaciones incluso si la demo despliega un único worker.

**Ventanas y cursores.** Conservar por separado el cursor de captura y el límite de novedades entregadas. Una fuente tiene ámbito propio por adaptador, sección y, si consulta por emisor, CIK. Persistir documentos y cursor de captura solo tras éxito completo del ámbito. Fallo de página o límite de descarga implica cobertura parcial y un reintento idempotente. Leer con solapamiento acotado para correcciones o publicaciones tardías. Cuando el adaptador suministre un documento nuevo con publicación anterior al inicio de la ventana, guardarlo con su primera captura y señalarlo como llegada tardía, recuperable en una ventana manual ampliada. Evitar presentarlo como un hecho nuevo dentro de la ventana. Limitar páginas, bytes y tiempo por origen. Un límite alcanzado se refleja en la cobertura. El último límite mostrado solo avanza al entregar la selección satisfactoria de ese ámbito. Una ventana manual relee las versiones elegibles aunque ya estén en caché y no consume las novedades de la vista automática. Una cartera, fuente o partición recién añadida aplica la ventana inicial. Si cambian cartera o filtros, volver a evaluar sobre el corpus autorizado de la ventana aplicable. Lo ya descargado y elegible se reutiliza.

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

### F4. Integración con API, worker e histórico

**Entrada y trabajo.** Sobre F3, conectar los dos modos de petición, reclamación recuperable, sellado transaccional, lectura de informes y consumidor de prueba. En el nuevo recorrido el consumidor recibe únicamente documentos seleccionados y autorizados, sus vínculos y cobertura. La auditoría de descartes queda en el lado de la aplicación. Se conserva el informe financiero de prueba y se expone el nuevo paquete por su recurso versionado.

**Aceptación.** Un clic en análisis, partiendo del CSV sin refrescar, basta para obtener un informe con evidencia. Mientras espera en cola, cambiar cartera, valoración o preferencias no cambia la petición aceptada. Tras sellar, modificar una noticia o reconfigurar la fuente tampoco cambia el informe. Reanalizar con otra configuración sí modifica el nuevo resultado. Preparar solo noticias produce cero informes financieros. Analizar la bandeja visible reutiliza su ID con cero llamadas a fuentes. Los modos históricos y el fallo controlado del consumidor siguen funcionando. Una fuente meramente enlazada no se envía al consumidor como evidencia factual.

**Prueba.** `python -m pytest -q tests/test_news_worker.py tests/test_news_history.py tests/test_investing_acceptance.py tests/test_worker_intelligence.py`. Inyectar fallo antes/después del sellado, doble POST, dos reclamaciones y reinicio. Exigir un solo informe al reintentar la misma intención, ninguna pérdida de cursor y cero invocaciones a modelos o a mercado en el nuevo análisis offline.

### F5. Dashboard y aceptación de usuario de extremo a extremo

**Entrada y trabajo.** Sobre F4, ampliar el dashboard actual con la vista **Noticias**, editor de fuentes, acción **Actualizar noticias**, top explicable y detalle de cobertura. Mantener **Analizar cartera** como acción que funciona directamente tras importar. Mostrar procedencia, publicación, extracto permitido, relación, motivo del puesto y enlace correspondiente. Hacer consultable «Por qué quedó fuera» para candidatos autorizados. Distinguir visualmente punto en el tiempo, muestra simulada, cobertura parcial y original disponible.

**Aceptación.** En un navegador, importar el CSV, desactivar una fuente, analizar, abrir una tarjeta y su evidencia, cambiar filtros, regenerar y reabrir el primer informe. La bandeja vacía y un error de una fuente son distinguibles. Abrir una noticia o informe histórico no dispara actualización. El recorrido admite teclado y se puede completar en el ancho móvil empleado en la demo de cartera.

**Prueba.** Añadir un test de navegador repetible con Chromium, API y worker reales, SQLite temporal y conectores offline. Si el repo sigue sin infraestructura de navegador, usar Playwright como dependencia **solo de desarrollo** en el extra `ui`. Preparación única `python -m pip install -e '.[dev,ui]'` y `python -m playwright install chromium`. Ejecutar `python -m pytest -q checks/browser/test_sources_dashboard.py`. Conservar los pasos manuales, ID de los dos informes y resultado del recorrido. La validación de navegador debe ejecutarse explícitamente al cerrar F5 y F7.

### F6. Conector opcional SEC EDGAR

**Entrada y trabajo.** Sobre F2–F5, incorporar la consulta de presentaciones por CIK para Microsoft y NVIDIA ya identificadas en el catálogo de demo. Limitar formularios por configuración, p. ej. 8-K y 10-Q. Conservar CIK, número de acceso, formulario, procedencia y localizador oficial. Distinguir fecha de presentación, instante de aceptación cuando conste y hora real de captura. Un hecho financiero solo puede citarse si figura en un campo admitido que lo respalde. Los metadatos acreditan que hubo una presentación.

**Aceptación.** Desactivado por defecto. Activado con transporte de prueba, solo consulta los CIK admitidos, mantiene el cursor por CIK y deduplica por número de acceso. Una enmienda con número propio se conserva. Si añade un emisor después, recupera su ventana inicial aunque otro ya tenga cursor. Gestiona 429 con espera acotada y `Retry-After` cuando conste, errores de red, datos incompletos y resultados parciales. Aplicar identificación de cliente y límites de acceso de la SEC. Para probar en vivo, usar un contacto autorizado en la configuración local.

**Prueba.** `python -m pytest -q tests/test_news_edgar.py tests/test_news_worker.py` con respuestas guardadas y transporte inyectado. Para cerrar el conector como **verificado en vivo**, ejecutar aparte una consulta acotada con la fuente activada y anotar fecha UTC, CIK, estado y número de acceso comprobado, sin guardar datos privados. Si la red no lo permite, el acta distinguirá «integración simulada verificada» y «prueba en vivo pendiente». [API de la SEC](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [Política de acceso](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

### F7. Evaluación, decisión sobre IA y cierre

**Entrada y trabajo.** Sobre F5 y las pruebas offline de F6, preparar 40–60 publicaciones propias o autorizadas. Etiquetar relevancia por cartera y configuración, papel de entidad, relaciones, hechos compartidos, irrelevantes e imprescindibles. Separar por fecha un conjunto de ajuste y otro de evaluación. Mantener las republicaciones de cada hecho en el mismo conjunto. Etiquetar también documentos que el motor no devuelve. El gestor puede revisar una muestra a ciegas. Identificar las etiquetas provisionales del equipo cuando ese contraste aún no exista.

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
| A5 · Tiempos y correcciones (F1/F4) | Publicación antes de T0 capturada durante la preparación, otra después de T0, otra recuperada después de Ts y una corrección posterior al sellado. | Solo la primera es elegible en la ejecución original. Abrir el informe conserva el fragmento inicial. Una nueva consulta con cortes adecuados puede incorporar la corrección. |
| A6 · Fuentes y procedencias (F2/F3) | Dos editores admitidos publican el mismo comunicado con referencia común. Otro autor aporta una opinión independiente. Desactivar uno de los primeros y repetir. | El hecho se muestra una vez con las procedencias elegibles. La opinión conserva su identidad. Al cambiar la configuración sobrevive la publicación del editor aún autorizado. |
| A7 · Cobertura y reintento (F2/F4/F6) | Una fuente sin novedades, otra con fallo y otra con éxito. Después, todas fallan. Reintentar con la misma clave. | El primer resultado es parcial, con contadores por fuente. El fallo total es visible y el informe previo sigue accesible. Un reintento seguro evita documentos e informes duplicados. |
| A8 · Interfaz entre módulos (F1/F4) | Consumidor de prueba con acceso solo al paquete de entrada, con mercado y modelos externos bloqueados. Comparar lectura del paquete con bandeja e informe. | Coinciden `selection_id`, documentos seleccionados, puestos, vínculos y límites de cobertura. El contrato de selección carece de campos de recomendación, predicción o asignación objetivo. |
| A9 · Reconfiguración y aislamiento (F4/F5) | Encolar con P1/V1 y configuración C1. Guardar C2, refrescar a V2 o importar otras posiciones antes del worker. Probar un ID de paquete ajeno. | El trabajo conserva P1/V1/C1 y su perfil fijado. Una referencia incompatible se rechaza. El historial se abre sin consultas de red. |
| A10 · Cero y empate (F3–F5) | Ninguna fuente activa, respuesta vacía con fuente activa, empate completo entre dos grupos, misma noticia para dos activos directos. | El estado explica el motivo del vacío. El empate se resuelve por ID estable. La noticia multiactivo ocupa un puesto con sus dos vínculos. |

## 9. Instrucciones para trabajar con Codex

**Lectura mínima por hito.** Empezar por `AGENTS.md` y la fase seleccionada. Para F1/F4, seguir los contratos de cartera e inteligencia y las pruebas de integración. Para F2/F6, seguir la arquitectura, las políticas de la fuente y la cola. Para F3, abrir modelos, catálogo y vistas de composición. Para F5, leer `frontend/index.html`, `frontend/holdings.js` y el comportamiento de las rutas en la API. Usar las convenciones que ya existan en la rama de trabajo.

**Ciclo por hito.** Registrar la base y la salida observable esperada. Escribir la prueba que reproduce el requisito o el defecto, implementar el cambio mínimo y ejecutar la prueba enfocada y la suite offline. En F5/F7 añadir navegador. Revisar el diff contra el alcance y comprobar migración, reintento e histórico donde corresponda. Dejar un cambio revisable y un punto de reanudación por hito. Una etapa que falla se corrige y repite antes de depender de ella. Los cambios ajenos o de otro módulo permanecen en su rama de trabajo.

**Registro para reanudar.** Usar este mismo plan como documento vivo, manteniendo por hito los campos `estado`, `SHA o referencia de trabajo`, `comando y resultado`, `prueba observable` y `siguiente paso`. Anotar decisiones que cambien una regla o el contrato, su motivo y el caso que las motivó. Registrar hallazgos, bloqueos reales y limitaciones de acceso como tales. Mantener en `AGENTS.md` solo un enlace corto al estado vigente. En el cierre distinguir ejecución local, navegador, simulación de HTTP, consulta en vivo y revisión por el gestor.

**Encargo de arranque para copiar en Codex**

> Trabaja en Finance Intelligence Automation. Lee el AGENTS.md vigente y el plan adjunto. Empieza por F0 en una rama de trabajo. Verifica la base, registra el resultado y continúa por los hitos en orden mientras esté autorizado el desarrollo. Para cada hito ejecuta las pruebas indicadas, contrasta la salida observable y actualiza el registro antes de avanzar. Preserva los lectores históricos. La selección responde qué aparece y por qué. Toda interpretación financiera pertenece al módulo de inteligencia. Si retomas una sesión avanzada, identifica el último hito verificado por su evidencia y empieza por el primero pendiente.

El formato adapta las prácticas de Codex de mantener instrucciones de repositorio breves y un plan ejecutable con hitos observables, verificaciones explícitas, decisiones y puntos de reanudación. Los umbrales de producto son propuestas para esta demo. [Guía de planes de ejecución de OpenAI](https://developers.openai.com/cookbook/articles/codex_exec_plans) · [Instrucciones por repositorio](https://learn.chatgpt.com/docs/agent-configuration/agents-md) · [Prácticas de trabajo con Codex](https://learn.chatgpt.com/guides/best-practices)
