"use strict";

const form = document.getElementById("registration-form");
const registerButton = document.getElementById("register-button");
const avatarInput = document.getElementById("image");
const avatarPreview = document.getElementById("avatar-preview");
const formMessage = document.getElementById("form-message");
const requiredFields = ["firstName", "lastName", "username", "phone", "birthDay", "password"];
const allFields = ["image", ...requiredFields];

const EMPTY = "Это значение не должно быть пустым";
const LENGTH = "Значение не должно быть менее 3 и более 20 символов";
const USERNAME = "Неправильный логин. Может состоять только из латинских букв и цифр, без спецсимволов";
const PHONE = "Укажите верный номер телефона";
const BIRTHDAY = "Укажите верную дату рождения";
const PASSWORD = "Пароль от 8 до 12 символов, обязательно буква латиницы, цифра, спецсимвол, буквы в разном регистре";
const DEFAULT_ERROR = "Ошибка. Попробуйте еще раз позже";

// Те же ограничения, что в Backend и OpenAPI.
const loginPattern = /^[A-Za-z0-9]{3,20}$/;
const phonePattern = /^\+[0-9]{11}$/;
const passwordPattern = /^(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])(?=.*[\x21-\x2F\x3A-\x40\x5B-\x60\x7B-\x7E]).{8,12}$/u;

function input(name) {
  return form.elements.namedItem(name);
}

function showError(name, message) {
  const target = document.getElementById(name + "-error");
  const field = input(name);
  if (!target || !field) return;
  target.textContent = message;
  if (message) {
    field.setAttribute("aria-invalid", "true");
  } else {
    field.removeAttribute("aria-invalid");
  }
}

function showMessage(message, success = false) {
  formMessage.textContent = message;
  formMessage.classList.toggle("success", success);
  formMessage.hidden = !message;
}

function clearErrors() {
  for (const name of allFields) showError(name, "");
  showMessage("");
}

function validBirthday(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split("-").map(Number);
  const born = new Date(year, month - 1, day);
  if (born.getFullYear() !== year || born.getMonth() !== month - 1 || born.getDate() !== day) {
    return false;
  }
  const now = new Date();
  let age = now.getFullYear() - year;
  if (now.getMonth() + 1 < month || (now.getMonth() + 1 === month && now.getDate() < day)) age -= 1;
  return age >= 18 && age <= 100;
}

function validationMessage(name, value) {
  if (!value.trim()) return EMPTY;
  if (["firstName", "lastName", "username"].includes(name)) {
    const length = Array.from(value).length;
    if (length < 3 || length > 20) return LENGTH;
    if (name === "username" && !loginPattern.test(value)) return USERNAME;
  }
  if (name === "phone" && !phonePattern.test(value)) return PHONE;
  if (name === "birthDay" && !validBirthday(value)) return BIRTHDAY;
  if (name === "password" && !passwordPattern.test(value)) return PASSWORD;
  return "";
}

let avatarUrl = null;
avatarInput.addEventListener("change", () => {
  if (avatarUrl) URL.revokeObjectURL(avatarUrl);
  avatarUrl = null;
  avatarPreview.hidden = true;
  avatarPreview.removeAttribute("src");
  showError("image", "");
  const file = avatarInput.files[0];
  if (!file) return;
  if (!file.type.startsWith("image/")) {
    showError("image", "Выберите файл изображения");
    avatarInput.value = "";
    return;
  }
  avatarUrl = URL.createObjectURL(file);
  avatarPreview.src = avatarUrl;
  avatarPreview.hidden = false;
});

for (const name of requiredFields) {
  input(name).addEventListener("input", () => {
    showError(name, "");
    showMessage("");
  });
}

function validateForm() {
  let valid = true;
  let firstInvalid = null;
  for (const name of requiredFields) {
    let message = validationMessage(name, input(name).value);
    if (name === "birthDay" && input(name).validity.badInput) message = BIRTHDAY;
    if (message) {
      valid = false;
      showError(name, message);
      if (!firstInvalid) firstInvalid = input(name);
    }
  }
  if (firstInvalid) firstInvalid.focus();
  return valid;
}

function showApiErrors(payload) {
  const issues = payload && Array.isArray(payload.message) ? payload.message : [];
  if (!issues.length) {
    showMessage(DEFAULT_ERROR);
    return;
  }
  let firstInvalid = null;
  const other = [];
  for (const issue of issues) {
    if (!issue || typeof issue.message !== "string") continue;
    if (allFields.includes(issue.path)) {
      showError(issue.path, issue.message);
      if (!firstInvalid) firstInvalid = input(issue.path);
    } else {
      other.push(issue.message);
    }
  }
  if (other.length) showMessage(other.join(" "));
  if (firstInvalid) firstInvalid.focus();
  if (!firstInvalid && !other.length) showMessage(DEFAULT_ERROR);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (registerButton.disabled) return;
  clearErrors();
  if (!validateForm()) return;

  // POST /api/registration ожидает multipart/form-data.
  const data = new FormData(form);
  if (!avatarInput.files.length) data.delete("image");
  registerButton.disabled = true;

  try {
    const response = await fetch("/api/registration", {
      method: "POST",
      body: data,
      headers: { Accept: "application/json" }
    });
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      // Не-JSON серверная ошибка обрабатывается общим сообщением.
    }

    if (response.status === 200 && payload && payload.item && payload.item.id != null) {
      showMessage("Аккаунт успешно создан. ID: " + payload.item.id, true);
      input("password").value = "";
      if (avatarUrl) URL.revokeObjectURL(avatarUrl);
      avatarUrl = null;
      avatarInput.value = "";
      avatarPreview.removeAttribute("src");
      avatarPreview.hidden = true;
    } else if (response.status === 400) {
      showApiErrors(payload);
    } else {
      showMessage(DEFAULT_ERROR);
    }
  } catch {
    showMessage(DEFAULT_ERROR);
  } finally {
    registerButton.disabled = false;
  }
});
