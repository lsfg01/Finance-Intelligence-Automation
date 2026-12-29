"""Prueba de F6: ¿sirve el consenso gratuito de Business Quant? Sale a la red.

    set BUSINESSQUANT_API_KEY=...   (clave propia; no se guarda ni se imprime)
    python checks/probe_businessquant.py --out .local/businessquant

Guarda la respuesta de 20 emisores (10 de EE. UU. y 10 extranjeros) para revisar a mano la divisa,
el cierre de ejercicio y los dos años previstos antes de integrarlo.
Documentación: https://businessquant.com/docs/api/estimates
"""

import argparse
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen


URL = "https://data.businessquant.com/estimates"
US = ("MSFT", "AAPL", "NVDA", "GOOGL", "META", "IBM", "XOM", "BKNG", "JPM", "NEE")
FOREIGN = ("SPOT", "SAP", "TSM", "BABA", "TM", "NVO", "ASML", "SHEL", "UL", "BBVA")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=".local/businessquant")
    options = parser.parse_args()
    key = os.getenv("BUSINESSQUANT_API_KEY", "").strip()
    if not key:
        print("Falta BUSINESSQUANT_API_KEY", file=sys.stderr)
        return 2
    folder = Path(options.out)
    folder.mkdir(parents=True, exist_ok=True)
    for ticker in US + FOREIGN:
        url = f"{URL}?{urlencode({'ticker': ticker, 'mode': 'eps', 'api_key': key})}"
        try:
            with urlopen(Request(url, headers={"User-Agent": "Finance-Intelligence-Automation"}), timeout=20) as reply:
                body = reply.read(2_000_000)
            payload = json.loads(body)
        except (OSError, ValueError) as error:
            # El mensaje del error puede incluir la URL con la clave: solo se muestra su tipo.
            print(f"{ticker}: {type(error).__name__} {getattr(error, 'code', '')}")
            continue
        (folder / f"{ticker}.json").write_bytes(body)
        print(f"{ticker}: {sorted(payload) if isinstance(payload, dict) else type(payload).__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
