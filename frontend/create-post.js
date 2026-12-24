"use strict";
const form = document.getElementById("create-form");
const imageInput = document.getElementById("image");
const dropZone = document.getElementById("drop-zone");
const imagePreview = document.getElementById("image-preview");
const placeholder = document.getElementById("upload-placeholder");
const removeImage = document.getElementById("remove-image");
const imageError = document.getElementById("image-error");
const saveButton = document.getElementById("save-button");
const saveMessage = document.getElementById("save-message");
const limits = {title:40, description:100, content:1000};
const fields = Object.keys(limits).map(name => document.getElementById(name));
const count = value => Array.from(value).length;
const trimTo = (value, limit) => Array.from(value).slice(0,limit).join("");
let selectedImage = null;
let imageUrl = null;
let imageInvalid = false;
let imageChecking = false;
let selectionId = 0;

function showImageError(text) {
  imageError.textContent = text;
  imageError.hidden = !text;
  imageInvalid = Boolean(text);
  if (text) imageInput.setAttribute("aria-invalid","true");
  else imageInput.removeAttribute("aria-invalid");
}
function clearPreview() {
  if (imageUrl) URL.revokeObjectURL(imageUrl);
  imageUrl = null;
  imagePreview.hidden = true;
  imagePreview.removeAttribute("src");
  placeholder.hidden = false;
}
async function selectImage(file) {
  const id = ++selectionId;
  imageChecking = false;
  selectedImage = null;
  clearPreview();
  showImageError("");
  removeImage.hidden = !file;
  saveMessage.textContent = "";
  if (!file) return;
  const extension = file.name.split(".").pop().toLowerCase();
  if (!/\.(?:png|jpe?g)$/i.test(file.name)) {
    showImageError("Только jpg, jpeg, png");
    return;
  }
  if (file.size > 2 * 1024 * 1024) {
    showImageError("Максимальный размер 2Mb");
    return;
  }
  imageChecking = true;
  try {
    const bytes = new Uint8Array(await file.slice(0,8).arrayBuffer());
    if (id !== selectionId) return;
    const png = extension === "png" && [137,80,78,71,13,10,26,10].every((value,i) => bytes[i] === value);
    const jpg = (extension === "jpg" || extension === "jpeg") && bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255;
    if (!png && !jpg) { showImageError("Только jpg, jpeg, png"); return; }
    selectedImage = file;
    imageUrl = URL.createObjectURL(file);
    imagePreview.src = imageUrl;
    imagePreview.hidden = false;
    placeholder.hidden = true;
  } catch {
    if (id === selectionId) showImageError("Не удалось прочитать изображение");
  } finally { if (id === selectionId) imageChecking = false; }
}
imageInput.addEventListener("change", () => selectImage(imageInput.files[0]));
imagePreview.addEventListener("error", () => {
  if (!selectedImage) return;
  selectedImage = null;
  clearPreview();
  showImageError("Только jpg, jpeg, png");
});
removeImage.addEventListener("click", () => {
  imageInput.value = "";
  selectImage(null);
});
for (const name of ["dragenter","dragover","dragleave","drop"]) {
  dropZone.addEventListener(name, event => {
    event.preventDefault();
    dropZone.classList.toggle("dragging",name === "dragenter" || name === "dragover");
    if (name === "drop") {
      const file = event.dataTransfer.files[0];
      if (file) { imageInput.value = ""; selectImage(file); }
    }
  });
}
// Не даём браузеру открыть перетаскиваемый файл вместо формы.
window.addEventListener("dragover", event => event.preventDefault());
window.addEventListener("drop", event => event.preventDefault());

function updateField(field) {
  const length = count(field.value);
  const limit = limits[field.id];
  document.getElementById(field.id + "-count").textContent = length + "/" + limit;
  document.getElementById(field.id + "-error").textContent = length > limit ? limit + " символов максимум" : "";
  if (length > limit) field.setAttribute("aria-invalid","true");
  else field.removeAttribute("aria-invalid");
  return length <= limit;
}
for (const field of fields) {
  field.addEventListener("input", () => { updateField(field); saveMessage.textContent = ""; });
  // Ввод можно превысить для показа ФЛК. Вставленный текст ограничивается.
  field.addEventListener("paste", event => {
    const text = event.clipboardData?.getData("text/plain");
    if (text == null) return;
    event.preventDefault();
    const before = field.value.slice(0,field.selectionStart);
    const after = field.value.slice(field.selectionEnd);
    const available = Math.max(0, limits[field.id] - count(before + after));
    const inserted = trimTo(text, available);
    field.value = trimTo(before + inserted + after,limits[field.id]);
    const caret = Math.min(before.length + inserted.length,field.value.length);
    field.setSelectionRange(caret,caret);
    updateField(field);
    saveMessage.textContent = "";
  });
  updateField(field);
}
form.addEventListener("submit", async event => {
  event.preventDefault();
  if (saveButton.disabled || !TopTest.requireToken()) return;
  saveMessage.textContent = "";
  const results = fields.map(updateField);
  if (!fields.every(field => field.value.trim())) {
    saveMessage.textContent = "Невозможно создать пустой пост";
    return;
  }
  if (results.includes(false) || imageInvalid || imageChecking) return;
  const data = new FormData();
  for (const field of fields) data.set(field.id,field.value);
  if (selectedImage) data.set("image",selectedImage);
  saveButton.disabled = true;
  try {
    const response = await TopTest.request("/api/createPost",{method:"POST",body:data});
    if (!response) return;
    if (response.status === 400) {
      const payload = await response.json();
      const text = typeof payload.message === "string" ? payload.message : "";
      if (text === "Только jpg, jpeg, png" || text === "Максимальный размер 2Mb") showImageError(text);
      else saveMessage.textContent = text || TopTest.defaultError;
      return;
    }
    if (response.status !== 200) throw new Error();
    const payload = await response.json();
    if (!Number.isSafeInteger(payload.item?.id) || payload.item.id < 1) throw new Error();
    window.location.assign("/posts/" + payload.item.id);
  } catch {
    saveMessage.textContent = TopTest.defaultError;
  } finally { saveButton.disabled = false; }
});
TopTest.requireToken();
