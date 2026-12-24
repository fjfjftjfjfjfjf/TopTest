from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re

from database import connect, init_db
from registration import register
from auth import login
from posts import create_post, show_photo
from feed import get_posts


# Путь к спецификации OpenAPI

ROOT = Path(__file__).resolve().parent.parent

SPEC = ROOT / "docs" / "swagger" / "openapi.yaml"

# Страницы и ресурсы Frontend. Разрешены только перечисленные маршруты.
FRONTEND = ROOT / "frontend"
# Все пять страниц, без произвольного доступа к файловой системе.
FRONTEND_FILES = {
    "/registration": ("registration.html", "text/html; charset=utf-8"),
    "/registration/": ("registration.html", "text/html; charset=utf-8"),
    "/login": ("login.html", "text/html; charset=utf-8"),
    "/login/": ("login.html", "text/html; charset=utf-8"),
    "/blog": ("feed.html", "text/html; charset=utf-8"),
    "/blog/": ("feed.html", "text/html; charset=utf-8"),
    "/createPost": ("create-post.html", "text/html; charset=utf-8"),
    "/createPost/": ("create-post.html", "text/html; charset=utf-8"),
}
for name in ("registration", "login", "feed", "create-post", "post"):
    FRONTEND_FILES[f"/frontend/{name}.css"] = (f"{name}.css", "text/css; charset=utf-8")
    FRONTEND_FILES[f"/frontend/{name}.js"] = (f"{name}.js", "text/javascript; charset=utf-8")
FRONTEND_FILES["/frontend/theme.css"] = ("theme.css", "text/css; charset=utf-8")
FRONTEND_FILES["/frontend/session.js"] = ("session.js", "text/javascript; charset=utf-8")



# Страница Swagger UI

PAGE = """<!doctype html>
<html lang="ru">

<head>

    <meta charset="utf-8">

    <title>TopTest — Swagger UI</title>

    <link
        rel="stylesheet"
        href="https://unpkg.com/swagger-ui-dist@5.36.0/swagger-ui.css"
    >

</head>

<body>

    <div id="swagger-ui">
        Загрузка Swagger UI…
    </div>

    <script src="https://unpkg.com/swagger-ui-dist@5.36.0/swagger-ui-bundle.js">
    </script>

    <script>

        if (window.SwaggerUIBundle) {

            SwaggerUIBundle({
                url: "/openapi.yaml",
                dom_id: "#swagger-ui",
                validatorUrl: null,
                persistAuthorization: false
            });

        } else {

            document.getElementById("swagger-ui").textContent =
                "Не удалось загрузить Swagger UI. Проверь доступ к unpkg.com.";

        }

    </script>

</body>

</html>"""


class Handler(BaseHTTPRequestHandler):

    # Отправка файлов и страниц

    def send_data(self, body, mime):

        self.send_response(200)

        self.send_header("Content-Type", mime)

        self.send_header(
            "Content-Length",
            str(len(body))
        )

        self.send_header(
            "Cache-Control",
            "no-store"
        )

        self.send_header(
            "Content-Security-Policy",
            "connect-src 'self'"
        )

        self.end_headers()

        self.wfile.write(body)

    # Обработка GET-запросов

    def do_GET(self):

        path = self.path.split("?", 1)[0]

        # Страницы и статические файлы Frontend
        page = FRONTEND_FILES.get(path)
        if re.fullmatch(r"/posts/[0-9]{1,19}/?", path):
            page = ("post.html", "text/html; charset=utf-8")
        if page:
            filename, mime = page
            file = FRONTEND / filename
            if not file.is_file():
                return self.send_error(404)
            return self.send_data(file.read_bytes(), mime)

        # Swagger UI

        if path in ("/docs", "/docs/"):

            return self.send_data(
                PAGE.encode(),
                "text/html; charset=utf-8"
            )

        # Получение спецификации OpenAPI

        if path == "/openapi.yaml":

            if not SPEC.is_file():

                return self.send_error(
                    404,
                    "Missing docs/swagger/openapi.yaml"
                )

            return self.send_data(
                SPEC.read_bytes(),
                "application/yaml"
            )

        # Получение списка публикаций

        if path == "/api/posts":

            return get_posts(self)

        # Получение отдельной публикации

        if path.startswith("/api/posts/"):

            return get_posts(
                self,
                path[len("/api/posts/"):]
            )

        # Получение изображения

        if path.startswith("/uploads/"):

            return show_photo(self)

        # Проверка подключения к базе данных

        if path == "/":

            with closing(connect()) as db:

                db.execute(
                    "SELECT id FROM users LIMIT 0"
                )

            text = (
                "TopTest работает. "
                "База данных подключена. "
                "Swagger UI: /docs"
            )

            return self.send_data(
                text.encode(),
                "text/plain; charset=utf-8"
            )

        self.send_error(404)

    # Обработка POST-запросов

    def do_POST(self):

        # Регистрация пользователя

        if self.path == "/api/registration":

            return register(self)

        # Авторизация пользователя

        if self.path == "/api/login":

            return login(self)

        # Создание поста

        if self.path == "/api/createPost":

            return create_post(self)

        self.send_error(404)


# Запуск локального сервера

if __name__ == "__main__":

    init_db()

    if not SPEC.is_file():

        print("Не найден файл:", SPEC)

    with ThreadingHTTPServer(
        ("127.0.0.1", 8000),
        Handler
    ) as server:

        print("Сервер TopTest успешно запущен")
        print()
        print("Вход в приложение:")
        print("http://127.0.0.1:8000/login")
        print()
        print("Проверка сервера:")
        print("http://127.0.0.1:8000/")
        print()
        print("Регистрация:")
        print("http://127.0.0.1:8000/registration")
        print()
        print("Swagger UI:")
        print("http://127.0.0.1:8000/docs")
        print()
        print("Спецификация OpenAPI:")
        print("http://127.0.0.1:8000/openapi.yaml")
        print()
        print("Доступные методы API:")
        print("POST /api/registration")
        print("POST /api/login")
        print("POST /api/createPost")
        print("GET  /api/posts")
        print("GET  /api/posts/{post_id}")

        try:

            server.serve_forever()

        except KeyboardInterrupt:

            print("Сервер остановлен.")
