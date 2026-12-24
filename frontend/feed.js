"use strict";
const grid = document.getElementById("post-grid");
const statusLine = document.getElementById("feed-status");
function makeCard(post) {
  const card = document.createElement("a");
  card.className = "post-card panel";
  card.href = "/posts/" + encodeURIComponent(post.id);
  const title = document.createElement("h2");
  title.className = "post-title";
  title.textContent = post.title;
  const photo = document.createElement("div");
  photo.className = "photo";
  const placeholder = document.createElement("span");
  placeholder.className = "photo-placeholder";
  placeholder.textContent = "НЕТ ФОТО";
  photo.append(placeholder);
  TopTest.fillPhoto(photo, post.mainImage);
  const date = document.createElement("time");
  date.className = "post-date";
  date.dateTime = post.createdAt;
  date.textContent = TopTest.formatDate(post.createdAt);
  card.append(title, photo, date);
  return card;
}
async function loadFeed() {
  if (!TopTest.requireToken()) return;
  try {
    const response = await TopTest.request("/api/posts");
    if (!response) return;
    if (response.status !== 200) throw new Error();
    const data = await response.json();
    if (!Array.isArray(data)) throw new Error();
    // Последние записи первыми; id уточняет порядок при одинаковой дате.
    data.sort((a,b) => new Date(b.createdAt) - new Date(a.createdAt) || b.id - a.id);
    grid.replaceChildren();
    for (const post of data) {
      if (Number.isSafeInteger(post.id) && post.id > 0) grid.append(makeCard(post));
    }
    statusLine.hidden = grid.children.length > 0;
    statusLine.textContent = statusLine.hidden ? "" : "Пока нет публикаций";
  } catch {
    statusLine.hidden = false;
    statusLine.textContent = TopTest.defaultError;
  }
}
loadFeed();
// После возвращения через кнопку браузера обновляем ленту из БД.
window.addEventListener("pageshow", event => { if (event.persisted) loadFeed(); });
