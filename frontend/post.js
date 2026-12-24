"use strict";
const postStatus = document.getElementById("post-status");
const postCard = document.getElementById("post-card");
async function loadPost() {
  if (!TopTest.requireToken()) return;
  const match = /^\/posts\/([0-9]{1,19})\/?$/.exec(window.location.pathname);
  if (!match) { postStatus.textContent = "Такого поста не существует"; return; }
  try {
    const response = await TopTest.request("/api/posts/" + match[1]);
    if (!response) return;
    if (response.status === 404) {
      postStatus.textContent = "Такого поста не существует";
      return;
    }
    if (response.status !== 200) throw new Error();
    const post = await response.json();
    document.getElementById("post-title").textContent = post.title;
    document.getElementById("post-content").textContent = post.content;
    const date = document.getElementById("post-date");
    date.dateTime = post.createdAt;
    date.textContent = TopTest.formatDate(post.createdAt);
    TopTest.fillPhoto(document.getElementById("post-photo"), post.mainImage);
    postStatus.hidden = true;
    postCard.hidden = false;
  } catch {
    postStatus.textContent = TopTest.defaultError;
  }
}
loadPost();
