const $ = (selector) => document.querySelector(selector);
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[char]));
const MODEL_STORAGE_KEY = "life-library:selected-model";
let noticeTimer;
let assistantConversation = null;
let assistantModels = [];
let assistantIndexData = {chunks: 0, cards: 0, knowledgeEntries: 0};

function notice(message, error = false) {
  const box = $("#notice");
  box.textContent = message;
  box.classList.toggle("error", error);
  box.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { box.hidden = true; }, 5500);
}

async function api(path, options = {}) {
  const response = await fetch(path, {headers: {"Content-Type": "application/json"}, ...options});
  let body;
  try { body = await response.json(); } catch { body = null; }
  if (!response.ok) {
    const detail = body?.detail;
    throw new Error(typeof detail === "string" ? detail : `请求失败（${response.status}）`);
  }
  return body;
}

async function run(action) {
  try { await action(); } catch (error) { notice(error.message || "操作失败", true); }
}

async function refreshSources() {
  const sources = await api("/api/sources");
  const selector = $("#card-source");
  const selected = selector.value || new URLSearchParams(location.search).get("source_id");
  selector.replaceChildren(new Option("请选择来源", ""));
  sources.forEach((source) => selector.add(new Option(`${source.title} · ${source.creator}`, source.id)));
  if (sources.some((source) => String(source.id) === selected)) selector.value = selected;
}

async function refreshEvidence() {
  const cards = await api("/api/cards");
  const picker = $("#evidence-picker");
  if (!cards.length) {
    picker.innerHTML = '<div class="empty">先创建阅读卡片，再从这里选择证据。</div>';
    return;
  }
  picker.innerHTML = cards.map((card) => `
    <div class="evidence-row">
      <input type="checkbox" value="${card.id}" aria-label="选择卡片 ${card.id}">
      <span>${escapeHtml(card.excerpt)}<small>${escapeHtml(card.source_title)} · ${escapeHtml(card.location)}</small></span>
      <select aria-label="证据方向"><option value="support">支持</option><option value="oppose">反对</option></select>
    </div>`).join("");
}

function renderComparison(data) {
  const container = $("#compare-results");
  if (!data.card_count) {
    container.innerHTML = '<div class="empty">尚无相关卡片。试试其他词，或先记录一条阅读卡片。</div>';
    return;
  }
  container.innerHTML = data.sources.map((group) => `
    <article class="source-group"><h3>${escapeHtml(group.source_title)}</h3>
      ${group.cards.map((card) => `
        <div class="card-quote"><p>“${escapeHtml(card.excerpt)}”</p>
          <small>出处：${escapeHtml(card.location)} · 卡片 #${card.id}</small>
          <div class="reflection">我的回应：${escapeHtml(card.reflection)}</div>
        </div>`).join("")}
    </article>`).join("");
}

function modelDisplayLabel(model) {
  if (!model || model.kind !== "model") return model?.label || "自动选择";
  if (!model.model) return model.label;
  return model.label.toLowerCase() === model.model.toLowerCase()
    ? model.model
    : `${model.label} · ${model.model}`;
}

function providerLabel(provider) {
  if (provider === "local" || provider === "off") return "本地检索模式";
  if (provider === "auto") return "自动检测模型，离线时回退本地检索";
  const configured = assistantModels.find(
    (model) => model.kind === "model" && provider?.startsWith(`${model.id}:`),
  );
  if (configured) return modelDisplayLabel(configured);
  if (provider?.includes(":")) {
    const separator = provider.indexOf(":");
    return `${provider.slice(0, separator)} · ${provider.slice(separator + 1)}`;
  }
  return provider;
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

function populateAssistantModels(models, defaultModel) {
  assistantModels = Array.isArray(models) ? models : [];
  const selector = $("#assistant-model");
  const available = assistantModels.filter((model) => model.available !== false);
  const saved = readSavedModel();
  const selected = available.find((model) => model.id === saved)
    || available.find((model) => model.id === defaultModel)
    || available[0];
  selector.replaceChildren(...assistantModels.map((model) => {
    const option = new Option(
      `${modelDisplayLabel(model)}${model.available === false ? "（不可用）" : ""}`,
      model.id,
    );
    option.disabled = model.available === false;
    return option;
  }));
  if (selected) selector.value = selected.id;
}

function updateAssistantIndexText() {
  const selector = $("#assistant-model");
  const selectedLabel = selector.selectedOptions[0]?.textContent || providerLabel("local");
  $("#assistant-index").textContent =
    `${selectedLabel} · ${assistantIndexData.knowledgeEntries} 个知识库条目 · ` +
    `${assistantIndexData.chunks} 个个人索引片段 · ${assistantIndexData.cards} 张卡片`;
}

function setAssistantStatus(text, error = false, loading = false) {
  const field = $("#assistant-status");
  field.textContent = text;
  field.classList.toggle("error", error);
  field.classList.toggle("is-loading", loading);
}

async function loadAssistantStatus() {
  try {
    const data = await api("/api/ai/status");
    assistantIndexData = {
      chunks: data.chunks,
      cards: data.cards,
      knowledgeEntries: data.knowledge_entries || 0,
    };
    populateAssistantModels(data.models, data.default_model);
    updateAssistantIndexText();
  } catch (error) {
    $("#assistant-index").textContent = "索引状态暂不可用";
    setAssistantStatus(error.message, true);
  }
}

function citationText(text) {
  return escapeHtml(text)
    .replace(/\[(卡片|章节|书目):[a-z0-9-]+(?::\d+)?\]/g, (citation) =>
      `<button type="button" class="citation-link" data-citation="${citation}">${citation}</button>`)
    .replace(/\n/g, "<br>");
}

function emptyAssistantMarkup() {
  return `<div class="assistant-empty">
    <strong>从证据开始，不从结论开始。</strong>
    <p>先写几张阅读卡片或导入书籍，再在这里提问。回答中的每个引用都能回到书架里的原文。</p>
  </div>`;
}

function renderAssistantRun(run) {
  const thread = $("#assistant-thread");
  if (thread.querySelector(".assistant-empty")) thread.replaceChildren();
  const exchange = document.createElement("article");
  exchange.className = "assistant-exchange";
  const evidence = run.evidence.length ? run.evidence.map((item, index) => {
    const sectionLink = item.kind === "section"
      ? `<a class="text-link" href="/reader/${item.object_id}?section=${item.section_position}">打开原章节</a>`
      : item.kind === "book_idea" && item.url
        ? '<a class="text-link" href="/recommendations">查看书籍推荐</a>'
        : item.kind === "catalog" && item.url
          ? '<a class="text-link" href="/recommendations">查看书籍详情</a>'
        : "";
    return `<article class="assistant-evidence" data-citation="${escapeHtml(item.citation)}" id="assistant-evidence-${run.id}-${index}">
      <div class="assistant-evidence-head">
        <strong>${escapeHtml(item.citation)} · 《${escapeHtml(item.source_title)}》</strong>
        <span>${escapeHtml(item.location)}</span>
      </div>
      <p>${escapeHtml(item.excerpt).replace(/\n/g, "<br>")}</p>
      ${sectionLink}
    </article>`;
  }).join("") : '<p class="assistant-no-evidence">这次回答没有可引用的原文。</p>';
  exchange.innerHTML = `
    <div class="assistant-question"><span>你问</span><p>${escapeHtml(run.question)}</p></div>
    <div class="assistant-answer">
      <div class="assistant-answer-head">
        <strong>阅读助手</strong>
        <span>${escapeHtml(providerLabel(run.provider))}</span>
      </div>
      <p>${citationText(run.answer)}</p>
      <details class="assistant-sources" ${run.evidence.length ? "" : "open"}>
        <summary>查看 ${run.evidence.length} 条引用依据</summary>
        <div class="assistant-evidence-list">${evidence}</div>
      </details>
    </div>`;
  thread.append(exchange);
  exchange.scrollIntoView({behavior: "smooth", block: "nearest"});
}

function resetAssistantThread(message = "") {
  assistantConversation = null;
  $("#assistant-thread").innerHTML = emptyAssistantMarkup();
  setAssistantStatus(message);
}

async function refreshClaims() {
  const claims = await api("/api/claims");
  const list = $("#claim-list");
  if (!claims.length) {
    list.innerHTML = '<div class="empty">还没有观点。挑选一条或多条卡片，写下你的暂定判断。</div>';
    return;
  }
  list.innerHTML = claims.map((claim) => `
    <article class="claim-card">
      <div><span class="badge ${claim.confirmed_at ? "" : "pending"}">${claim.confirmed_at ? "已确认" : "待确认"}</span>
        <h3>${escapeHtml(claim.statement)}</h3>
        <p>${claim.evidence.map((e) => `${e.stance === "support" ? "支持" : "反对"}：${escapeHtml(e.source_title)} · ${escapeHtml(e.location)}（卡片 #${e.card_id}）`).join("<br>")}</p>
      </div>
      <div class="claim-actions">
        ${claim.confirmed_at ? "" : `<button type="button" data-action="confirm" data-id="${claim.id}">确认观点</button>`}
        <button type="button" data-action="revise" data-id="${claim.id}">修订</button>
        <button type="button" data-action="history" data-id="${claim.id}">历史</button>
      </div>
    </article>`).join("");
  list.querySelectorAll("button[data-action]").forEach((button) => button.addEventListener("click", () => run(async () => {
    const id = Number(button.dataset.id);
    if (button.dataset.action === "confirm") {
      await api(`/api/claims/${id}/confirm`, {method: "POST"});
      notice("观点已确认");
      await refreshClaims();
    } else if (button.dataset.action === "revise") {
      const current = claims.find((claim) => claim.id === id);
      const statement = prompt("修订你的观点", current.statement);
      if (statement === null) return;
      if (!statement.trim()) { notice("观点不能为空", true); return; }
      await api(`/api/claims/${id}`, {method: "PATCH", body: JSON.stringify({statement: statement.trim(), status: "revised"})});
      notice("修订已保存，请重新确认");
      await refreshClaims();
    } else {
      const history = await api(`/api/claims/${id}/history`);
      alert(history.length ? history.map((item) => `${item.changed_at} · ${item.statement}`).join("\n\n") : "暂无修订记录");
    }
  })));
}

$("#source-form").addEventListener("submit", (event) => {
  event.preventDefault();
  run(async () => {
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    await api("/api/sources", {method: "POST", body: JSON.stringify(values)});
    form.reset();
    await refreshSources();
    notice("来源已保存");
  });
});

$("#card-form").addEventListener("submit", (event) => {
  event.preventDefault();
  run(async () => {
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    values.source_id = Number(values.source_id);
    await api("/api/cards", {method: "POST", body: JSON.stringify(values)});
    form.reset();
    await refreshEvidence();
    notice("阅读卡片已保存");
  });
});

$("#search-form").addEventListener("submit", (event) => {
  event.preventDefault();
  run(async () => renderComparison(await api(`/api/compare?q=${encodeURIComponent($("#search-query").value.trim())}`)));
});

$("#assistant-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const question = form.elements.question.value.trim();
  if (!question) return;
  const submit = $("#assistant-submit");
  const modelSelector = $("#assistant-model");
  const modelId = modelSelector.value;
  submit.disabled = true;
  modelSelector.disabled = true;
  submit.textContent = "正在检索…";
  const stages = [
    "正在检索书架与阅读卡片…",
    "正在比较证据与引用…",
    "正在组织页边批注…",
  ];
  let stageIndex = 0;
  setAssistantStatus(stages[0], false, true);
  const stageTimer = window.setInterval(() => {
    stageIndex = Math.min(stages.length - 1, stageIndex + 1);
    setAssistantStatus(stages[stageIndex], false, true);
  }, 1100);
  run(async () => {
    try {
      const result = await api("/api/agent/ask", {
        method: "POST",
        body: JSON.stringify({
          question,
          ...(modelId ? {model_id: modelId} : {}),
          ...(assistantConversation ? {conversation_id: assistantConversation} : {}),
        }),
      });
      assistantConversation = result.conversation_id;
      renderAssistantRun(result);
      form.elements.question.value = "";
      setAssistantStatus("回答已生成。可以继续追问，或点击引用核对原文。");
      await loadAssistantStatus();
    } finally {
      window.clearInterval(stageTimer);
      $("#assistant-status").classList.remove("is-loading");
      submit.disabled = false;
      modelSelector.disabled = false;
      submit.textContent = "检索并回答";
    }
  });
});

$("#assistant-new").addEventListener("click", () => resetAssistantThread("已开始新对话。"));

$("#assistant-model").addEventListener("change", (event) => {
  saveModelChoice(event.currentTarget.value);
  updateAssistantIndexText();
});

$("#assistant-reindex").addEventListener("click", () => run(async () => {
  const button = $("#assistant-reindex");
  button.disabled = true;
  button.textContent = "正在重建…";
  setAssistantStatus("正在重新整理卡片和书籍章节…");
  try {
    const data = await api("/api/ai/index", {method: "POST"});
    assistantIndexData = {
      chunks: data.chunks,
      cards: data.cards,
      knowledgeEntries: data.knowledge_entries || 0,
    };
    updateAssistantIndexText();
    setAssistantStatus("索引已重建。");
  } finally {
    button.disabled = false;
    button.textContent = "重建索引";
  }
}));

$("#assistant-thread").addEventListener("click", (event) => {
  const citation = event.target.closest(".citation-link");
  if (!citation) return;
  const exchange = citation.closest(".assistant-exchange");
  const target = [...exchange.querySelectorAll(".assistant-evidence")]
    .find((item) => item.dataset.citation === citation.dataset.citation);
  if (!target) return;
  target.scrollIntoView({behavior: "smooth", block: "center"});
  target.classList.remove("is-targeted");
  requestAnimationFrame(() => target.classList.add("is-targeted"));
});

function setupWorkspaceModes() {
  const buttons = [...document.querySelectorAll("[data-workspace-mode]")];
  if (!buttons.length) return;
  const sections = Object.fromEntries(
    buttons.map((button) => [button.dataset.workspaceMode, document.getElementById(button.dataset.workspaceMode)]),
  );

  function activate(mode, {updateHash = true} = {}) {
    const selected = sections[mode] ? mode : "capture";
    buttons.forEach((button) => {
      const active = button.dataset.workspaceMode === selected;
      button.setAttribute("aria-selected", String(active));
      button.tabIndex = active ? 0 : -1;
    });
    for (const [key, section] of Object.entries(sections)) {
      if (section) section.hidden = key !== selected;
    }
    document.body.dataset.workspaceMode = selected;
    if (updateHash && location.hash !== `#${selected}`) {
      history.replaceState(null, "", `${location.pathname}${location.search}#${selected}`);
    }
  }

  buttons.forEach((button, index) => {
    button.addEventListener("click", () => activate(button.dataset.workspaceMode));
    button.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      const direction = event.key === "ArrowRight" ? 1 : -1;
      const next = buttons[(index + direction + buttons.length) % buttons.length];
      next.focus();
      activate(next.dataset.workspaceMode);
    });
  });
  window.addEventListener("hashchange", () => activate(location.hash.slice(1), {updateHash: false}));
  activate(location.hash.slice(1) || "capture", {updateHash: false});
}

setupWorkspaceModes();
window.addEventListener("life-library:models-changed", loadAssistantStatus);

document.querySelectorAll(".assistant-prompts [data-question]").forEach((button) => {
  button.addEventListener("click", () => {
    const question = $("#assistant-form").elements.question;
    question.value = button.dataset.question;
    question.focus();
  });
});

$("#claim-form").addEventListener("submit", (event) => {
  event.preventDefault();
  run(async () => {
    const evidence = [...$("#evidence-picker").querySelectorAll(".evidence-row")]
      .filter((row) => row.querySelector('input[type="checkbox"]').checked)
      .map((row) => ({card_id: Number(row.querySelector('input[type="checkbox"]').value), stance: row.querySelector("select").value}));
    if (!evidence.length) { notice("请至少选择一条证据", true); return; }
    const form = event.currentTarget;
    await api("/api/claims", {method: "POST", body: JSON.stringify({statement: form.elements.statement.value.trim(), evidence})});
    form.reset();
    await refreshClaims();
    notice("暂定观点已保存，请确认或修订");
  });
});

$("#export-button").addEventListener("click", () => run(async () => {
  const data = await api("/api/export");
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = `life-library-${new Date().toISOString().slice(0, 10)}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  notice("数据已导出");
}));

$("#delete-button").addEventListener("click", () => run(async () => {
  if (!confirm("确定清除当前书库的阅读记录、电子书文件和推荐偏好吗？此操作无法撤销。")) return;
  await api("/api/data", {method: "DELETE"});
  await Promise.all([refreshSources(), refreshEvidence(), refreshClaims()]);
  $("#compare-results").innerHTML = '<div class="empty">数据已清除。</div>';
  resetAssistantThread("数据已清除，已开始新对话。");
  await loadAssistantStatus();
  notice("全部数据已删除");
}));

run(async () => {
  await Promise.all([refreshSources(), refreshEvidence(), refreshClaims(), loadAssistantStatus()]);
});
