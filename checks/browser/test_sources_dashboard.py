from contextlib import closing
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import socket
import sys
from threading import Thread
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from app import db, worker
from app.main import create_app
from app.news import jobs
from app.news.edgar import BASE, EdgarClient
from app.news.edgar_text import archive_folder
from app.news.identities import SEC_DIRECTORY_URL
from app.news.sources import Page, SampleAdapter, _sample
from app.portfolio import routes


CSV = Path(__file__).resolve().parents[2] / "tests/fixtures/investing_holdings_demo_25112026.csv"
AT = datetime(2026, 11, 27, 12, tzinfo=timezone.utc)


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    clock = [AT]
    path = str(tmp_path / "dashboard.sqlite3")

    class DemoClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0].astimezone(tz) if tz else clock[0].replace(tzinfo=None)

    monkeypatch.setattr(jobs, "_utcnow", lambda: clock[0])
    monkeypatch.setattr(routes, "datetime", DemoClock)
    monkeypatch.setenv("DB_PATH", path)
    monkeypatch.setenv("INTELLIGENCE_PROVIDER", "mock")
    monkeypatch.delenv("ENABLE_LIVE_MARKET_DATA", raising=False)
    monkeypatch.setattr(sys, "argv", ["worker", "--once"])
    with closing(socket.socket()) as listener:
        listener.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(create_app(path), log_level="warning", ws="none"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.02)
            assert server.started
            yield address, path, clock
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def prepare(page, address):
    refresh = page.get_by_role("button", name="Actualizar noticias")
    expect(refresh).to_be_enabled()
    with page.expect_response(lambda response: response.url == address + "/api/news/selections"
                              and response.request.method == "POST") as accepted:
        refresh.focus()
        page.keyboard.press("Enter")
    response = accepted.value
    assert response.status == 202, response.text()
    selection_id = response.json()["id"]
    worker.main()
    expect(page.locator("[data-selection-id]")).to_have_text(selection_id)
    return selection_id


def test_news_shows_how_to_select_and_value_a_portfolio(dashboard):
    address, path, _ = dashboard
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(address + "/") else route.abort())
        page.goto(address)
        news = page.get_by_role("region", name="Noticias")
        update = news.get_by_role("button", name="Actualizar noticias")
        expect(update).to_be_disabled()
        expect(news.get_by_role("status", name="", exact=True).filter(has_text="Elige una cartera")).to_be_visible()

        import_csv = news.get_by_role("button", name="Importar CSV")
        import_csv.press("Enter")
        dialog = page.get_by_role("dialog", name="Importar cartera")
        expect(dialog).to_be_visible()
        page.keyboard.press("Escape")
        expect(import_csv).to_be_focused()

        choose = news.get_by_role("button", name="Elegir cartera")
        import_csv.press("Enter")
        expect(dialog).to_be_visible()
        page.evaluate("""() => {
            document.getElementById('import-dialog').close();
            document.getElementById('news-choose-portfolio').focus();
            return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        }""")
        expect(choose).to_be_focused()
        choose.press("Enter")
        picker = page.locator("#portfolio-select")
        expect(picker).to_be_focused()
        picker.select_option(label="Demo multiactivo I1")
        expect(news.get_by_text("Demo multiactivo I1 · Sin valoración guardada")).to_be_visible()
        expect(update).to_be_disabled()

        valuation = news.get_by_role("button", name="Crear valoración simulada")
        with page.expect_response(lambda response: "refresh-prices" in response.url
                                  and response.request.method == "POST") as saved:
            valuation.press("Enter")
        assert saved.value.status == 201
        assert "mode=simulated" in saved.value.url
        expect(news.get_by_text("Demo multiactivo I1 · Valoración simulada")).to_be_visible()
        expect(update).to_be_enabled()
        expect(update).to_be_focused()
        with closing(db.connect(path)) as conn:
            assert conn.execute("SELECT count(*) FROM news_selection_jobs").fetchone()[0] == 0
        browser.close()


def test_news_recovers_from_stalled_portfolio_api(dashboard):
    address, _, _ = dashboard
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        # Keep the first request open until the dashboard aborts it.
        attempts = []

        def hold_first(route):
            attempts.append(route.request.url)
            if len(attempts) > 1:
                route.continue_()

        page.route("**/api/portfolio/holdings", hold_first)
        page.goto(address)
        news = page.get_by_role("region", name="Noticias")
        expect(news.get_by_text("Cargando cartera…", exact=True)).to_be_visible()
        expect(news.get_by_text("La API tardó demasiado en responder.", exact=False)).to_be_visible(timeout=12000)
        expect(news.get_by_role("button", name="Actualizar noticias")).to_be_disabled()
        news.get_by_role("button", name="Reintentar carga").click()
        expect(news.get_by_role("button", name="Elegir cartera")).to_be_enabled()
        expect(news.get_by_role("button", name="Reintentar carga")).to_be_hidden()
        assert len(attempts) == 2
        browser.close()


def test_dashboard_versions_assets_and_reports_missing_startup(dashboard):
    address, _, _ = dashboard
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()

        def hold_script(url):
            return urlsplit(url).path == "/assets/holdings.js"

        page.route(hold_script, lambda route: route.fulfill(
            status=200, content_type="application/javascript", body="void 0;",
        ))
        response = page.goto(address)
        assert response.headers["cache-control"] == "no-cache"
        scripts = page.locator("script[src]").evaluate_all("(scripts) => scripts.map(script => script.src)")
        assert {urlsplit(script).path for script in scripts} == {"/assets/holdings.js", "/assets/news.js"}
        assert all(parse_qs(urlsplit(script).query).get("v") for script in scripts)
        news = page.get_by_role("region", name="Noticias")
        expect(news.get_by_text("No se pudo iniciar el dashboard.", exact=False)).to_be_visible()
        page.unroute(hold_script)
        news.get_by_role("button", name="Recargar dashboard").click()
        expect(news.get_by_role("button", name="Elegir cartera")).to_be_enabled()
        expect(news.get_by_role("button", name="Recargar dashboard")).to_be_hidden()
        browser.close()


def test_dashboard_news_history_and_coverage_at_mobile_width(dashboard, monkeypatch):
    address, path, clock = dashboard
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
        external = []

        def local_only(route):
            if route.request.url.startswith(address + "/"):
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        context.route("**/*", local_only)
        page = context.new_page()
        page.set_default_timeout(8000)
        failures = []
        submitted = []
        page.on("pageerror", lambda error: failures.append(str(error)))
        page.on("request", lambda request: submitted.append(request.url) if request.method == "POST" else None)
        page.goto(address)

        page.get_by_role("button", name="Importar cartera", exact=True).click()
        page.get_by_label("Cuenta de Investing.com").fill("Demo de noticias F5")
        page.get_by_label("CSV de Investing.com Holdings").set_input_files(CSV)
        page.get_by_role("button", name="Vista previa").click()
        page.get_by_role("button", name="Importar", exact=True).click()
        news = page.get_by_role("region", name="Noticias")
        expect(news.get_by_role("button", name="Actualizar noticias")).to_be_enabled()
        expect(news.locator("#news-portfolio")).to_have_text("Investing.com · Demo de noticias F5 · Valoración del CSV")
        assert not any("/api/news/selections" in url for url in submitted)

        editor = news.get_by_text("Configurar fuentes", exact=True)
        editor.focus()
        page.keyboard.press("Enter")
        expect(news.get_by_role("button", name="Guardar fuentes")).to_be_enabled()
        citadel = news.get_by_role("checkbox", name="Activar Citadel Securities · Market Insights")
        citadel.press("Space")
        expect(citadel).not_to_be_checked()
        news.get_by_role("checkbox", name="Centros de datos").check()
        news.get_by_label("Máximo de noticias").fill("2")
        news.get_by_role("button", name="Guardar fuentes").click()
        expect(news.get_by_text("Preferencias guardadas.", exact=False)).to_be_visible()
        editor.press("Enter")
        news.get_by_label("Periodo", exact=True).select_option("demo")
        s1 = prepare(page, address)
        top = news.locator("#news-selection > ol > li > h3")
        expect(top).to_have_text(["Microsoft presenta novedades de Azure", "NVIDIA presents a new accelerator"])
        expect(news.locator("#news-selection").get_by_text("Simulada", exact=False).first).to_be_visible()
        detail = news.get_by_text("Ver evidencia de Microsoft presenta novedades de Azure", exact=True)
        detail.press("Enter")
        evidence = detail.locator("..")
        expect(evidence.get_by_text("Versión documental", exact=False)).to_be_visible()
        expect(evidence.get_by_role("link", name="Abrir sección de referencia")).to_be_visible()
        news.get_by_text("Por qué quedó fuera", exact=True).press("Enter")
        expect(news.get_by_role("heading", name="Centros de datos y diseño de redes")).to_be_visible()

        editor.press("Enter")
        news.get_by_role("checkbox", name="Activar Investing.com · Noticias").uncheck()
        news.get_by_role("button", name="Guardar fuentes").click()
        expect(news.get_by_text("Preferencias guardadas.", exact=False)).to_be_visible()
        editor.press("Enter")
        clock[0] += timedelta(minutes=1)
        s2 = prepare(page, address)
        assert s2 != s1
        expect(top).to_have_text(["NVIDIA presents a new accelerator", "Centros de datos y diseño de redes"])
        news.get_by_label("Bandejas guardadas").select_option(s1)
        expect(news.locator("[data-selection-id]")).to_have_text(s1)
        expect(top).to_have_text(["Microsoft presenta novedades de Azure", "NVIDIA presents a new accelerator"])
        page.reload()
        expect(news.locator("[data-selection-id]")).to_have_text(s1)
        expect(top).to_have_text(["Microsoft presenta novedades de Azure", "NVIDIA presents a new accelerator"])
        assert sum(url.endswith("/api/news/selections") for url in submitted) == 2
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")

        editor.press("Enter")
        for source in news.locator('input[name="enabled"]').all():
            source.uncheck()
        news.get_by_role("button", name="Guardar fuentes").click()
        expect(news.get_by_text("Preferencias guardadas.", exact=False)).to_be_visible()
        prepare(page, address)
        expect(news.get_by_text("Todas las fuentes están desactivadas.", exact=True)).to_be_visible()
        expect(top).to_have_count(0)

        news.get_by_label("Añadir enlace de lectura").fill("https://example.org/lectura")
        news.get_by_role("button", name="Guardar fuentes").click()
        expect(news.get_by_text("Preferencias guardadas.", exact=False)).to_be_visible()
        prepare(page, address)
        expect(news.get_by_text("Las fuentes activas son enlaces de lectura manual.", exact=True)).to_be_visible()
        news.get_by_text("Cobertura de fuentes", exact=True).press("Enter")
        manual = news.locator('#news-selection details').get_by_role("link", name="Abrir enlace de lectura")
        expect(manual).to_have_attribute("href", "https://example.org/lectura")

        news.get_by_role("checkbox", name="Activar Andreessen Horowitz · News & Content").check()
        news.get_by_role("checkbox", name="Activar Sequoia Capital · Perspective").check()
        news.get_by_role("button", name="Guardar fuentes").click()
        expect(news.get_by_text("Preferencias guardadas.", exact=False)).to_be_visible()
        fetch = SampleAdapter.fetch

        def simulate_failure(self, section, *args):
            if section.source_id == "a16z":
                raise OSError("Fallo simulado")
            return fetch(self, section, *args)

        monkeypatch.setattr(SampleAdapter, "fetch", simulate_failure)
        prepare(page, address)
        expect(news.get_by_text("Cobertura parcial.", exact=False)).to_be_visible()
        news.get_by_text("Cobertura de fuentes", exact=True).press("Enter")
        expect(news.get_by_text("Falló", exact=False)).to_be_visible()
        expect(top).to_have_text(["Centros de datos y diseño de redes"])
        assert not failures
        assert not external
        assert not any("/api/analyses" in url or "refresh-prices" in url for url in submitted)
        with closing(db.connect(path)) as conn:
            assert conn.execute("SELECT count(*) FROM analysis_runs").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM reports").fetchone()[0] == 0
        browser.close()
    print(f"F5 a 390 px · bandejas S1={s1}, S2={s2}")


def test_dashboard_imports_and_updates_news_for_two_new_issuers(dashboard, monkeypatch):
    address, _, _ = dashboard
    fixture_dir = CSV.parent
    calls = []

    class Response(BytesIO):
        def geturl(self):
            return calls[-1]

    def transport(request, timeout):
        url = request.full_url
        calls.append(url)
        if url == SEC_DIRECTORY_URL:
            return Response((fixture_dir / "f8_sec_directory.json").read_bytes())
        assert url in {f"{BASE}CIK{cik}.json" for cik in ("0000320193", "0001234567")}
        cik = url.removeprefix(BASE + "CIK").removesuffix(".json")
        payload = {"cik": int(cik), "filings": {"files": [], "recent": {
            "form": ["8-K"], "accessionNumber": [f"{cik}-26-000024"], "filingDate": ["2026-11-25"],
            "acceptanceDateTime": ["2026-11-25T15:00:00Z"],
        }}}
        return Response(json.dumps(payload).encode())

    def editorial(self, section, *args):
        assert section.key == ("investing", "noticias")
        return Page(entries=(
            _sample("apple", 26, "news", "Apple presenta nuevos productos"),
            _sample("orion", 26, "news", "Orion Robotics anuncia nuevos productos"),
        ))

    edgar = EdgarClient("operador@example.test", transport)
    monkeypatch.setattr(jobs, "configured_edgar", lambda: edgar)
    monkeypatch.setattr("app.news.ingestion.configured_edgar", lambda: edgar)
    monkeypatch.setattr(SampleAdapter, "fetch", editorial)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(address + "/") else route.abort())
        page.goto(address)
        page.get_by_role("button", name="Importar cartera", exact=True).click()
        page.get_by_label("Cuenta de Investing.com").fill("Apple y Orion F8")
        page.get_by_label("CSV de Investing.com Holdings").set_input_files(fixture_dir / "f8_holdings.csv")
        page.get_by_role("button", name="Vista previa").click()
        page.get_by_role("button", name="Importar", exact=True).click()
        news = page.get_by_role("region", name="Noticias")
        expect(news.locator("#news-portfolio")).to_contain_text("Valoración del CSV")
        assert calls == []
        news.get_by_text("Configurar fuentes", exact=True).click()
        for source in news.locator('input[name="enabled"]').all():
            source.uncheck()
        news.get_by_role("checkbox", name="Activar Investing.com · Noticias").check()
        news.get_by_role("checkbox", name="Activar SEC EDGAR · Presentaciones").check()
        news.get_by_label("Máximo de noticias").fill("10")
        news.get_by_role("button", name="Guardar fuentes").click()
        expect(news.get_by_text("Preferencias guardadas.", exact=False)).to_be_visible()
        news.get_by_text("Configurar fuentes", exact=True).click()
        selection = prepare(page, address)
        for title, excerpt in (("Apple presenta nuevos productos", "Apple"),
                               ("Orion Robotics anuncia nuevos productos", "Orion Robotics"),
                               ("Apple Inc. · Presentación 8-K", "0000320193"),
                               ("Orion Robotics Inc. · Presentación 8-K", "0001234567")):
            expect(news.get_by_role("heading", name=title, exact=True)).to_be_visible()
            detail = news.get_by_text(f"Ver evidencia de {title}", exact=True)
            detail.click()
            expect(detail.locator("..").locator("blockquote")).to_have_text(excerpt)
        expect(news.locator("#news-selection > ol > li")).to_have_count(4)
        assert calls == [SEC_DIRECTORY_URL, BASE + "CIK0000320193.json", BASE + "CIK0001234567.json"]
        page.reload()
        expect(page.locator("[data-selection-id]")).to_have_text(selection)
        expect(news.locator("#news-selection > ol > li")).to_have_count(4)
        browser.close()
    print(f"F8 · bandeja {selection} · SEC y canal editorial simulados")


def test_dashboard_shows_issuer_headline_dates_and_source_citation(dashboard, monkeypatch):
    address, _, _ = dashboard
    calls = []
    cik, accession = "0001045810", "0001045810-26-000090"
    folder = archive_folder(cik, accession)
    primary, exhibit = "nvda-20261122.htm", "nov23pressrelease.htm"
    title = "NVIDIA Board Reinstates Jensen Huang as President, CEO and Board Director"
    filings = {"cik": int(cik), "filings": {"files": [], "recent": {
        "form": ["8-K"], "accessionNumber": [accession], "filingDate": ["2026-11-23"],
        "acceptanceDateTime": ["2026-11-23T13:57:54Z"], "primaryDocument": [primary],
    }}}
    responses = {
        f"{BASE}CIK{cik}.json": json.dumps(filings).encode(),
        folder + primary: (CSV.parent / "f9_nvda_primary.htm").read_bytes(),
        folder + exhibit: (CSV.parent / "f9_nvda_press.htm").read_bytes(),
    }

    class Response(BytesIO):
        def __init__(self, url):
            super().__init__(responses[url])
            self.url = url

        def geturl(self):
            return self.url

    def transport(request, timeout):
        calls.append(request.full_url)
        return Response(request.full_url)

    edgar = EdgarClient("operador@example.test", transport)
    monkeypatch.setattr("app.news.ingestion.configured_edgar", lambda: edgar)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(address + "/") else route.abort())
        page.goto(address)
        page.get_by_role("button", name="Importar cartera", exact=True).click()
        page.get_by_label("Cuenta de Investing.com").fill("NVIDIA F9")
        page.get_by_label("CSV de Investing.com Holdings").set_input_files({
            "name": "nvda.csv", "mimeType": "text/csv",
            "buffer": b"Symbol,Name,Exchange,Quantity\nNVDA,NVIDIA,Nasdaq,3\n",
        })
        page.get_by_role("button", name="Vista previa").click()
        page.get_by_role("button", name="Importar", exact=True).click()
        news = page.get_by_role("region", name="Noticias")
        expect(news.locator("#news-portfolio")).to_contain_text("Valoración del CSV")
        news.get_by_text("Configurar fuentes", exact=True).click()
        for source in news.locator('input[name="enabled"]').all():
            source.uncheck()
        news.get_by_role("checkbox", name="Activar SEC EDGAR · Presentaciones").check()
        news.get_by_role("button", name="Guardar fuentes").click()
        expect(news.get_by_text("Preferencias guardadas.", exact=False)).to_be_visible()
        news.get_by_text("Configurar fuentes", exact=True).click()
        selection = prepare(page, address)
        card = news.locator("#news-selection > ol > li")
        expect(card.get_by_role("heading", name=title, exact=True)).to_be_visible()
        for label in ("Titular del emisor", "Presentada 2026-11-23", "Fecha del hecho 2026-11-22"):
            expect(card.get_by_text(label, exact=False)).to_be_visible()
        card.get_by_text(f"Ver evidencia de {title}", exact=True).click()
        expect(card.locator("blockquote")).to_have_text(title)
        expect(card.get_by_text("Exhibit 99.1", exact=False)).to_be_visible()
        expect(card.get_by_role("link", name="Abrir pasaje en SEC EDGAR")).to_have_attribute("href", folder + exhibit)
        expect(card.get_by_role("link", name="Abrir fuente de la fecha del hecho")).to_have_attribute("href", folder + primary)
        assert calls == list(responses)
        page.reload()
        expect(news.locator("[data-selection-id]")).to_have_text(selection)
        expect(card.get_by_role("heading", name=title)).to_be_visible()
        assert calls == list(responses)
        browser.close()
    print(f"F9 · bandeja {selection} · expediente SEC simulado")
