"""TOP-66. Проверки страниц, ресурсов и запуска локального сервера TopTest."""

import io
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

# Используем тот же обработчик HTTP-запросов в памяти, что и в test_server.py.
if __package__:
    from .test_server import ROOT, database, request, server
else:
    from test_server import ROOT, database, request, server


class FrontendRouteTests(unittest.TestCase):
    def assert_file_response(self, url, filename, mime):
        status, headers, body = request("GET", url)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), mime)
        self.assertEqual(headers.get_content_charset(), "utf-8")
        self.assertEqual(int(headers["Content-Length"]), len(body))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertTrue(body.strip())
        self.assertEqual(body, (ROOT / "frontend" / filename).read_bytes())

    def test_application_pages(self):
        pages = {
            "/registration": "registration.html",
            "/login": "login.html",
            "/blog": "feed.html",
            "/createPost": "create-post.html",
        }
        for route, filename in pages.items():
            for suffix in ("", "/", "?source=demo"):
                with self.subTest(url=route + suffix):
                    self.assert_file_response(route + suffix, filename, "text/html")

    def test_post_page_by_id(self):
        for url in ("/posts/1", "/posts/42/", "/posts/123?source=feed"):
            with self.subTest(url=url):
                self.assert_file_response(url, "post.html", "text/html")

    def test_invalid_post_routes_return_404(self):
        for url in ("/posts/", "/posts/abc", "/posts/1/2", "/posts/" + "1" * 20):
            with self.subTest(url=url):
                self.assertEqual(request("GET", url)[0], 404)

    def test_stylesheets_and_scripts(self):
        pages = ("registration", "login", "feed", "create-post", "post")
        for extension, common, mime in (("css", "theme", "text/css"),
                                        ("js", "session", "text/javascript")):
            for name in (*pages, common):
                filename = f"{name}.{extension}"
                with self.subTest(filename=filename):
                    self.assert_file_response("/frontend/" + filename, filename, mime)

    def test_missing_frontend_file_returns_404(self):
        # Имитируем неполную установку, не перемещая файлы приложения.
        with tempfile.TemporaryDirectory() as empty_dir:
            with patch.object(server, "FRONTEND", Path(empty_dir)):
                for url in ("/login", "/posts/1", "/frontend/session.js"):
                    with self.subTest(url=url):
                        self.assertEqual(request("GET", url)[0], 404)


class ServerStartupTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.db_path = Path(folder) / "test.db"
        self.enterContext(patch.object(database, "DB_PATH", self.db_path))

    def start_and_stop(self):
        # Запускаем точку входа с настоящей временной SQLite. Сетевой порт
        # остаётся свободным, а KeyboardInterrupt имитирует нажатие Ctrl+C.
        output = io.StringIO()
        with patch("http.server.ThreadingHTTPServer", autospec=True) as factory:
            httpd = factory.return_value
            httpd.__enter__.return_value = httpd
            httpd.serve_forever.side_effect = KeyboardInterrupt
            with redirect_stdout(output):
                module = runpy.run_path(str(ROOT / "backend" / "server.py"),
                                        run_name="__main__")
            factory.assert_called_once_with(("127.0.0.1", 8000), module["Handler"])
            httpd.serve_forever.assert_called_once_with()
            httpd.__exit__.assert_called_once_with(None, None, None)
        return output.getvalue()

    def test_startup_creates_tables_and_handles_ctrl_c(self):
        output = self.start_and_stop()
        self.assertNotIn("Не найден файл", output)
        for path in ("/login", "/registration", "/docs", "/openapi.yaml"):
            self.assertIn("http://127.0.0.1:8000" + path, output)
        self.assertIn("Сервер остановлен", output)
        self.assertTrue(self.db_path.is_file())
        with closing(sqlite3.connect(self.db_path)) as db:
            rows = db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            self.assertTrue({"users", "sessions", "posts", "images"} <= {r[0] for r in rows})

    def test_startup_warns_when_openapi_is_missing(self):
        is_file = Path.is_file

        def without_spec(path):
            return path != server.SPEC and is_file(path)

        with patch.object(Path, "is_file", without_spec):
            output = self.start_and_stop()
        self.assertIn(f"Не найден файл: {server.SPEC}", output)
        self.assertIn("Сервер остановлен", output)


if __name__ == "__main__":
    unittest.main()
