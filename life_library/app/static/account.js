const slot = document.querySelector("[data-account-slot]");
const button = slot.querySelector("button");
let username = null;
let busy = false;
let mode = "login";
let firstSetup = false;
let interestOpener = null;
let interestGroups = [];
let interestStep = 0;
const selectedInterests = new Set();
const $ = (selector) => document.querySelector(selector);
const escapeHtml = (text) => String(text).replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

document.body.insertAdjacentHTML("beforeend", `
  <dialog id="account-dialog" class="profile-dialog" aria-labelledby="account-title">
    <div class="profile-heading">
      <div><p class="eyebrow">本地账户</p><h2 id="account-title">登录人生图书馆</h2></div>
      <button class="profile-close" type="button" id="account-close" aria-label="关闭账户窗口">×</button>
    </div>
    <div id="account-signed-in" hidden>
      <p>当前登录：<strong id="account-username"></strong></p>
      <p class="profile-description">书架、阅读卡片、观点和推荐偏好都保存在此账户的本地书库。</p>
      <button class="button secondary" id="account-logout" type="button">退出登录</button>
    </div>
    <form id="account-form">
      <p id="account-hint" class="profile-description"></p>
      <label>用户名<input name="username" required autocomplete="username" minlength="3" maxlength="24" pattern="[A-Za-z0-9_]{3,24}" placeholder="3–24 位字母、数字或下划线"></label>
      <label>密码<input name="password" type="password" required minlength="8" maxlength="128" placeholder="至少 8 位字符"></label>
      <div class="profile-actions">
        <button class="button primary" id="account-submit" type="submit"></button>
        <button class="button secondary" id="account-switch" type="button"></button>
      </div>
    </form>
    <p id="account-status" class="profile-status" role="status"></p>
  </dialog>
  <dialog id="interest-dialog" class="profile-dialog interest-dialog" aria-labelledby="interest-title" aria-describedby="interest-description">
    <div class="profile-heading">
      <div><p class="eyebrow">个性化书单</p><h2 id="interest-title">选择你的阅读类别</h2></div>
      <button class="profile-close" type="button" id="interest-close" aria-label="关闭兴趣窗口">×</button>
    </div>
    <p id="interest-description" class="profile-description">按顺序浏览 6 个大类，可多选每一类中的方向。暂时不想选的类别可以直接跳过，之后仍可调整。</p>
    <form id="interest-form">
      <div class="interest-wizard-head">
        <div><span id="interest-step-label">正在加载…</span><strong id="interest-group-title"></strong></div>
        <span id="interest-count" aria-live="polite">已选 0 个类别</span>
      </div>
      <div class="interest-progress" aria-hidden="true"><span id="interest-progress-bar"></span></div>
      <fieldset class="interest-options" id="interest-options"><legend class="sr-only">阅读兴趣</legend></fieldset>
      <div class="profile-actions interest-wizard-actions">
        <button class="button secondary" id="interest-prev" type="button">上一类</button>
        <button class="button secondary" id="interest-skip" type="button">跳过这一类</button>
        <button class="button primary" id="interest-next" type="button">下一类</button>
      </div>
      <button id="interest-skip-all" class="interest-skip-all text-button" type="button">全部跳过</button>
      <p id="interest-status" class="profile-status" role="status"></p>
    </form>
  </dialog>`);

const accountDialog = $("#account-dialog");
const accountForm = $("#account-form");
const interestDialog = $("#interest-dialog");
const interestForm = $("#interest-form");

async function request(path, method = "GET", payload) {
  const response = await fetch(path, {
    method, signal: AbortSignal.timeout?.(10000),
    ...(payload === undefined ? {} : {headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)}),
  });
  if (response.status === 204) return null;
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "请检查填写的内容后重试。");
  return body;
}

function status(target, message, error = false) {
  const element = $(target);
  element.textContent = message;
  element.classList.toggle("error", error);
}

function setMode(next) {
  mode = next;
  const register = mode === "register";
  $("#account-title").textContent = register ? "注册本地账户" : "登录人生图书馆";
  $("#account-submit").textContent = register ? "注册并登录" : "登录";
  $("#account-switch").textContent = register ? "已有账户，去登录" : "注册新账户";
  $("#account-hint").textContent = register ? "注册后将创建独立书库。现有访客记录仍可在退出登录后访问。" : "登录后使用自己的书库。也可以关闭窗口，继续以访客身份使用。";
  accountForm.elements.password.autocomplete = register ? "new-password" : "current-password";
  accountForm.elements.password.value = "";
  status("#account-status", "");
}

function showAccount() {
  $("#account-signed-in").hidden = !username;
  accountForm.hidden = Boolean(username);
  if (username) {
    $("#account-title").textContent = "账户";
    $("#account-username").textContent = username;
    status("#account-status", "");
  } else {
    setMode("login");
  }
  accountDialog.showModal();
  if (!username) accountForm.elements.username.focus();
}

function optionMarkup(option, selected) {
  return '<label class="interest-option"><input type="checkbox" name="interest" value="' +
    escapeHtml(option.id) + '"' + (selected ? " checked" : "") + '><span>' +
    escapeHtml(option.title) + '</span></label>';
}

function groupMarkup(group, selected) {
  const selectedCount = group.options.filter((option) => selected.has(option.id)).length;
  return '<section class="interest-group" data-interest-group="' + escapeHtml(group.id) + '">' +
    '<div class="interest-group-head"><div><strong>' + escapeHtml(group.title) +
    '</strong><span data-group-count>' + selectedCount + " / " + group.options.length +
    '</span></div><button class="text-button" type="button" data-interest-group-toggle>' +
    (selectedCount === group.options.length ? "取消全选" : "全选") +
    '</button></div><div class="interest-option-grid">' +
    group.options.map((option) => optionMarkup(option, selected.has(option.id))).join("") +
    '</div></section>';
}

function syncInterestStep() {
  const last = interestStep === interestGroups.length - 1;
  $("#interest-count").textContent = "已选 " + selectedInterests.size + " 个类别";
  $("#interest-prev").disabled = busy || interestStep === 0;
  $("#interest-skip").disabled = busy;
  $("#interest-next").disabled = busy;
  $("#interest-skip-all").disabled = busy;
  $("#interest-skip").textContent = last ? "跳过并完成" : "跳过这一类";
  $("#interest-next").textContent = last ? "完成并查看推荐" : "下一类";
  $("#interest-skip-all").hidden = !firstSetup;
  const current = interestGroups[interestStep];
  if (current) {
    const selectedCount = current.options.filter((option) => selectedInterests.has(option.id)).length;
    const group = $("#interest-options [data-interest-group]");
    group.querySelector("[data-group-count]").textContent =
      selectedCount + " / " + current.options.length;
    group.querySelector("[data-interest-group-toggle]").textContent =
      selectedCount === current.options.length ? "取消全选" : "全选";
  }
}

function renderInterestStep(focus = false) {
  const group = interestGroups[interestStep];
  if (!group) return;
  $("#interest-step-label").textContent = "第 " + (interestStep + 1) + " / " + interestGroups.length + " 类";
  $("#interest-group-title").textContent = group.title;
  $("#interest-progress-bar").style.width =
    ((interestStep + 1) / interestGroups.length * 100) + "%";
  $("#interest-options").innerHTML =
    '<legend class="sr-only">阅读兴趣</legend>' + groupMarkup(group, selectedInterests);
  interestDialog.scrollTop = 0;
  syncInterestStep();
  if (focus) {
    const first = $("#interest-options input");
    (first || $("#interest-prev")).focus({preventScroll: true});
  }
}

async function showInterests(opener = null, first = false, loadedProfile = null) {
  if (interestDialog.open) return;
  interestOpener = opener;
  firstSetup = first;
  interestGroups = [];
  interestStep = 0;
  selectedInterests.clear();
  status("#interest-status", "正在加载兴趣选项…");
  $("#interest-options").innerHTML = '<legend class="sr-only">阅读兴趣</legend>';
  $("#interest-step-label").textContent = "正在加载…";
  $("#interest-group-title").textContent = "";
  $("#interest-prev").disabled = true;
  $("#interest-skip").disabled = true;
  $("#interest-next").disabled = true;
  interestDialog.showModal();
  try {
    const profile = loadedProfile ?? await request("/api/recommendations/profile");
    if (!interestDialog.open) return;
    if (first && profile.configured) { interestDialog.close(); return; }
    interestGroups = profile.groups;
    profile.interests.forEach((interest) => selectedInterests.add(interest));
    status("#interest-status", "");
    renderInterestStep();
  } catch {
    status("#interest-status", "无法加载兴趣选项。请关闭后再打开「调整兴趣」。", true);
  }
}

async function saveInterests(interests, goToBooks) {
  if (busy) return;
  busy = true;
  syncInterestStep();
  status("#interest-status", "正在保存…");
  try {
    await request("/api/recommendations/profile", "PUT", {interests});
    interestDialog.close();
    if (goToBooks) window.location.assign("/recommendations");
  } catch (error) {
    status("#interest-status", "保存失败：" + error.message, true);
  } finally {
    busy = false;
    syncInterestStep();
  }
}

function cancelInterests() {
  if (busy) return;
  if (firstSetup) {
    saveInterests([...selectedInterests], false);
  } else {
    interestDialog.close();
  }
}

function withAccountRequest(handler) {
  return async (event) => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    const submit = username ? $("#account-logout") : $("#account-submit");
    submit.disabled = true;
    $("#account-switch").disabled = true;
    status("#account-status", "处理中…");
    try {
      await handler();
      if (location.pathname.startsWith("/reader/")) window.location.assign("/bookshelf");
      else window.location.reload();
    } catch (error) {
      status("#account-status", error.message, true);
    } finally {
      busy = false;
      submit.disabled = false;
      $("#account-switch").disabled = false;
    }
  };
}

button.addEventListener("click", showAccount);
$("#account-switch").addEventListener("click", () => setMode(mode === "register" ? "login" : "register"));
$("#account-close").addEventListener("click", () => { if (!busy) accountDialog.close(); });
accountDialog.addEventListener("cancel", (event) => { if (busy) event.preventDefault(); });
accountDialog.addEventListener("close", () => { accountForm.reset(); button.focus(); });
accountForm.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.isComposing || event.keyCode === 229)) event.preventDefault();
});
accountForm.addEventListener("submit", withAccountRequest(async () => {
  await request("/api/auth/" + mode, "POST", Object.fromEntries(new FormData(accountForm)));
}));
$("#account-logout").addEventListener("click", withAccountRequest(() => request("/api/auth/logout", "POST")));

document.querySelectorAll("[data-interest-open]").forEach((element) => {
  element.addEventListener("click", () => showInterests(element));
});
$("#interest-options").addEventListener("change", (event) => {
  const input = event.target.closest('input[name="interest"]');
  if (!input) return;
  if (input.checked) selectedInterests.add(input.value);
  else selectedInterests.delete(input.value);
  syncInterestStep();
});
interestForm.addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-interest-group-toggle]");
  if (toggle) {
    const group = interestGroups[interestStep];
    const allSelected = group.options.every((option) => selectedInterests.has(option.id));
    group.options.forEach((option) => {
      if (allSelected) selectedInterests.delete(option.id);
      else selectedInterests.add(option.id);
    });
    renderInterestStep();
  }
});
$("#interest-prev").addEventListener("click", () => {
  if (interestStep === 0 || busy) return;
  interestStep -= 1;
  renderInterestStep(true);
});
$("#interest-next").addEventListener("click", () => {
  if (busy || !interestGroups.length) return;
  if (interestStep === interestGroups.length - 1) {
    saveInterests([...selectedInterests], true);
  } else {
    interestStep += 1;
    renderInterestStep(true);
  }
});
$("#interest-skip").addEventListener("click", () => {
  if (busy || !interestGroups.length) return;
  const group = interestGroups[interestStep];
  group.options.forEach((option) => selectedInterests.delete(option.id));
  if (interestStep === interestGroups.length - 1) {
    saveInterests([...selectedInterests], true);
  } else {
    interestStep += 1;
    renderInterestStep(true);
  }
});
$("#interest-skip-all").addEventListener("click", () => {
  if (!busy) saveInterests([], false);
});
$("#interest-close").addEventListener("click", cancelInterests);
interestDialog.addEventListener("cancel", (event) => { event.preventDefault(); cancelInterests(); });
interestDialog.addEventListener("close", () => interestOpener?.focus());

async function initialize() {
  try {
    ({username} = await request("/api/auth/session"));
    button.textContent = username || "登录";
    button.title = username ? "查看本地账户" : "登录或注册本地账户";
    if (!username) return;
    const profile = await request("/api/recommendations/profile");
    if (!profile.configured) await showInterests(null, true, profile);
  } catch {
    button.title = "账户服务暂不可用，点击后可重试";
  }
}
initialize();
