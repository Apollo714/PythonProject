const slot = document.querySelector("[data-account-slot]");
if (slot) {
  const trigger = document.createElement("button");
  trigger.className = "api-settings-button";
  trigger.type = "button";
  trigger.textContent = "API";
  trigger.title = "导入或管理模型 API";
  trigger.setAttribute("aria-haspopup", "dialog");
  slot.prepend(trigger);

  const root = document.createElement("div");
  root.innerHTML = `
    <dialog id="api-settings-dialog" class="api-dialog" aria-labelledby="api-settings-title">
      <div class="api-dialog-head">
        <div><p class="eyebrow">MODEL ACCESS · 模型接口</p><h2 id="api-settings-title">导入模型 API</h2></div>
        <button class="api-dialog-close" id="api-settings-close" type="button" aria-label="关闭 API 设置">×</button>
      </div>
      <p class="api-dialog-note">密钥只保存在本机 <code>data/llm_settings.json</code>，保存后不会在接口或页面中回显完整内容。自定义 API 保存后会立即加入模型选择列表。</p>
      <div class="api-section-label"><strong>已保存的 API</strong><span id="api-settings-count">0 个配置</span></div>
      <div id="api-provider-list" class="api-provider-list"></div>
      <div class="api-section-label"><strong id="api-form-title">添加 API</strong><span>LOCAL CREDENTIAL STORE</span></div>
      <form id="api-provider-form" autocomplete="off">
        <div class="api-form-grid">
          <label>服务类型
            <select name="preset">
              <option value="openai">OpenAI</option>
              <option value="openai-compatible">OpenAI 兼容 / 本地模型</option>
              <option value="deepseek">DeepSeek</option>
              <option value="anthropic">Anthropic</option>
              <option value="gemini">Google Gemini</option>
              <option value="ollama">Ollama</option>
            </select>
          </label>
          <label>配置 ID
            <input name="id" required maxlength="64" pattern="[a-z0-9][a-z0-9._-]{0,63}" placeholder="例如 my-openai">
          </label>
          <label>显示名称
            <input name="label" required maxlength="80" placeholder="在模型下拉框中显示">
          </label>
          <label>模型名称
            <input name="model" required maxlength="200" placeholder="例如 gpt-4.1-mini">
          </label>
          <label class="is-wide">Base URL
            <input name="base_url" type="url" required maxlength="1000" placeholder="https://api.openai.com/v1">
          </label>
          <label class="is-wide">API Key
            <input name="api_key" type="password" maxlength="2000" autocomplete="new-password" placeholder="sk-...">
          </label>
        </div>
        <label class="api-check"><input name="make_default" type="checkbox">保存后设为默认模型</label>
        <div class="api-dialog-actions">
          <button class="button primary" id="api-provider-save" type="submit">保存 API</button>
          <button class="button secondary" id="api-provider-reset" type="button">新建配置</button>
          <span id="api-dialog-status" class="api-dialog-status" role="status"></span>
        </div>
      </form>
    </dialog>`;
  document.body.append(root);

  const dialog = document.getElementById("api-settings-dialog");
  const list = document.getElementById("api-provider-list");
  const form = document.getElementById("api-provider-form");
  const status = document.getElementById("api-dialog-status");
  const formTitle = document.getElementById("api-form-title");
  const count = document.getElementById("api-settings-count");
  let providers = [];
  let catalog = [];
  let editingId = null;

  const presets = {
    openai: {
      api: "openai", id: "openai", label: "OpenAI",
      base_url: "https://api.openai.com/v1", model: "gpt-4.1-mini",
    },
    "openai-compatible": {
      api: "openai", id: "custom-openai", label: "自定义 OpenAI 接口",
      base_url: "", model: "",
    },
    deepseek: {
      api: "openai", id: "deepseek", label: "DeepSeek",
      base_url: "https://api.deepseek.com/v1", model: "deepseek-chat",
    },
    anthropic: {
      api: "anthropic", id: "anthropic", label: "Anthropic",
      base_url: "https://api.anthropic.com/v1", model: "claude-sonnet-4-5",
    },
    gemini: {
      api: "gemini", id: "gemini", label: "Google Gemini",
      base_url: "https://generativelanguage.googleapis.com/v1beta", model: "gemini-2.5-flash",
    },
    ollama: {
      api: "ollama", id: "ollama", label: "Ollama",
      base_url: "http://127.0.0.1:11434", model: "qwen2.5:7b",
    },
  };

  function setState(message, error = false) {
    status.textContent = message || "";
    status.classList.toggle("error", error);
  }

  async function request(path, options = {}) {
    const response = await fetch(path, {signal: AbortSignal.timeout?.(12000), ...options});
    const body = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(typeof body?.detail === "string" ? body.detail : `请求失败（${response.status}）`);
    }
    return body;
  }

  function slug(value) {
    return String(value || "")
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9._-]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 60) || "custom-model";
  }

  function applyPreset(name, {keepIdentity = false} = {}) {
    const preset = presets[name] || presets.openai;
    form.elements.preset.value = name in presets ? name : "openai";
    if (!keepIdentity) form.elements.id.value = preset.id;
    form.elements.label.value = preset.label;
    form.elements.model.value = preset.model;
    form.elements.base_url.value = preset.base_url;
    form.elements.api_key.value = "";
    updateKeyPlaceholder();
  }

  function updateKeyPlaceholder() {
    const existing = providers.find((item) => item.id === editingId);
    const api = presets[form.elements.preset.value]?.api;
    if (api === "ollama") {
      form.elements.api_key.placeholder = "Ollama 通常不需要 API Key";
    } else if (existing?.has_api_key) {
      form.elements.api_key.placeholder = "已保存密钥；留空保持不变";
    } else {
      form.elements.api_key.placeholder = "sk-...";
    }
  }

  function resetForm() {
    editingId = null;
    formTitle.textContent = "添加 API";
    form.elements.id.readOnly = false;
    applyPreset("openai");
    form.elements.make_default.checked = false;
    setState("");
  }

  function statusFor(model) {
    if (!model) return { label: "待刷新", cls: "is-missing" };
    if (model.available) return { label: "可用", cls: "" };
    return { label: "缺少密钥或服务离线", cls: "is-missing" };
  }

  function renderProviders() {
    count.textContent = `${providers.length} 个配置`;
    if (!providers.length) {
      list.innerHTML = '<div class="api-provider-empty">还没有通过界面导入 API。填写下方表单即可添加。</div>';
      return;
    }
    const catalogById = new Map(catalog.map((item) => [item.id, item]));
    const defaultId = document.body.dataset.defaultModel || "";
    list.innerHTML = providers.map((provider) => {
      const statusInfo = statusFor(catalogById.get(provider.id));
      const isDefault = provider.is_default || provider.id === defaultId;
      const badges = [
        isDefault ? '<span class="api-provider-badge is-default">默认</span>' : "",
        provider.has_api_key ? '<span class="api-provider-badge">密钥已保存</span>' :
          `<span class="api-provider-badge ${statusInfo.cls}">${statusInfo.label}</span>`,
      ].join("");
      return `<article class="api-provider-card${isDefault ? " is-default" : ""}" data-provider="${escapeHtml(provider.id)}">
        <div class="api-provider-main">
          <strong>${escapeHtml(provider.label)}</strong><code>${escapeHtml(provider.id)} · ${escapeHtml(provider.api)}</code>
          <p>${escapeHtml(provider.base_url)} · ${escapeHtml(provider.model)}</p>
          <div>${badges}</div>
        </div>
        <div class="api-provider-actions">
          ${isDefault ? "" : `<button type="button" data-provider-action="default">设为默认</button>`}
          <button type="button" data-provider-action="edit">编辑</button>
          <button type="button" data-provider-action="delete">删除</button>
        </div>
      </article>`;
    }).join("");
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[char]));
  }

  async function loadProviders() {
    try {
      const data = await request("/api/ai/providers");
      providers = data.providers || [];
      catalog = data.catalog?.models || [];
      document.body.dataset.defaultModel = data.default_model || "";
      renderProviders();
    } catch (error) {
      list.innerHTML = `<div class="api-provider-empty">${escapeHtml(error.message)}</div>`;
    }
  }

  function startEdit(id) {
    const provider = providers.find((item) => item.id === id);
    if (!provider) return;
    editingId = provider.id;
    formTitle.textContent = "编辑 API";
    form.elements.preset.value = provider.api === "openai" && provider.id === "deepseek" ? "deepseek" :
      provider.api === "openai" && provider.id !== "openai" ? "openai-compatible" : provider.api;
    form.elements.id.value = provider.id;
    form.elements.id.readOnly = true;
    form.elements.label.value = provider.label;
    form.elements.model.value = provider.model;
    form.elements.base_url.value = provider.base_url;
    form.elements.api_key.value = "";
    form.elements.make_default.checked = provider.is_default || provider.id === (document.body.dataset.defaultModel || "");
    updateKeyPlaceholder();
    setState("");
    form.scrollIntoView({behavior: "smooth", block: "nearest"});
    form.elements.label.focus();
  }

  async function saveProvider(event) {
    event.preventDefault();
    const save = document.getElementById("api-provider-save");
    const preset = presets[form.elements.preset.value] || presets.openai;
    const payload = {
      id: slug(form.elements.id.value),
      label: form.elements.label.value.trim(),
      api: preset.api,
      base_url: form.elements.base_url.value.trim(),
      model: form.elements.model.value.trim(),
      make_default: form.elements.make_default.checked,
    };
    const key = form.elements.api_key.value.trim();
    if (key) payload.api_key = key;
    save.disabled = true;
    setState("正在保存…");
    try {
      await request("/api/ai/providers", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
      });
      resetForm();
      await loadProviders();
      setState("API 已保存，可在模型下拉框中选择。");
      window.dispatchEvent(new CustomEvent("life-library:models-changed"));
    } catch (error) {
      setState(error.message, true);
    } finally {
      save.disabled = false;
    }
  }

  list.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-provider-action]");
    if (!button) return;
    const id = button.closest("[data-provider]")?.dataset.provider;
    const provider = providers.find((item) => item.id === id);
    if (!provider) return;
    const action = button.dataset.providerAction;
    if (action === "edit") {
      startEdit(id);
      return;
    }
    if (action === "delete") {
      if (!window.confirm(`删除模型 API「${provider.label}」？`)) return;
      try {
        await request(`/api/ai/providers/${encodeURIComponent(id)}`, {method: "DELETE"});
        window.dispatchEvent(new CustomEvent("life-library:models-changed"));
        setState("配置已删除。");
        await loadProviders();
        if (editingId === id) resetForm();
      } catch (error) {
        setState(error.message, true);
      }
      return;
    }
    if (action === "default") {
      try {
        await request("/api/ai/default", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({model_id: id}),
        });
        window.dispatchEvent(new CustomEvent("life-library:models-changed"));
        setState(`已将「${provider.label}」设为默认模型。`);
        await loadProviders();
      } catch (error) {
        setState(error.message, true);
      }
    }
  });

  form.elements.preset.addEventListener("change", () => applyPreset(form.elements.preset.value, {keepIdentity: Boolean(editingId)}));
  form.elements.label.addEventListener("blur", () => {
    if (editingId || form.elements.id.value !== presets[form.elements.preset.value]?.id) return;
    if (["openai-compatible"].includes(form.elements.preset.value)) {
      form.elements.id.value = slug(form.elements.label.value);
    }
  });
  form.addEventListener("submit", saveProvider);
  document.getElementById("api-provider-reset").addEventListener("click", resetForm);
  document.getElementById("api-settings-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });

  trigger.addEventListener("click", async () => {
    resetForm();
    await loadProviders();
    dialog.showModal();
  });

  resetForm();
}
