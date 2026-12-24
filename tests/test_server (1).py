import base64
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from http.client import HTTPResponse
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import database
import posts
import server


def request(method, path, body=b"", content_type="application/json"):
    """Передаём HTTP-запрос обработчику через буфер в памяти, без сетевого порта."""
    headers = (
        f"{method} {path} HTTP/1.0\r\n"
        "Host: localhost\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n\r\n"
    )
    client = Mock()
    client.makefile.return_value = io.BytesIO(headers.encode("ascii") + body)
    output = io.BytesIO()
    client.sendall.side_effect = output.write
    with patch.object(server.Handler, "log_message"):
        server.Handler(client, ("127.0.0.1", 0), Mock())

    # Читаем статус, заголовки и тело ответа так же, как HTTP-клиент.
    response_socket = Mock()
    response_socket.makefile.return_value = io.BytesIO(output.getvalue())
    with HTTPResponse(response_socket) as response:
        response.begin()
        return response.status, response.headers, response.read()


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(database, "DB_PATH", self.temp / "test.db"))

    def test_home_and_database(self):
        with redirect_stdout(io.StringIO()):
            database.init_db()
        status, _, text = request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("База данных подключена", text.decode("utf-8"))

    def test_swagger_ui_uses_local_spec(self):
        for path in ("/docs", "/docs/"):
            with self.subTest(path=path):
                status, headers, body = request("GET", path)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get_content_type(), "text/html")
                self.assertIn(b"SwaggerUIBundle", body)
                self.assertIn(b"/openapi.yaml", body)

    def test_openapi_file_and_five_paths(self):
        spec = ROOT / "docs" / "swagger" / "openapi.yaml"
        self.assertTrue(spec.is_file(), "Проверь имя и путь docs/swagger/openapi.yaml")
        status, headers, body = request("GET", "/openapi.yaml")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/yaml")
        self.assertEqual(body, spec.read_bytes())
        lines = {line.strip() for line in body.decode("utf-8-sig").splitlines()}
        for path in ("/api/registration", "/api/login", "/api/createPost",
                     "/api/posts", "/api/posts/{post_id}"):
            with self.subTest(path=path):
                self.assertIn(path + ":", lines)

    def test_missing_openapi_file_404(self):
        # Подменяем путь только на время теста. Настоящий файл остаётся на месте.
        with patch.object(server, "SPEC", self.temp / "missing.yaml"):
            self.assertEqual(request("GET", "/openapi.yaml")[0], 404)

    def test_posts_require_token(self):
        for method, path in (("GET", "/api/posts"), ("GET", "/api/posts/3"),
                             ("POST", "/api/createPost")):
            with self.subTest(method=method, path=path):
                status, _, body = request(method, path)
                self.assertEqual(status, 403)
                self.assertEqual(json.loads(body)["code"], 403)

    def test_login_without_password_400(self):
        status, _, body = request("POST", "/api/login", b'{"username":"Example42"}')
        self.assertEqual(status, 400)
        self.assertIn("password", json.loads(body)["message"])

    def test_registration_empty_form_400(self):
        form = (b'--test\r\nContent-Disposition: form-data; name="username"\r\n'
                b'\r\n\r\n--test--\r\n')
        status, _, body = request("POST", "/api/registration", form,
                                  "multipart/form-data; boundary=test")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["message"][0]["code"], "3")

    def test_image_route(self):
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
            "+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        filename = "a" * 32 + ".png"
        (self.temp / filename).write_bytes(png)
        with patch.object(posts, "UPLOADS", self.temp):
            status, headers, body = request("GET", "/uploads/" + filename)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")
        self.assertEqual(body, png)

    def test_unknown_route_404(self):
        for method in ("GET", "POST"):
            with self.subTest(method=method):
                self.assertEqual(request(method, "/unknown")[0], 404)


if __name__ == "__main__":
    unittest.main()
