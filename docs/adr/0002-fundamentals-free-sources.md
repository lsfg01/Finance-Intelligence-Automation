# ADR 0002 · Fuentes gratuitas para los fundamentales

**Estado.** Adoptada para el MVP el 21 de diciembre de 2026. Las definiciones quedan pendientes de revisión conjunta con Inteligencia.

**Decisión.** Los 20 fundamentales se calculan a partir de cuentas publicadas en XBRL por SEC EDGAR y filings.xbrl.org. OpenFIGI y GLEIF resuelven el ISIN. El BPA previsto procede del nivel gratuito de Alpha Vantage. EODHD queda excluido, incluido su precio cuando consta en la valoración.

**Motivos.** Las cuentas originales permiten seguir cada cifra hasta su presentación y repetir el cálculo. Un proveedor de ratios ya calculados ocultaría sus fórmulas y ajustes. El consenso de analistas no figura en registros públicos, por lo que necesita un proveedor.

**Alternativas descartadas.** Yahoo Finance y Nasdaq carecen de una API pública documentada para este uso. Stooq exige una comprobación de navegador.

**Búsqueda para los huecos restantes, 21 de diciembre de 2026.** No se ha incorporado ninguna fuente nueva.

- [Business Quant](https://businessquant.com/docs/api/estimates) documenta consenso anual de BPA por CIK o símbolo. Su [página de precios](https://businessquant.com/pricing) incluye dos años de previsiones en el plan gratuito. Es la candidata para SAP y una alternativa a Alpha Vantage. Exige crear una cuenta. Quedan por comprobar el acceso gratuito desde la API, la moneda de las previsiones, la cobertura de SAP y las condiciones de uso.
- [Global Earnings API](https://globalearningsapi.com/docs) cubre bolsas europeas, pero documenta previsiones por resultado trimestral. Falta el BPA anual que piden `forward_pe` y `peg_ratio`. El plan gratuito se limita a uso personal.
- Apple no etiqueta el gasto por intereses en las cuentas de 2026. El dato falta en la presentación original.
- Iberdrola etiqueta su deuda con conceptos propios. Usarlos exige una correspondencia por emisor, revisada a mano. No se encontró una API gratuita documentada con el número de acciones por ISIN.

**Consecuencias.** La cobertura es alta en emisores que presentan cuentas ante la SEC y parcial en el resto de Europa. Alpha Vantage requiere que cada instalación obtenga su clave y limita el uso a 25 peticiones diarias. Antes de un uso compartido o comercial hay que revisar sus condiciones. [Definiciones, verificación y límites](../fundamentales/PLAN_Y_DEFINICIONES.md).
