# Fundamentales de acciones: resumen de la investigación

Fecha: 29/12/2026. Rama revisada: `feature/fundamentales-cartera`, commit `26509e0` (local, sin subir).

- Informe completo: https://claude.ai/artifact/Uw8eqvbpP1Dz8a25kTUn9c
- Plan: `claude/PLAN_IMPLEMENTACION_FUNDAMENTALES.md`
- Datos por empresa, bolsa y acción: `fundamentales_datos.xlsx`, entregado en el chat

## Conclusiones

- Ninguna fuente da 20 números para cualquier acción. El objetivo realista es 20 de 20 resueltos: valor trazable o motivo clasificado.
- Sin pagar, hasta 359 grandes empresas podrían llegar a 20 resueltos, si funciona el consenso gratuito de Business Quant (sin probar con clave).
- Fuera de las empresas con cuentas en la SEC, el techo gratuito es de 18 con fuentes oficiales o APIs documentadas. El IBEX 35 quedaría casi entero ahí. Yahoo Finance sí muestra PER previsto y PEG de esas empresas, pero sin API oficial ni permiso claro de reutilización (ver la comparación con MeridIAn).

| Universo (18 indicadores sin consenso) | Empresas | Rama actual, 18 valores | Corregida, 18 resueltos |
|---|---|---|---|
| S&P 500 | 500 | 148 | 325 |
| Índices de Europa y Japón con cuentas en la SEC | 48 | 15 | 34 |
| Resto de cotizadas en EE. UU. (estimación por muestra) | 5.520 | 317 | 2.153 |

## Fallos principales de la rama

- Cifras erróneas sin aviso: desdoblamientos posteriores al informe, deuda parcial, bonos NIIF sin sumar y EBIT deducido con ingresos financieros.
- Con CIK nunca se consulta ESEF: 103 de 729 empresas de 15 índices darían 0 de 20, entre ellas Inditex, CaixaBank y Adyen.
- Posiciones europeas sin ISIN sin resolver; el CSV de Investing.com no trae ISIN.
- El precio de EODHD se descarta aunque ya esté en la valoración.
- Exxon cambió de CIK y Booking etiqueta el beneficio con otro concepto.

## Dónde se atasca cada indicador

En el S&P 500 con reglas corregidas, el margen bruto es el que más falta (135 de 495), seguido de liquidez y prueba ácida (35), EV/EBITDA (33) y deuda neta/EBITDA (28). Las causas: no procede en ese sector, está con otra etiqueta, está desglosado por clase o división, depende de otro dato o no sale de las cuentas.

## Cobertura oficial gratuita

De 44.877 emisores nacionales, el 27,6 % tiene cuentas estructuradas sin clave y el 14,6 %, con clave gratuita (Japón y Corea). ESAP abrirá en julio de 2027 y cubrirá Alemania.

## Comparación con MeridIAn Screener y similares (29/12/2026)

- MeridIAn (2.126 empresas, 50 países) no nombra a su proveedor. Todo apunta a Yahoo Finance: mismos símbolos, sectores y cifras en Santander, Inditex, Vidrala y JPMorgan, y las mismas erratas en los perfiles («Rául Gómez Merino C.F.A.», «DiputaciOn»). Es una inferencia, no una confirmación.
- Muestra 17 de nuestras 20 variables. Faltan margen EBITDA, cobertura de intereses y variación de acciones diluidas.
- De 35 grandes empresas españolas, 24 tienen las 17. Las 6 con más huecos son bancos.
- Debilidades vistas: margen bruto del 0,0 % en bancos, crecimiento trimestral sin etiquetar como tal y huecos sin motivo.
- Simply Wall St, Koyfin, TIKR, Stock Analysis y Seeking Alpha declaran usar datos de S&P Global, solos o con otros proveedores.
- Recomendación: no usar Yahoo como fuente del producto. Sus condiciones de API impiden obtener ingresos con ellas sin permiso escrito.

## Elegibilidad propuesta

Pertenecer a un índice admitido y superar una comprobación automática. No usar el 10 % más capitalizado: exige conocer la capitalización de todas.
