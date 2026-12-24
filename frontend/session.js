"use strict";

// Токен хранится только в пределах вкладки и не выводится в интерфейс.
window.TopTest = (() => {
  const key = "toptest.token";
  const defaultError = "Ошибка. Попробуйте еще раз позже";
  function token() {
    try { return sessionStorage.getItem(key); } catch { return null; }
  }
  function saveToken(value) {
    if (typeof value !== "string" || !value) throw new Error(defaultError);
    sessionStorage.setItem(key, value);
  }
  function goLogin() {
    try { sessionStorage.removeItem(key); } catch { /* Хранилище недоступно. */ }
    window.location.replace("/login");
  }
  function requireToken() {
    if (token()) return true;
    goLogin();
    return false;
  }
  async function request(path, options = {}) {
    const currentToken = token();
    if (!currentToken) { goLogin(); return null; }
    const response = await fetch(path, {
      ...options,
      headers: { Accept: "application/json", ...options.headers, "X-Auth-Token": currentToken }
    });
    if (response.status === 403) { goLogin(); return null; }
    return response;
  }
  function formatDate(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "" : date.toLocaleString("ru-RU", {
      year:"numeric", month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit"
    });
  }
  function fillPhoto(container, mainImage) {
    const filename = mainImage && mainImage.cdnUrl;
    // Сервер возвращает локальный путь. Не загружаем произвольные внешние URL.
    if (typeof filename !== "string" || !/^\/uploads\/[0-9a-f]{32}\.(?:png|jpe?g)$/.test(filename)) return;
    const image = document.createElement("img");
    image.alt = "Фото поста";
    const placeholder = container.querySelector(".photo-placeholder");
    image.addEventListener("load", () => { if (placeholder) placeholder.hidden = true; }, {once:true});
    image.addEventListener("error", () => {
      if (placeholder) placeholder.hidden = false;
      image.remove();
    }, {once:true});
    image.src = filename;
    container.append(image);
  }
  return {saveToken, requireToken, request, formatDate, fillPhoto, defaultError};
})();
