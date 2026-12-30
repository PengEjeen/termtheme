"use strict";

const $ = (id) => document.getElementById(id);
let state = { themes: [], kinds: [], selected: null, can_undo: false, effects: [], effect: null, speed: 1 };
let busy = false;

function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "요청에 실패했습니다.");
  return data;
}

function post(path, body) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}

/* One action at a time, with busy and error states; the list is reloaded afterwards. */
async function run(message, action) {
  if (busy) return;
  busy = true;
  document.body.setAttribute("aria-busy", "true");
  $("status").textContent = message;
  $("error").textContent = "";
  let done = "";
  try {
    const result = (await action()) || {};
    done = (result.warnings || []).join(" ");
  } catch (error) {
    $("error").textContent = error.message;
  }
  try {
    await load();
  } catch (error) {
    $("error").textContent = "서버에 연결할 수 없습니다.";
  }
  $("status").textContent = done;
  busy = false;
  document.body.removeAttribute("aria-busy");
}

async function load() {
  state = await api("/api/themes");
  if (state.warning) $("error").textContent = state.warning;
  render();
}

const current = () => state.themes.find((t) => t.id === state.selected);
const version = (theme) =>
  encodeURIComponent(JSON.stringify([theme.pattern, theme.background, theme.scheme.background]));

function card(theme) {
  const s = theme.scheme;
  const line = (colour, text) => {
    const node = el("span", { textContent: text });
    node.style.color = colour;
    return node;
  };
  const block = el("span", { className: "block" });
  block.style.background = theme.pattern.colors[0];
  const shot = el("span", { className: "shot" },
    el("img", { src: `/api/themes/${theme.id}/preview.png?w=320&v=${version(theme)}`, alt: "" }),
    el("span", { className: "sample", ariaHidden: "true" },
      line(s.green, "~/project $ ls"), line(s.foreground, "README.md  src"),
      line(s.blue, "가나다 ABC 123"), block));
  const choose = el("button", { type: "button", className: "card" },
    shot, el("span", { className: "name", textContent: theme.name }));
  choose.dataset.key = theme.id;
  choose.setAttribute("aria-pressed", String(theme.id === state.selected));
  choose.onclick = () => run("적용하는 중", () => post(`/api/themes/${theme.id}/apply`));
  const item = el("li", {}, choose);
  if (!theme.builtin) {
    const remove = el("button", { type: "button", className: "delete", textContent: "×" });
    remove.setAttribute("aria-label", `${theme.name} 지우기`);
    remove.onclick = () => {
      if (confirm(`'${theme.name}' 테마를 지울까요?`)) {
        run("지우는 중", () => api(`/api/themes/${theme.id}`, { method: "DELETE" }));
      }
    };
    item.append(remove);
  }
  return item;
}

function change(body) {
  run("바꾸는 중", () => post(`/api/themes/${state.selected}/options`, body));
}

function effectButton(id, label) {
  const button = el("button", { type: "button", textContent: label });
  button.dataset.key = `effect-${id}`;
  button.setAttribute("aria-pressed", String(state.effect === id));
  button.onclick = () => setEffect(id);
  return button;
}

function setEffect(effect) {
  const speed = Number($("speed").value);
  run("움직이는 배경을 바꾸는 중", () => post("/api/effect", { effect, speed }));
}

const imageOn = (theme) => theme.background === "image" || theme.background === "both";
const patternOn = (theme) => theme.background === "pattern" || theme.background === "both";
const backgroundFor = (image, pattern) =>
  image ? (pattern ? "both" : "image") : (pattern ? "pattern" : "none");

function kindButton(theme, id, label) {
  const none = id === null;
  const button = el("button", { type: "button", className: "kind" });
  if (none) button.append(el("span", { className: "blank" }));
  else button.append(el("img", {
    src: `/api/themes/${theme.id}/preview.png?w=160&kind=${id}&v=${version(theme)}`, alt: "",
  }));
  button.append(el("span", { textContent: label }));
  button.dataset.key = `kind-${id}`;
  button.setAttribute("aria-pressed",
    String(none ? !patternOn(theme) : patternOn(theme) && theme.pattern.kind === id));
  button.onclick = () => change({
    background: backgroundFor(imageOn(theme), !none),
    pattern: none ? {} : { kind: id },
  });
  return button;
}

function render() {
  const focused = document.activeElement && document.activeElement.dataset.key;
  const theme = current();
  const root = document.documentElement.style;
  if (theme) {
    root.setProperty("--bg", theme.scheme.background);
    root.setProperty("--fg", theme.scheme.foreground);
    root.setProperty("--accent", theme.scheme.blue);
  } else {
    ["--bg", "--fg", "--accent"].forEach((name) => root.removeProperty(name));
  }
  $("themes").replaceChildren(...state.themes.map(card));
  $("undo").disabled = !state.can_undo;
  $("motion").hidden = !state.effects.length;
  $("effects").replaceChildren(
    effectButton(null, "끄기"), ...state.effects.map((e) => effectButton(e.id, e.label)));
  $("speed").value = state.speed;
  $("speed").disabled = !state.effect;
  $("options").hidden = !theme;
  if (theme) {
    $("useImage").checked = imageOn(theme);
    $("useImage").disabled = !theme.source_image;
    $("strength").value = theme.pattern.strength;
    $("scale").value = theme.pattern.scale;
    const kinds = state.kinds.filter((k) => theme.source_image || k.id !== "image_tile");
    $("kinds").replaceChildren(
      kindButton(theme, null, "없음"), ...kinds.map((k) => kindButton(theme, k.id, k.label)));
  }
  const again = focused && document.querySelector(`[data-key="${CSS.escape(focused)}"]`);
  if (again) again.focus();
}

async function createAndApply(create) {
  const { theme, ai } = await create();
  const result = await post(`/api/themes/${theme.id}/apply`);
  if (ai === false) result.warnings.unshift("AI를 쓰지 못해 이름과 문양은 자동으로 골랐습니다.");
  return result;
}

function upload(file) {
  if (file.size > 20 * 1024 * 1024) {
    $("error").textContent = "파일이 너무 큽니다 (20MB까지).";
    return;
  }
  run("그림으로 테마를 만드는 중 (최대 1분)", () => createAndApply(
    () => api("/api/themes/image", { method: "POST", body: file })));
}

const imageIn = (files) => Array.from(files || []).find((f) => f.type.startsWith("image/"));

$("prompt").onsubmit = (event) => {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text) return;
  run("테마를 만드는 중 (최대 1분)", async () => {
    const result = await createAndApply(() => post("/api/themes/text", { text }));
    $("text").value = "";
    return result;
  });
};
$("pick").onclick = () => $("file").click();
$("file").onchange = () => {
  if ($("file").files[0]) upload($("file").files[0]);
  $("file").value = "";
};
document.addEventListener("paste", (event) => {
  const file = imageIn(event.clipboardData.files);
  if (file) {
    event.preventDefault();
    upload(file);
  }
});
document.addEventListener("dragover", (event) => event.preventDefault());
document.addEventListener("drop", (event) => {
  event.preventDefault();
  const file = imageIn(event.dataTransfer.files);
  if (file) upload(file);
});
$("undo").onclick = () => run("되돌리는 중", () => post("/api/undo"));
$("reset").onclick = () => run("처음 상태로 돌리는 중", () => post("/api/reset"));
$("speed").onchange = () => setEffect(state.effect);
$("useImage").onchange = () =>
  change({ background: backgroundFor($("useImage").checked, patternOn(current())) });
$("strength").onchange = () => change({ pattern: { strength: Number($("strength").value) } });
$("scale").onchange = () => change({ pattern: { scale: Number($("scale").value) } });

run("불러오는 중", () => {});
