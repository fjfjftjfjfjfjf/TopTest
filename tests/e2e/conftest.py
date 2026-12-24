"""Настоящий Chromium + HTTP-сервер TopTest + изолированная SQLite для каждого теста."""

import json
import sys
import threading
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import allure
import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import database
import posts
import registration
import server


@dataclass(frozen=True)
class App:
    url: str
    db: Path
    uploads: Path


@pytest.fixture
def app(tmp_path, monkeypatch):
    # Не открываем реальную backend/toptest.db и не пишем в backend/uploads.
    db_path = tmp_path / "e2e.db"
    uploads = tmp_path / "uploads"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(posts, "UPLOADS", uploads)
    # Обработчик аватаров строит путь относительно registration.py.
    monkeypatch.setattr(registration, "__file__", str(tmp_path / "registration.py"))
    database.init_db()

    class TestHandler(server.Handler):
        def log_message(self, format, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), TestHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield App(
            f"http://127.0.0.1:{httpd.server_port}",
            db_path,
            uploads,
        )
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def page(browser, app):
    context = browser.new_context(
        viewport={"width": 1440, "height": 1024},
        locale="ru-RU",
        timezone_id="UTC",
    )
    page = context.new_page()
    page.set_default_timeout(10000)
    network = []

    def record(response):
        url = urlsplit(response.url)
        if url.path.startswith("/api/"):
            # Ни тела запроса, ни пароли, ни токены в отчёт не записываются.
            network.append({
                "method": response.request.method,
                "path": url.path,
                "status": response.status,
            })

    page.on("response", record)
    try:
        yield page
    finally:
        if not page.is_closed():
            try:
                allure.attach(page.screenshot(full_page=True, animations="disabled"),
                              name="Экран браузера", attachment_type=allure.attachment_type.PNG)
            except Exception:
                # Не заменяем результат теста ошибкой создания вложения.
                pass
        allure.attach(json.dumps(network, ensure_ascii=False, indent=2),
                      name="HTTP-запросы (без секретов)",
                      attachment_type=allure.attachment_type.JSON)
        context.close()
