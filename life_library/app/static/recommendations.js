const $ = (selector) => document.querySelector(selector);
const grid = $("#book-grid");
const themeSelect = $("#book-theme");
const searchInput = $("#book-search");
const shelves = [...document.querySelectorAll("[data-shelf]")];
const note = $("#book-notice");
const undoButton = $("#book-undo");
const editionDialog = $("#book-edition");
const compactLayout = window.matchMedia("(max-width: 720px)").matches;
const initialBatch = compactLayout ? 8 : 16;
const state = {
  books: [],
  shelf: "discover",
  busy: false,
  undo: null,
  noticeTimer: undefined,
  visible: initialBatch,
  pageSize: initialBatch,
};
let editionTrigger;

const icons = {
  like: '<path d="M20.8 8.6c0 4.4-8.8 9.7-8.8 9.7s-8.8-5.3-8.8-9.7A4.5 4.5 0 0 1 12 7.3a4.5 4.5 0 0 1 8.8 1.3Z"/>',
  save: '<path d="M6 4h12v16l-6-4-6 4z"/>',
  hide: '<path d="M5 12h14"/>',
  restore: '<path d="M5 7v5h5M5 12a7 7 0 1 1 2 5"/>',
};
const emptyMessage = {
  discover: ["这个主题暂时没有推荐", "可以看看其他主题，或在「不感兴趣」中恢复书籍。"],
  saved: ["还没有收藏", "遇到想留着以后看的书，点一下「收藏」。"],
  liked: ["还没有喜欢的书", "喜欢一本书时，点「喜欢」让类似主题排在前面。"],
  dismissed: ["还没有隐藏的书", "标记「不感兴趣」的书会出现在这里。"],
};
const escapeHtml = (text) => String(text ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

async function request(path = "", change, expectArray = true) {
  const response = await fetch("/api/recommendations" + path, {
    signal: AbortSignal.timeout?.(8000),
    ...(change ? {method: "PATCH", headers: {"Content-Type": "application/json"}, body: JSON.stringify(change)} : {}),
  });
  if (!response.ok) throw new Error("Recommendation request failed");
  const data = await response.json();
  if (expectArray && !Array.isArray(data)) throw new Error("Unexpected book list");
  return data;
}

function booksOn(shelf) {
  if (shelf === "saved") return state.books.filter((book) => book.saved);
  if (shelf === "liked") return state.books.filter((book) => book.reaction === "liked");
  if (shelf === "dismissed") return state.books.filter((book) => book.reaction === "dismissed");
  return state.books.filter((book) => book.reaction !== "dismissed");
}

function actionButton(book, action, label, pressed, icon = action) {
  const a11y = typeof pressed === "boolean" ? ' aria-pressed="' + pressed + '"' : "";
  return '<button type="button" data-action="' + action + '" aria-label="' +
    escapeHtml(label + "：" + book.title) + '" data-tip="' + escapeHtml(label) + '"' + a11y +
    (state.busy ? " disabled" : "") +
    '><svg viewBox="0 0 24 24" aria-hidden="true">' + icons[icon] + "</svg>" +
    '<span class="sr-only">' + escapeHtml(label) + "</span></button>";
}

function bookCover(book, large = false) {
  const title = "《" + book.title + "》书目封面";
  const caption = large ? "封面暂不可用" : (book.category_label?.slice(0, 1) || "书");
  const coverUrl = book.edition?.cover_url;
  const image = coverUrl
    ? '<img class="book-cover-image" src="' + escapeHtml(coverUrl) + '" alt="' +
      (large ? escapeHtml(title) : "") + '" decoding="async"' + (large ? "" : ' loading="lazy"') + ">"
    : "";
  return '<div class="book-jacket' + (large ? " book-jacket-large" : "") + '">' +
    '<span class="book-jacket-fallback"' + (large ? "" : ' aria-hidden="true"') + ">" +
    escapeHtml(caption) + "</span>" + image + "</div>";
}

function bookCard(book, opened) {
  const dismissed = book.reaction === "dismissed";
  const stamps = [
    book.reaction === "liked" ? '<span class="book-stamp is-liked">喜欢</span>' : "",
    book.saved ? '<span class="book-stamp is-saved">收藏</span>' : "",
  ].join("");
  const actions = '<div class="book-actions">' +
    (dismissed ? "" : actionButton(book, "like", "喜欢", book.reaction === "liked")) +
    actionButton(book, "save", "收藏", book.saved) +
    actionButton(book, "hide", dismissed ? "恢复推荐" : "不感兴趣", undefined, dismissed ? "restore" : "hide") +
    "</div>";
  return '<article class="book-card' + (dismissed ? " is-dismissed" : "") + '" data-book="' +
    escapeHtml(book.id) + '">' +
    '<div class="book-card-visual">' + bookCover(book) +
    '<div class="book-stamps">' + stamps + "</div>" + actions + "</div>" +
    '<div class="book-card-body">' +
    '<p class="book-card-theme">' + escapeHtml(book.category_label || book.theme) + "</p>" +
    '<h2><button class="book-title" type="button" data-edition aria-haspopup="dialog" aria-label="' +
    escapeHtml("查看《" + book.title + "》的书目信息") + '">' + escapeHtml(book.title) + "</button></h2>" +
    '<p class="book-author">' + escapeHtml(book.author) + "</p>" +
    '<p class="book-reason"><span>推荐</span>' + escapeHtml(book.reason) + "</p>" +
    '<details class="book-prompt"' + (opened ? " open" : "") + ">" +
    '<summary>书目与读前思考</summary><p class="book-description">' +
    escapeHtml(book.description) + "</p><p class=\"book-reflection\">" +
    escapeHtml(book.prompt) + "</p></details></div></article>";
}

function showEdition(button) {
  const id = button.closest("[data-book]").dataset.book;
  const book = state.books.find((item) => item.id === id);
  if (!book || editionDialog.open) return;
  const {isbn, publisher, publication, translator, catalog_url, source_name} = book.edition;
  const hasEdition = Boolean(isbn);
  const metadata = [
    ["出版社", publisher || "暂无记录"],
    ["出版时间", publication || "请在线核对"],
    ["译者", translator || "—"],
    ["ISBN", isbn || "暂无记录"],
  ];
  $("#book-edition-content").innerHTML = '<div class="book-edition-layout">' + bookCover(book, true) + "<div>" +
    '<p class="eyebrow">' + (hasEdition ? "推荐版本 · 简体中文版" : "在线书目 · 版本待核对") + "</p>" +
    '<h2 id="book-edition-title">' + escapeHtml(book.title) + "</h2>" +
    '<p class="book-edition-author">' + escapeHtml(book.author) + "</p>" +
    '<dl class="book-edition-meta">' + metadata.map(([label, value]) =>
      '<div><dt>' + label + "</dt><dd" + (label === "ISBN" ? ' id="book-edition-isbn"' : "") +
      ">" + escapeHtml(value) + "</dd></div>").join("") + "</dl></div></div>" +
    '<p class="book-edition-summary">' + escapeHtml(book.description) +
    '</p><p class="book-edition-hint">' + (hasEdition
      ? "选取常见简体中文版，查找纸书时可用 ISBN 核对封面与译本。"
      : "当前条目暂未绑定具体版本，可打开在线书目继续核对出版信息。") + "</p>";
  $("#book-edition-source").href = catalog_url;
  $("#book-edition-source").textContent = (source_name || "查看书目来源") + " ↗";
  $("#book-edition-copy").hidden = !hasEdition;
  $("#book-edition-status").textContent = "";
  editionTrigger = button;
  editionDialog.showModal();
}

async function copyIsbn() {
  const isbn = $("#book-edition-isbn");
  if (!isbn || !isbn.textContent.trim() || isbn.textContent.trim() === "暂无记录") return;
  const status = $("#book-edition-status");
  try {
    await navigator.clipboard.writeText(isbn.textContent);
    status.textContent = "ISBN 已复制";
  } catch {
    const selection = window.getSelection();
    if (!selection) return;
    const range = document.createRange();
    range.selectNodeContents(isbn);
    selection.removeAllRanges();
    selection.addRange(range);
    status.textContent = "已选中 ISBN，可手动复制";
  }
}

function render() {
  const selectedCategory = themeSelect.value;
  const query = searchInput.value.trim().toLocaleLowerCase("zh-CN");
  const openIds = new Set([...grid.querySelectorAll("details[open]")].map((element) => element.closest("[data-book]").dataset.book));
  for (const button of shelves) {
    const {shelf} = button.dataset;
    button.setAttribute("aria-pressed", String(shelf === state.shelf));
    button.querySelector("span").textContent = booksOn(shelf).length;
  }
  const books = booksOn(state.shelf).filter((book) => {
    if (selectedCategory && book.category !== selectedCategory) return false;
    if (!query) return true;
    const searchable = [
      book.title,
      book.author,
      book.category_label,
      book.category_group,
      book.description,
    ].join(" ").toLocaleLowerCase("zh-CN");
    return searchable.includes(query);
  });
  const visibleBooks = books.slice(0, state.visible);
  const [title, suggestion] = emptyMessage[state.shelf];
  const selectedLabel = themeSelect.selectedOptions[0]?.textContent || "";
  let countText = "共 " + books.length + " 本";
  if (books.length > visibleBooks.length) countText += " · 当前显示 " + visibleBooks.length + " 本";
  if (selectedCategory) countText += " · " + selectedLabel;
  $("#book-count").textContent = countText;
  const loadMore = books.length > visibleBooks.length
    ? '<div class="book-more"><button class="button secondary" type="button" data-load-more>显示更多（还有 ' +
      (books.length - visibleBooks.length) + " 本）</button></div>"
    : "";
  grid.innerHTML = books.length ? visibleBooks.map((book) => bookCard(book, openIds.has(book.id))).join("") + loadMore :
    '<div class="book-state"><strong>' + (selectedCategory || query ? "当前条件下暂无书籍" : title) + "</strong><p>" +
    suggestion + "</p>" + (selectedCategory || query ?
      '<button class="button secondary" type="button" data-reset-filters>清除筛选</button>' :
      state.shelf !== "discover" ? '<button class="button secondary" type="button" data-discover>回到推荐</button>' : "") +
    "</div>";
}

function changeShelf(shelf, focus = false) {
  state.shelf = shelf;
  state.visible = state.pageSize;
  render();
  if (focus) shelves.find((button) => button.dataset.shelf === shelf).focus();
}

function resetFilters() {
  themeSelect.value = "";
  searchInput.value = "";
  state.visible = state.pageSize;
  render();
  searchInput.focus();
}

function announce(message, undo = null, error = false) {
  clearTimeout(state.noticeTimer);
  state.undo = undo;
  note.hidden = false;
  note.classList.toggle("error", error);
  $("#book-notice-text").textContent = message;
  undoButton.hidden = !undo;
  if (!undo) state.noticeTimer = setTimeout(() => { note.hidden = true; }, 4200);
}

function changesFor(book, action) {
  if (action === "like") {
    const liked = book.reaction !== "liked";
    return [{reaction: liked ? "liked" : "neutral"}, liked ? "已喜欢，相关主题会排在前面。" : "已取消喜欢。"];
  }
  if (action === "save") return [{saved: !book.saved}, book.saved ? "已取消收藏。" : "已加入收藏。"];
  if (book.reaction === "dismissed") return [{reaction: "neutral"}, "已恢复推荐。"];
  return [{reaction: "dismissed"}, "已隐藏这本书。", {id: book.id, change: {reaction: book.reaction}}];
}

function focusAfterUpdate(id, action) {
  const card = [...grid.querySelectorAll("[data-book]")].find((element) => element.dataset.book === id);
  const button = card?.querySelector('[data-action="' + action + '"]') ||
    shelves.find((element) => element.dataset.shelf === state.shelf);
  button?.focus({preventScroll: true});
}

async function update(id, change, message, {action, undo = null, restoreFocus = false} = {}) {
  if (state.busy) return;
  state.busy = true;
  grid.setAttribute("aria-busy", "true");
  grid.querySelectorAll(".book-actions button").forEach((button) => { button.disabled = true; });
  undoButton.disabled = true;
  try {
    state.books = await request("/" + encodeURIComponent(id), change);
    announce(message, undo);
  } catch {
    announce("保存失败，请重试。", state.undo, true);
  } finally {
    state.busy = false;
    grid.setAttribute("aria-busy", "false");
    undoButton.disabled = false;
    render();
    if (restoreFocus) focusAfterUpdate(id, action);
  }
}

async function load() {
  grid.setAttribute("aria-busy", "true");
  grid.innerHTML = '<div class="book-state" role="status"><strong>正在准备书单…</strong></div>';
  try {
    const [books, profile] = await Promise.all([
      request(),
      request("/profile", undefined, false),
    ]);
    state.books = books;
    const guideCopy = $("#book-guide-copy");
    if (guideCopy && profile.personalization?.summary) {
      guideCopy.textContent = profile.personalization.summary;
    }
    const categories = new Map();
    for (const book of state.books) {
      categories.set(book.category, {
        label: book.category_label,
        group: book.category_group,
      });
    }
    themeSelect.replaceChildren(new Option("全部类型", ""));
    [...categories.entries()]
      .sort(([keyA, a], [keyB, b]) => a.group.localeCompare(b.group, "zh-CN") || a.label.localeCompare(b.label, "zh-CN"))
      .forEach(([id, category]) => themeSelect.add(new Option(category.label, id)));
    $("#book-toolbar").hidden = false;
    state.visible = state.pageSize;
    render();
  } catch {
    grid.innerHTML = '<div class="book-state"><strong role="alert">暂时无法加载书单</strong>' +
      '<p>请确认本地服务已启动，再重试。</p><button class="button secondary" type="button" data-retry>重试</button></div>';
  } finally {
    grid.setAttribute("aria-busy", "false");
  }
}

for (const button of shelves) button.addEventListener("click", () => changeShelf(button.dataset.shelf));
themeSelect.addEventListener("change", () => {
  state.visible = state.pageSize;
  render();
});
searchInput.addEventListener("input", () => {
  state.visible = state.pageSize;
  render();
});
grid.addEventListener("click", (event) => {
  const edition = event.target.closest("[data-edition]");
  if (edition) { showEdition(edition); return; }
  if (event.target.closest("[data-retry]")) { load(); return; }
  if (event.target.closest("[data-discover]")) { changeShelf("discover", true); return; }
  if (event.target.closest("[data-reset-filters]")) { resetFilters(); return; }
  if (event.target.closest("[data-load-more]")) {
    state.visible += state.pageSize;
    render();
    return;
  }
  const button = event.target.closest("[data-action]");
  const book = state.books.find((item) => item.id === button?.closest("[data-book]").dataset.book);
  if (!button || !book || state.busy) return;
  const {action} = button.dataset;
  const [change, message, undo] = changesFor(book, action);
  update(book.id, change, message, {action, undo, restoreFocus: event.detail === 0});
});
undoButton.addEventListener("click", () => {
  if (!state.undo) return;
  const {id, change} = state.undo;
  update(id, change, "已撤销隐藏。", {action: "hide", restoreFocus: true});
});
document.addEventListener("error", (event) => {
  if (event.target instanceof HTMLImageElement && event.target.classList.contains("book-cover-image")) {
    event.target.hidden = true;
  }
}, true);
editionDialog.addEventListener("close", () => {
  const returnFocus = editionTrigger?.isConnected ? editionTrigger : shelves.find((button) => button.dataset.shelf === state.shelf);
  returnFocus?.focus({preventScroll: true});
});
$("#book-edition-copy").addEventListener("click", copyIsbn);
load();
