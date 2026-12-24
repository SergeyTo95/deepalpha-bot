export const EXTERNAL_MODEL = "velia-external";

export function externalModelMessages(messages) {
  const visible = messages.filter(message =>
    !message.failed && !message.pending && typeof message.content === "string" && message.content.trim());
  const newest = visible.at(-1);
  if (newest?.role !== "user" || newest.content.length > 32000)
    throw new Error("Сообщение для своей модели должно содержать до 32 000 символов.");

  const trimmed = [];
  let length = 0;
  for (const message of visible.slice(-32).reverse()) {
    length += message.content.length;
    if (length > 32000) break;
    trimmed.unshift({role: message.role, content: message.content});
  }
  return trimmed;
}

export async function mountExternalModelSettings(parent, {request, update, signal, toast}) {
  const field = (tag, text, className) => {
    const element = document.createElement(tag);
    if (text) element.textContent = text;
    if (className) element.className = className;
    return element;
  };

  const form = field("form", null, "feature-form");
  const status = field("p", "Проверяю подключение…", "feature-notice");
  status.setAttribute("role", "status");
  form.append(field("h3", "Свои модели"), status);

  const keyLabel = field("label", "API-ключ OpenRouter");
  const key = field("input");
  key.type = "password";
  key.autocomplete = "off";
  key.spellcheck = false;
  key.maxLength = 190;
  keyLabel.append(key);

  const modelLabel = field("label", "Модель");
  const model = field("select");
  model.required = true;
  const empty = field("option", "Выбери модель");
  empty.value = "";
  empty.disabled = true;
  model.append(empty);
  modelLabel.append(model);

  const actions = field("div", null, "feature-actions");
  const save = field("button", "Проверить и сохранить", "feature-primary");
  save.type = "submit";
  const remove = field("button", "Отключить");
  remove.type = "button";
  remove.hidden = true;
  const catalogLink = field("a", "Создать ключ в OpenRouter");
  catalogLink.href = "https://openrouter.ai/settings/keys";
  catalogLink.target = "_blank";
  catalogLink.rel = "noopener noreferrer";
  actions.append(save, remove);
  form.append(keyLabel, modelLabel, actions, catalogLink,
    field("p", "Переписка в чате со своей моделью передаётся OpenRouter и поставщику модели. Они списывают расходы на генерацию с твоего API-аккаунта. Тариф и скидки за сервис Велии смотри в «Баланс и использование» → «Свои модели».", "feature-notice"));
  parent.append(form);

  let saved = null, catalogReady = false;
  function show(value) {
    saved = value;
    model.value = value || "";
    key.required = !value;
    key.placeholder = value ? "Новый ключ, если хочешь заменить текущий" : "sk-or-v1-…";
    remove.hidden = !value;
    status.textContent = value ? "Подключено · " + value : "OpenRouter не подключён";
    update(value);
  }

  async function run(action) {
    save.disabled = remove.disabled = true;
    try {
      await action();
    } catch (error) {
      if (!signal.aborted) toast(error.message);
    } finally {
      if (!signal.aborted) {
        save.disabled = !catalogReady;
        remove.disabled = false;
      }
    }
  }

  save.disabled = true;
  const [connection, catalog] = await Promise.allSettled([request("status"), request("catalog")]);
  if (signal.aborted) return;
  if (connection.status === "rejected") {
    status.textContent = connection.reason.message;
    return;
  }
  const current = connection.value.model;
  const records = catalog.status === "fulfilled" ? catalog.value.models : [];
  catalogReady = records.length > 0;
  for (const record of records) {
    const option = field("option", record.name + " · " + record.id);
    option.value = record.id;
    model.append(option);
  }
  if (current && !records.some(record => record.id === current)) {
    const option = field("option", current);
    option.value = current;
    model.append(option);
  }
  show(current);
  save.disabled = !catalogReady;
  if (!catalogReady) form.append(field("p", "Каталог моделей сейчас недоступен.", "feature-notice"));

  form.onsubmit = event => {
    event.preventDefault();
    void run(async () => {
      const result = await request("connect", {key: key.value.trim(), model: model.value});
      key.value = "";
      if (!signal.aborted) {
        show(result.model);
        toast("Своя модель доступна в меню выбора модели.");
      }
    });
  };
  remove.onclick = () => {
    if (!saved) return;
    void run(async () => {
      await request("disconnect", {});
      key.value = "";
      if (!signal.aborted) show(null);
    });
  };
}
