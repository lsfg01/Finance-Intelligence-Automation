"""Ejecuta trabajos de análisis y de selección de noticias bajo petición."""
import argparse
import time
from . import db
from .news.jobs import NewsJobs
from .news.store import NewsStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Procesar como maximo un trabajo y salir")
    parser.add_argument("--interval", type=float, default=1.0, help="Segundos entre comprobaciones")
    args = parser.parse_args()
    path = db.db_path()
    db.init_db(path)
    news_store = NewsStore(path)
    news_store.initialize()
    news_jobs = NewsJobs(news_store)
    while True:
        processed = db.process_one(path) or news_jobs.process_one()
        if processed:
            print(f"Trabajo procesado: {processed}", flush=True)
        if args.once:
            break
        if not processed:
            time.sleep(max(0.2, args.interval))


if __name__ == "__main__":
    main()
