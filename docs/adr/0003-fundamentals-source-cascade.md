# ADR 0003 · Precio de la valoración y cascada de fuentes

**Estado.** Aplicada el 29 de diciembre de 2026 siguiendo las recomendaciones del [plan](../fundamentales/PLAN_IMPLEMENTACION_FUNDAMENTALES.md#6-decisiones-que-necesita-el-equipo). Pendiente de revisión del equipo. Corrige el [ADR 0002](0002-fundamentals-free-sources.md).

**Decisión.**

- Los fundamentales usan el precio que ya figura en la valoración, sea cual sea su proveedor, incluido EODHD. El cálculo no hace ninguna consulta a EODHD. Un precio simulado sigue excluido.
- Las fuentes se consultan en cascada. La fuente oficial va primero y la siguiente solo entra si la anterior no resuelve: SEC EDGAR y después filings.xbrl.org.
- Los desdoblamientos se leen de Alpha Vantage (`SPLITS`, clave gratuita).
- La conversión de divisa usa cualquier serie diaria del BCE, cruzando por el euro.
- El consenso de Alpha Vantage se reutiliza siete días. Business Quant no se integra hasta probarlo con una clave propia.
- La deuda NIIF incluye los pasivos por arrendamiento etiquetados.
- «No publicado» cuenta como resuelto solo si figura en la tabla revisada a mano.

**Consecuencias.** Las condiciones de uso en equipo del precio de EODHD siguen pendientes en el [ADR 0001](0001-market-data-provider.md). Cada emisor estadounidense puede consumir hasta tres de las 25 peticiones diarias de Alpha Vantage.
