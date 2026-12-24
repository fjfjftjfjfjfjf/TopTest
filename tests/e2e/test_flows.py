"""UI/E2E TopTest: каждый тест независим, системные данные — только тестовые."""

import base64
import json
import re
import sqlite3
import struct
import zlib
from contextlib import closing
from datetime import date
from urllib.parse import urlsplit

import allure
from playwright.sync_api import expect


USER = {
    "firstName": "Иван",
    "lastName": "Иванов",
    "username": "E2eUser2026",
    "phone": "+70000000091",
    "birthDay": "1998-04-15",
    "password": "TestPass1!",
}
POST = {
    "title": "Проверка TopTest",
    "description": "Краткое описание публикации",
    "content": "Публикация создана через пользовательский интерфейс.",
}
EMPTY = "Это значение не должно быть пустым"
LENGTH = "Значение не должно быть менее 3 и более 20 символов"
LOGIN_LENGTH = "Неправильный логин. Может быть не менее 3 и не более 20 символов"
LOGIN_CHARS = "Неправильный логин. Может состоять только из латинских букв и цифр, без спецсимволов"


def png_fixture(exact_size=None):
    """Небольшое корректное тестовое PNG, не фотография пользователя."""
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    width, height = 80, 48
    rows = b"".join(b"\x00" + bytes((90, 160, 150)) * width for _ in range(height))
    start = (b"\x89PNG\r\n\x1a\n" +
             chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
             chunk(b"IDAT", zlib.compress(rows)))
    end = chunk(b"IEND", b"")
    if exact_size is not None:
        # Корректный ancillary tEXt chunk доводит размер до границы 2 МиБ.
        padding = exact_size - len(start) - len(end) - 12
        assert padding >= 5
        start += chunk(b"tEXt", b"note\x00" + b"x" * (padding - 5))
    return start + end


PNG = png_fixture()
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwg"
    "JC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIy"
    "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAwAFADASIAAhEBAxEB/8QA"
    "HwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIh"
    "MUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW"
    "V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXG"
    "x8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQF"
    "BgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAV"
    "YnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOE"
    "hYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq"
    "8vP09fb3+Pn6/9oADAMBAAIRAxEAPwC1RRRWx4IUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFF"
    "ABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFAH//2Q=="
)


def sql(app, statement, params=()):
    with closing(sqlite3.connect(app.db)) as conn:
        return conn.execute(statement, params).fetchall()


def api_response(path, method="GET"):
    return lambda r: urlsplit(r.url).path == path and r.request.method == method


def birthday(age):
    today = date.today()
    try:
        return today.replace(year=today.year - age).isoformat()
    except ValueError:
        return today.replace(year=today.year - age, day=28).isoformat()


def no_api_request(page, path):
    sent = []
    page.on("request", lambda r: sent.append(r.method) if urlsplit(r.url).path == path else None)
    return sent


def fill_registration(page, user=USER):
    for name, value in user.items():
        page.locator("#" + name).fill(value)


def register(page, app, user=USER, avatar=False):
    with allure.step("Открыть форму и зарегистрировать тестового пользователя"):
        page.goto(app.url + "/registration")
        fill_registration(page, user)
        if avatar:
            page.locator("#image").set_input_files({
                "name": "avatar.png", "mimeType": "image/png", "buffer": PNG
            })
            expect(page.locator("#avatar-preview")).to_be_visible()
        with page.expect_response(api_response("/api/registration", "POST")) as result:
            page.locator("#register-button").click()
        response = result.value
        assert response.status == 200
        item = response.json()["item"]
        assert item["username"] == user["username"]
        assert item["status"] == "active"
        expect(page.locator("#form-message")).to_contain_text("Аккаунт успешно создан")
        assert item["id"] > 0
        return item


def submit_and_follow(page, button, path, next_request):
    """Сохранить ответ POST до перехода, затем проверить GET новой страницы."""
    bodies = []

    def forward(route):
        # Отправляем ровно один запрос на настоящий сервер TopTest.
        # Сохраняем тело до того, как JS прочитает его и сменит страницу.
        upstream = route.fetch(max_redirects=0)
        bodies.append(upstream.body())
        route.fulfill(response=upstream)

    page.route("**" + path, forward, times=1)
    with page.expect_response(next_request) as following:
        with page.expect_response(api_response(path, "POST")) as submitted:
            page.locator(button).click()
        assert submitted.value.status == 200, f"{path}: HTTP {submitted.value.status}"
    assert len(bodies) == 1, f"Не удалось сохранить ответ {path}"
    assert following.value.status == 200
    return json.loads(bodies[0]), following.value


def login(page, app, user=USER):
    with allure.step("Выполнить вход и перейти в ленту"):
        page.goto(app.url + "/login")
        page.locator("#username").fill(user["username"])
        page.locator("#password").fill(user["password"])
        payload, feed = submit_and_follow(
            page, "#login-button", "/api/login", api_response("/api/posts")
        )
        assert payload["username"] == user["username"]
        assert payload["roles"] == ["R_USER"]
        assert bool(payload["token"])
        assert feed.request.header_value("x-auth-token") == payload["token"]
        expect(page).to_have_url(app.url + "/blog")
        return payload["id"]


def open_create(page, app):
    page.get_by_role("link", name="Создать пост").click()
    expect(page).to_have_url(app.url + "/createPost")


def fill_post(page, fields=POST):
    for name, value in fields.items():
        page.locator("#" + name).fill(value)


def check_image(locator):
    expect(locator).to_be_visible()
    # Наличие <img> ещё не означает, что фотография действительно загружена.
    expect(locator).to_have_js_property("complete", True)
    # Проверка naturalWidth повторяется встроенным ожиданием Playwright.
    expect(locator).not_to_have_js_property("naturalWidth", 0)


def save_post(page, app):
    with allure.step("Сохранить публикацию и дождаться детальной страницы"):
        def is_post_detail(response):
            return (response.request.method == "GET" and
                    re.fullmatch(r"/api/posts/[0-9]+", urlsplit(response.url).path) is not None)

        payload, detail = submit_and_follow(
            page, "#save-button", "/api/createPost", is_post_detail
        )
        item = payload["item"]
        assert urlsplit(detail.url).path == f"/api/posts/{item['id']}"
        assert detail.json() == item
        expect(page).to_have_url(app.url + f"/posts/{item['id']}")
        expect(page.locator("#post-title")).to_have_text(item["title"])
        expect(page.locator("#post-content")).to_have_text(item["content"])
        return item


def create(page, app, fields=POST, photo=False):
    open_create(page, app)
    fill_post(page, fields)
    if photo:
        page.locator("#image").set_input_files({
            "name": "post.png", "mimeType": "image/png", "buffer": PNG
        })
        check_image(page.locator("#image-preview"))
    return save_post(page, app)


def back_to_feed(page, app):
    with page.expect_response(api_response("/api/posts")) as result:
        page.get_by_role("link", name="Назад").click()
    assert result.value.status == 200
    expect(page).to_have_url(app.url + "/blog")
    return result.value.json()


def ready_user(page, app):
    item = register(page, app)
    assert login(page, app) == item["id"]
    return item


@allure.epic("TopTest")
@allure.feature("Регистрация")
@allure.title("TOP-19 · 01. Регистрация через UI и запись в SQLite")
def test_01_registration(page, app):
    item = register(page, app)
    rows = sql(app, "SELECT username, first_name, last_name, status, avatar_id FROM users WHERE id=?", (item["id"],))
    assert rows == [(USER["username"], USER["firstName"], USER["lastName"], "active", None)]
    password_hash = sql(app, "SELECT password_hash FROM users WHERE id=?", (item["id"],))[0][0]
    assert password_hash.startswith("pbkdf2_sha256$")
    assert password_hash != USER["password"]


@allure.epic("TopTest")
@allure.feature("Авторизация")
@allure.title("TOP-22 · 02. Вход, токен и переход в блог")
def test_02_login(page, app):
    user = register(page, app)
    assert login(page, app) == user["id"]
    expect(page.locator("#feed-status")).to_have_text("Пока нет публикаций")
    assert sql(app, "SELECT user_id FROM sessions") == [(user["id"],)]


@allure.epic("TopTest")
@allure.feature("Создание поста")
@allure.title("TOP-34 · 03. Создание поста с изображением, запись в БД")
def test_03_create_post(page, app):
    user = ready_user(page, app)
    item = create(page, app, photo=True)
    assert item["authorId"] == user["id"]
    assert item["description"] == POST["description"]
    assert item["mainImage"]["cdnUrl"].startswith("/uploads/")
    check_image(page.locator("#post-photo img"))
    expect(page.locator("#post-photo .photo-placeholder")).to_be_hidden()
    row = sql(app, "SELECT title, description, content, author_id, main_image_id FROM posts WHERE id=?", (item["id"],))
    assert row == [(POST["title"], POST["description"], POST["content"], user["id"], item["mainImage"]["id"])]
    allure.attach(json.dumps({"post_id": item["id"], "author_id": user["id"], **POST},
                             ensure_ascii=False, indent=2),
                  name="Данные тестовой записи SQLite", attachment_type=allure.attachment_type.JSON)


@allure.epic("TopTest")
@allure.feature("Лента")
@allure.title("TOP-37 · 04. Сортировка, две колонки Web и одна Mobile")
def test_04_feed(page, app):
    ready_user(page, app)
    first = create(page, app, {**POST, "title": "Первый пост"})
    back_to_feed(page, app)
    second = create(page, app, {**POST, "title": "Второй пост"})
    back_to_feed(page, app)
    third = create(page, app, {**POST, "title": "Третий пост"})
    back_to_feed(page, app)
    latest = create(page, app, {**POST, "title": "Новый пост"}, photo=True)
    items = back_to_feed(page, app)
    assert [p["id"] for p in items] == [latest["id"], third["id"], second["id"], first["id"]]
    titles = page.locator("#post-grid .post-title")
    expect(titles).to_have_text(["Новый пост", "Третий пост", "Второй пост", "Первый пост"])
    cards = page.locator("#post-grid .post-card")
    check_image(cards.nth(0).locator("img"))
    expect(cards.nth(1).locator(".photo-placeholder")).to_have_text("НЕТ ФОТО")
    first_box, second_box = cards.nth(0).bounding_box(), cards.nth(1).bounding_box()
    assert abs(first_box["y"] - second_box["y"]) <= 2
    assert second_box["x"] > first_box["x"]
    allure.attach(page.screenshot(full_page=True), "Лента Web", allure.attachment_type.PNG)
    page.set_viewport_size({"width": 390, "height": 844})
    # Карточки после адаптации находятся друг под другом.
    first_box, second_box = cards.nth(0).bounding_box(), cards.nth(1).bounding_box()
    assert abs(first_box["x"] - second_box["x"]) <= 2
    assert second_box["y"] > first_box["y"]
    expect(page.get_by_role("link", name="Создать пост")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("document.documentElement.scrollHeight > innerHeight")
    cards.last.scroll_into_view_if_needed()
    assert page.evaluate("scrollY > 0")


@allure.epic("TopTest")
@allure.feature("Просмотр поста")
@allure.title("TOP-43 · 05. Открытие поста из ленты, дата и заглушка")
def test_05_post_detail(page, app):
    ready_user(page, app)
    item = create(page, app)
    assert item["mainImage"] is None
    back_to_feed(page, app)
    with page.expect_response(api_response(f"/api/posts/{item['id']}")) as response:
        page.locator(f'a[href="/posts/{item["id"]}"]').click()
    assert response.value.status == 200
    assert response.value.json() == item
    expect(page.locator("#post-title")).to_have_text(POST["title"])
    expect(page.locator("#post-content")).to_have_text(POST["content"])
    expect(page.locator("#post-date")).to_have_attribute("datetime", item["createdAt"])
    expect(page.locator("#post-date")).not_to_have_text("")
    expect(page.locator("#post-photo .photo-placeholder")).to_have_text("НЕТ ФОТО")
    expect(page.get_by_role("link", name="Назад")).to_be_visible()
    back_to_feed(page, app)


@allure.epic("TopTest")
@allure.feature("Сквозной сценарий")
@allure.title("06. Полный сценарий Mobile: регистрация → вход → пост → лента → просмотр")
def test_06_mobile_journey(page, app):
    page.set_viewport_size({"width": 390, "height": 844})
    user = ready_user(page, app)
    item = create(page, app, {**POST, "title": "Мобильный сценарий"}, photo=True)
    assert item["authorId"] == user["id"]
    back_to_feed(page, app)
    with page.expect_response(api_response(f"/api/posts/{item['id']}")) as response:
        page.locator("#post-grid .post-card").first.click()
    assert response.value.status == 200
    expect(page.locator("#post-title")).to_have_text("Мобильный сценарий")
    check_image(page.locator("#post-photo img"))
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@allure.epic("TopTest")
@allure.feature("Регистрация")
@allure.title("TOP-19 · 07. Обязательные поля и ФЛК без запроса на сервер")
def test_07_registration_validation(page, app):
    page.goto(app.url + "/registration")
    sent = no_api_request(page, "/api/registration")
    page.locator("#register-button").click()
    for field in USER:
        expect(page.locator("#" + field + "-error")).to_have_text(EMPTY)
    cases = []
    for field in ("firstName", "lastName", "username"):
        for bad in ("A" * 2, "A" * 21):
            cases.append((field, bad, LENGTH))
    cases += [("username", "bad_name", LOGIN_CHARS),
              ("username", "Иван123", LOGIN_CHARS),
              ("phone", "70000000091", "Укажите верный номер телефона"),
              ("phone", "+7000000091", "Укажите верный номер телефона"),
              ("phone", "+700000000091", "Укажите верный номер телефона"),
              ("phone", "+7000000009x", "Укажите верный номер телефона"),
              ("birthDay", birthday(17), "Укажите верную дату рождения"),
              ("birthDay", birthday(101), "Укажите верную дату рождения")]
    for field, value, message in cases:
        with allure.step(f"Некорректное поле {field}: {message}"):
            fill_registration(page, {**USER, field: value})
            page.locator("#register-button").click()
            expect(page.locator("#" + field + "-error")).to_have_text(message)
    for password in ("Aa1!aaa", "Abcdefghijk1!", "abcdef1!", "ABCDEF1!", "Abcdefg!", "Abcdefg1", "Abcdef1Я"):
        fill_registration(page, {**USER, "password": password})
        page.locator("#register-button").click()
        expect(page.locator("#password-error")).to_contain_text("Пароль от 8 до 12 символов")
    assert sent == []
    assert sql(app, "SELECT COUNT(*) FROM users") == [(0,)]


@allure.epic("TopTest")
@allure.feature("Регистрация")
@allure.title("TOP-19 · 08. Допустимые границы 3/20, 18/100, 8/12 и аватар")
def test_08_registration_boundaries_avatar(page, app):
    low = {**USER, "firstName": "Abc", "lastName": "Abc",
           "username": "Abc", "birthDay": birthday(18), "password": "Aa1!bbbb"}
    first = register(page, app, low, avatar=True)
    row = sql(app, "SELECT i.cdn_url FROM images AS i JOIN users AS u ON u.avatar_id=i.id WHERE u.id=?", (first["id"],))
    assert len(row) == 1
    response = page.request.get(app.url + row[0][0])
    assert response.status == 200 and response.body() == PNG
    high = {**USER, "firstName": "A" * 20, "lastName": "B" * 20, "username": "C" * 20,
            "phone": "+70000000092", "birthDay": birthday(100), "password": "Abcdefghij1!"}
    register(page, app, high)
    assert sql(app, "SELECT COUNT(*) FROM users") == [(2,)]


@allure.epic("TopTest")
@allure.feature("Регистрация")
@allure.title("TOP-19 · 09. Неуникальные логин и телефон: HTTP 400")
def test_09_registration_duplicates(page, app):
    register(page, app)
    page.goto(app.url + "/registration")
    fill_registration(page)
    with page.expect_response(api_response("/api/registration", "POST")) as result:
        page.locator("#register-button").click()
    assert result.value.status == 400
    issues = result.value.json()["message"]
    assert any(e["path"] == "username" and e["code"] == "2" for e in issues)
    expect(page.locator("#username-error")).to_contain_text("не является уникальным")
    expect(page.locator("#phone-error")).to_contain_text("не является уникальным")
    assert sql(app, "SELECT COUNT(*) FROM users") == [(1,)]


@allure.epic("TopTest")
@allure.feature("Авторизация")
@allure.title("TOP-22 · 10. ФЛК логина, границы 2/3/20/21, HTTP 401")
def test_10_login_validation(page, app):
    register(page, app)
    page.goto(app.url + "/login")
    sent = no_api_request(page, "/api/login")
    page.locator("#login-button").click()
    expect(page.locator("#username-error")).to_have_text("Поле не может быть пустым")
    expect(page.locator("#password-error")).to_have_text("Поле не может быть пустым")
    # До первого нажатия после открытия страницы ошибок нет.
    page.reload()
    page.locator("#username").fill("ab")
    expect(page.locator("#username-error")).to_have_text("")
    assert sent == []
    for bad, message in (("ab", LOGIN_LENGTH), ("A" * 21, LOGIN_LENGTH),
                         ("Иван", LOGIN_CHARS), ("abc_", LOGIN_CHARS)):
        page.locator("#username").fill(bad)
        page.locator("#password").fill(USER["password"])
        page.locator("#login-button").click()
        expect(page.locator("#username-error")).to_have_text(message)
    assert sent == []
    # Длина 3 и 20 допускает отправку, хотя таких учётных записей нет.
    for name in ("Abc", "Z" * 20, USER["username"]):
        page.locator("#username").fill(name)
        page.locator("#password").fill("WrongPass1!")
        with page.expect_response(api_response("/api/login", "POST")) as result:
            page.locator("#login-button").click()
        assert result.value.status == 401
        expect(page.locator("#login-message")).to_have_text("Проверьте логин и пароль")
    assert len(sent) == 3
    assert sql(app, "SELECT COUNT(*) FROM sessions") == [(0,)]


@allure.epic("TopTest")
@allure.feature("Создание поста")
@allure.title("TOP-34 · 11. Пустые поля, пределы 40/100/1000, обрезание вставки")
def test_11_post_limits_paste(page, app):
    ready_user(page, app)
    open_create(page, app)
    sent = no_api_request(page, "/api/createPost")
    for field in POST:
        fill_post(page, {**POST, field: ""})
        page.locator("#save-button").click()
        expect(page.locator("#save-message")).to_have_text("Невозможно создать пустой пост")
    fill_post(page)
    for field, limit in (("title", 40), ("description", 100), ("content", 1000)):
        element = page.locator("#" + field)
        for size in (limit - 1, limit):
            element.fill("А" * size)
            expect(page.locator("#" + field + "-count")).to_have_text(f"{size}/{limit}")
            expect(page.locator("#" + field + "-error")).to_have_text("")
        element.fill("А" * (limit + 1))
        expect(page.locator("#" + field + "-error")).to_have_text(f"{limit} символов максимум")
        page.locator("#save-button").click()
        element.evaluate("""(el, text) => {
          el.select();
          const dt = new DataTransfer();
          dt.setData("text/plain", text);
          el.dispatchEvent(new ClipboardEvent("paste", {
            clipboardData: dt, bubbles: true, cancelable: true
          }));
        }""", "Б" * (limit + 10))
        expect(element).to_have_value("Б" * limit)
        expect(page.locator("#" + field + "-count")).to_have_text(f"{limit}/{limit}")
        expect(page.locator("#" + field + "-error")).to_have_text("")
    assert sent == []
    assert sql(app, "SELECT COUNT(*) FROM posts") == [(0,)]
    item = save_post(page, app)
    assert (len(item["title"]), len(item["description"]), len(item["content"])) == (40, 100, 1000)
    assert item["mainImage"] is None


@allure.epic("TopTest")
@allure.feature("Создание поста")
@allure.title("TOP-34 · 12. Формат и размер фото, загрузка drag&drop")
def test_12_image_validation_drag_drop(page, app):
    ready_user(page, app)
    open_create(page, app)
    fill_post(page)
    sent = no_api_request(page, "/api/createPost")
    for filename, data, mime, message in (
        ("wrong.txt", b"test", "text/plain", "Только jpg, jpeg, png"),
        ("large.png", b"\x00" * (2 * 1024 * 1024 + 1), "image/png", "Максимальный размер 2Mb"),
        ("fake.png", b"not png", "image/png", "Только jpg, jpeg, png"),
    ):
        page.locator("#image").set_input_files({"name": filename, "mimeType": mime, "buffer": data})
        expect(page.locator("#image-error")).to_have_text(message)
        page.locator("#save-button").click()
        page.locator("#remove-image").click()
    assert sent == []
    page.locator("#drop-zone").evaluate("""(el, binary) => {
      const dt = new DataTransfer();
      const bytes = Uint8Array.from(atob(binary), x => x.charCodeAt(0));
      dt.items.add(new File([bytes], "drag.png", {type:"image/png"}));
      el.dispatchEvent(new DragEvent("drop", {dataTransfer:dt, bubbles:true, cancelable:true}));
    }""", base64.b64encode(PNG).decode("ascii"))
    check_image(page.locator("#image-preview"))
    item = save_post(page, app)
    assert item["mainImage"] is not None
    check_image(page.locator("#post-photo img"))


@allure.epic("TopTest")
@allure.feature("Лента и просмотр")
@allure.title("TOP-37/TOP-43 · 13. Пустая лента, 404, 403 и перенаправление")
def test_13_http_errors_and_auth(page, app):
    ready_user(page, app)
    expect(page.locator("#feed-status")).to_have_text("Пока нет публикаций")
    with page.expect_response(api_response("/api/posts/999999")) as result:
        page.goto(app.url + "/posts/999999")
    assert result.value.status == 404
    expect(page.locator("#post-status")).to_have_text("Такого поста не существует")
    page.evaluate("sessionStorage.setItem('toptest.token', 'invalid-test-token')")
    with page.expect_response(api_response("/api/posts/1")) as result:
        page.goto(app.url + "/posts/1", wait_until="commit")
    assert result.value.status == 403
    expect(page).to_have_url(app.url + "/login")
    assert page.evaluate("sessionStorage.getItem('toptest.token')") is None
    page.goto(app.url + "/blog", wait_until="commit")
    expect(page).to_have_url(app.url + "/login")
    page.goto(app.url + "/createPost", wait_until="commit")
    expect(page).to_have_url(app.url + "/login")


@allure.epic("TopTest")
@allure.feature("Лента и просмотр")
@allure.title("TOP-37/TOP-43 · 14. Заглушка при недоступном файле фото")
def test_14_missing_image_fallback(page, app):
    # Маршрутизация выключает HTTP-кэш, запросы продолжают идти на реальный сервер.
    page.route("**/uploads/**", lambda route: route.continue_())
    ready_user(page, app)
    item = create(page, app, photo=True)
    check_image(page.locator("#post-photo img"))
    filename = item["mainImage"]["cdnUrl"].rsplit("/", 1)[-1]
    (app.uploads / filename).unlink()
    with page.expect_response(api_response(f"/api/posts/{item['id']}")) as result:
        page.reload()
    assert result.value.status == 200
    expect(page.locator("#post-photo .photo-placeholder")).to_be_visible()
    expect(page.locator("#post-photo img")).to_have_count(0)
    back_to_feed(page, app)
    expect(page.locator("#post-grid .photo-placeholder")).to_be_visible()
    expect(page.locator("#post-grid img")).to_have_count(0)


@allure.epic("TopTest")
@allure.feature("Ошибки API")
@allure.title("TOP-19/22/34/37/43 · 15. Серверные ошибки через реальный HTTP")
def test_15_api_contract_errors(page, app):
    request = page.request
    for data, key in (({"username": USER["username"]}, "password"), ({"password": USER["password"]}, "username")):
        response = request.post(app.url + "/api/login", data=data)
        assert response.status == 400
        assert key in response.json()["message"]
    response = request.post(app.url + "/api/registration", multipart={"username": ""})
    assert response.status == 400
    assert response.json()["message"][0]["code"] == "3"
    user = register(page, app)
    login(page, app)
    token = page.evaluate("sessionStorage.getItem('toptest.token')")
    for field in POST:
        response = request.post(app.url + "/api/createPost", headers={"X-Auth-Token": token},
                                multipart={k:v for k,v in POST.items() if k != field})
        assert response.status == 400
        assert response.json()["message"] == "Невозможно создать пост, заполните поля"
    for headers in ({}, {"X-Auth-Token": "invalid-test-token"}):
        for path in ("/api/posts", "/api/posts/1"):
            assert request.get(app.url + path, headers=headers).status == 403
        assert request.post(app.url + "/api/createPost", headers=headers, multipart=POST).status == 403
    assert sql(app, "SELECT COUNT(*) FROM posts") == [(0,)]
    assert user["status"] == "active"

@allure.epic("TopTest")
@allure.feature("Создание поста")
@allure.title("TOP-34 · 16. Допустимые JPG/JPEG и PNG ровно 2 МБ")
def test_16_valid_photo_formats_and_size(page, app):
    ready_user(page, app)
    files = (("image.jpg", JPEG, "image/jpeg"),
             ("image.jpeg", JPEG, "image/jpeg"),
             ("limit.png", png_fixture(2 * 1024 * 1024), "image/png"))
    for filename, data, mime in files:
        with allure.step("Допустимый файл: " + filename):
            open_create(page, app)
            fill_post(page)
            page.locator("#image").set_input_files({
                "name": filename, "mimeType": mime, "buffer": data
            })
            check_image(page.locator("#image-preview"))
            item = save_post(page, app)
            image = page.request.get(app.url + item["mainImage"]["cdnUrl"])
            assert image.status == 200 and image.body() == data
            check_image(page.locator("#post-photo img"))
            back_to_feed(page, app)
