const root = document.createElement("div");
root.innerHTML = `
  <button class="floating-chat-toggle" id="floating-chat-toggle" type="button"
    aria-label="打开阅读助手" aria-expanded="false" title="问问我的图书馆">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/></svg>
  </button>
  <section class="floating-chat-panel" id="floating-chat-panel" role="dialog"
    aria-modal="false" aria-labelledby="floating-chat-title" hidden>
    <header class="floating-chat-head">
      <div><strong id="floating-chat-title">问问我的图书馆</strong><small>书库检索 · 爱好选书 · 阅读对话</small></div>
      <div class="floating-chat-head-actions">
        <button class="floating-chat-new" id="floating-chat-new" type="button">新对话</button>
        <button class="floating-chat-icon" id="floating-chat-close" type="button" aria-label="关闭阅读助手">×</button>
      </div>
    </header>
    <div class="floating-chat-modelbar">
      <label for="floating-chat-model">模型</label>
      <select id="floating-chat-model" aria-label="选择回答模型">
        <option value="">默认模型</option>
      </select>
    </div>
    <div class="floating-chat-status" id="floating-chat-status" role="status" aria-live="polite"></div>
    <div class="floating-chat-thread" id="floating-chat-thread" aria-live="polite"></div>
    <form class="floating-chat-form" id="floating-chat-form">
      <textarea id="floating-chat-input" rows="2" maxlength="2000" required
        aria-label="输入问题" placeholder="问书库，或说说你的爱好…"></textarea>
      <button class="floating-chat-send" id="floating-chat-send" type="submit" aria-label="发送问题">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 7-7 7 7M12 19V5"/></svg>
      </button>
    </form>
  </section>`;
document.body.append(root);

const toggle = document.getElementById("floating-chat-toggle");
const panel = document.getElementById("floating-chat-panel");
const thread = document.getElementById("floating-chat-thread");
const form = document.getElementById("floating-chat-form");
const input = document.getElementById("floating-chat-input");
const send = document.getElementById("floating-chat-send");
const status = document.getElementById("floating-chat-status");
const modelSelector = document.getElementById("floating-chat-model");

let conversationId = null;
let storageKey = "floating-chat:guest";
const MODEL_STORAGE_KEY = "life-library:selected-model";
let models = [];
let turns = [];
let busy = false;

const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

function modelDisplayLabel(model) {
  if (!model || model.kind !== "model") return model?.label || "自动选择";
  if (!model.model) return model.label;
  return model.label.toLowerCase() === model.model.toLowerCase()
    ? model.model
    : `${model.label} · ${model.model}`;
}

function providerLabel(provider) {
  if (provider === "local" || provider === "off") return "本地检索";
  if (provider === "auto") return "自动选择";
  const configured = models.find(
    (model) => model.kind === "model" && provider?.startsWith(`${model.id}:`),
  );
  if (configured) return modelDisplayLabel(configured);
  if (provider?.includes(":")) {
    const separator = provider.indexOf(":");
    return `${provider.slice(0, separator)} · ${provider.slice(separator + 1)}`;
  }
  return "阅读助手";
}

function readSavedModel() {
  try {
    return localStorage.getItem(MODEL_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

function saveModelChoice(modelId) {
  try {
    localStorage.setItem(MODEL_STORAGE_KEY, modelId);
  } catch {
    // The selector still works when browser storage is unavailable.
  }
}

function populateModels(catalog) {
  models = Array.isArray(catalog?.models) ? catalog.models : [];
  const available = models.filter((model) => model.available !== false);
  const saved = readSavedModel();
  const selected = available.find((model) => model.id === saved)
    || available.find((model) => model.id === catalog?.default_model)
    || available[0];
  modelSelector.replaceChildren(...models.map((model) => {
    const option = new Option(
      `${modelDisplayLabel(model)}${model.available === false ? "（不可用）" : ""}`,
      model.id,
    );
    option.disabled = model.available === false;
    return option;
  }));
  if (selected) modelSelector.value = selected.id;
}

function setStatus(message, error = false) {
  status.textContent = message || "";
  status.classList.toggle("error", error);
}

function citationText(text) {
  return escapeHtml(text)
    .replace(/\[(卡片|章节|书目):[a-z0-9-]+(?::\d+)?\]/g, (citation) =>
      `<button type="button" class="citation-link" data-floating-citation="${citation}">${citation}</button>`)
    .replace(/\n/g, "<br>");
}

function emptyMarkup() {
  return `<div class="floating-chat-empty">
    <strong>随时问，接着读。</strong>
    <p>可以检索自己的卡片和书籍，也可以直接说一个爱好。</p>
    <div class="floating-chat-prompts">
      <button type="button" data-floating-question="我的爱好是摄影，推荐几本入门书。">按爱好选书</button>
      <button type="button" data-floating-question="我关于稳定和冒险的笔记有哪些冲突？">查书库冲突</button>
      <button type="button" data-floating-question="给我一个本周阅读建议。">本周读什么</button>
    </div>
  </div>`;
}

function turnMarkup(turn) {
  const evidence = turn.evidence?.length ? `<details>
    <summary>查看 ${turn.evidence.length} 条引用依据</summary>
    ${turn.evidence.map((item) => `<div class="floating-chat-evidence" data-citation="${escapeHtml(item.citation)}">
      <strong>${escapeHtml(item.citation)} · 《${escapeHtml(item.source_title)}》</strong>
      <span>${escapeHtml(item.location)}</span>
      <p>${escapeHtml(item.content).replace(/\n/g, "<br>")}</p>
    </div>`).join("")}
  </details>` : "";
  return `<article class="floating-chat-turn">
    <div class="floating-chat-user">${escapeHtml(turn.question).replace(/\n/g, "<br>")}</div>
    <div class="floating-chat-answer">
      <div class="floating-chat-answer-head"><span>阅读助手</span><span>${escapeHtml(providerLabel(turn.provider))}</span></div>
      <p>${citationText(turn.answer)}</p>
      ${evidence}
    </div>
  </article>`;
}

function render() {
  thread.innerHTML = turns.length ? turns.map(turnMarkup).join("") : emptyMarkup();
  thread.scrollTop = thread.scrollHeight;
}

function persist() {
  try {
    sessionStorage.setItem(storageKey, JSON.stringify({
      conversationId,
      turns: turns.slice(-8),
    }));
  } catch {
    // Chat remains usable when storage is unavailable or full.
  }
}

function restore() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey));
    conversationId = saved?.conversationId || null;
    turns = Array.isArray(saved?.turns) ? saved.turns.slice(-8) : [];
  } catch {
    conversationId = null;
    turns = [];
  }
  render();
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    signal: AbortSignal.timeout?.(120000),
    ...options,
  });
  const body = await response.json();
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "请求失败，请稍后重试。");
  }
  return body;
}

function openPanel() {
  panel.hidden = false;
  toggle.setAttribute("aria-expanded", "true");
  toggle.classList.remove("has-message");
  setStatus("");
  input.focus();
}

function closePanel() {
  panel.hidden = true;
  toggle.setAttribute("aria-expanded", "false");
  toggle.focus();
}

toggle.addEventListener("click", () => {
  if (panel.hidden) openPanel();
  else closePanel();
});
document.getElementById("floating-chat-close").addEventListener("click", closePanel);
document.getElementById("floating-chat-new").addEventListener("click", () => {
  if (busy) return;
  conversationId = null;
  turns = [];
  persist();
  render();
  setStatus("已开始新对话。");
  input.focus();
});
modelSelector.addEventListener("change", () => saveModelChoice(modelSelector.value));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !panel.hidden) closePanel();
});

thread.addEventListener("click", (event) => {
  const prompt = event.target.closest("[data-floating-question]");
  if (prompt) {
    input.value = prompt.dataset.floatingQuestion;
    input.focus();
    return;
  }
  const citation = event.target.closest("[data-floating-citation]");
  if (!citation) return;
  const turn = citation.closest(".floating-chat-turn");
  const details = turn?.querySelector("details");
  const evidence = [...(turn?.querySelectorAll(".floating-chat-evidence") || [])]
    .find((item) => item.dataset.citation === citation.dataset.floatingCitation);
  if (!details || !evidence) return;
  details.open = true;
  evidence.scrollIntoView({behavior: "smooth", block: "center"});
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || busy) return;
  busy = true;
  send.disabled = true;
  input.disabled = true;
  modelSelector.disabled = true;
  setStatus("正在检索书库并组织回答…");
  const modelId = modelSelector.value;
  try {
    const result = await request("/api/agent/ask", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        question,
        ...(modelId ? {model_id: modelId} : {}),
        ...(conversationId ? {conversation_id: conversationId} : {}),
      }),
    });
    conversationId = result.conversation_id;
    turns.push(result);
    turns = turns.slice(-8);
    persist();
    render();
    input.value = "";
    setStatus(result.intent === "recommendation" ? "已根据兴趣整理书目建议。" : "回答已生成。");
  } catch (error) {
    if (panel.hidden) openPanel();
    setStatus(error.message, true);
    toggle.classList.add("has-message");
  } finally {
    busy = false;
    send.disabled = false;
    input.disabled = false;
    modelSelector.disabled = false;
    input.focus();
  }
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

async function initialize() {
  const [sessionResult, modelsResult] = await Promise.allSettled([
    request("/api/auth/session"),
    request("/api/ai/models"),
  ]);
  if (sessionResult.status === "fulfilled") {
    storageKey = `floating-chat:${sessionResult.value.username || "guest"}`;
  } else {
    storageKey = "floating-chat:guest";
  }
  if (modelsResult.status === "fulfilled") {
    populateModels(modelsResult.value);
  }
  restore();
}

window.addEventListener("life-library:models-changed", async () => {
  try {
    populateModels(await request("/api/ai/models"));
  } catch {
    // Keep the previous model list if refreshing fails.
  }
});

initialize();
