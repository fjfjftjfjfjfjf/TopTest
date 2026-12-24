"use strict";
const form = document.getElementById("login-form");
const loginButton = document.getElementById("login-button");
const username = document.getElementById("username");
const password = document.getElementById("password");
const message = document.getElementById("login-message");
function error(field, text) {
  document.getElementById(field.id + "-error").textContent = text;
  if (text) field.setAttribute("aria-invalid", "true");
  else field.removeAttribute("aria-invalid");
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (loginButton.disabled) return;
  error(username, "");
  error(password, "");
  message.textContent = "";
  let loginError = "";
  if (!username.value.trim()) loginError = "Поле не может быть пустым";
  else if (username.value.length < 3 || username.value.length > 20)
    loginError = "Неправильный логин. Может быть не менее 3 и не более 20 символов";
  else if (!/^[A-Za-z0-9]+$/.test(username.value))
    loginError = "Неправильный логин. Может состоять только из латинских букв и цифр, без спецсимволов";
  const passwordError = password.value.trim() ? "" : "Поле не может быть пустым";
  error(username, loginError);
  error(password, passwordError);
  if (loginError || passwordError) {
    (loginError ? username : password).focus();
    return;
  }
  loginButton.disabled = true;
  try {
    const response = await fetch("/api/login", {
      method:"POST", headers:{"Content-Type":"application/json", Accept:"application/json"},
      body:JSON.stringify({username:username.value, password:password.value})
    });
    if (response.status === 401) {
      message.textContent = "Проверьте логин и пароль";
      return;
    }
    if (response.status !== 200) throw new Error(TopTest.defaultError);
    const data = await response.json();
    TopTest.saveToken(data.token);
    password.value = "";
    window.location.assign("/blog");
  } catch {
    message.textContent = TopTest.defaultError;
  } finally {
    loginButton.disabled = false;
  }
});
