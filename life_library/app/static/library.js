const $ = (selector) => document.querySelector(selector);
const upload = $("#upload-books");
const reader = $("#reader");
const maxSize = 25 * 1024 * 1024;
const escapeHtml = (text) => String(text).replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

async function request(path, options) {
  const response = await fetch(path, {signal: AbortSignal.timeout?.(45000), ...options});
  if (response.status === 204) return null;
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "请检查输入后重试。");
  return body;
}

function message(selector, text, error = false) {
  const field = $(selector);
  field.textContent = text;
  field.classList.toggle("error", error);
}

function formatLabel(format) {
  return format === "md" ? "MD" : format.toUpperCase();
}

function bookTile(book) {
  const description = book.format === "pdf" ? "PDF 原页" : book.section_count + " 节正文";
  return '<article class="local-book"><span class="local-book-format" aria-hidden="true">' +
    escapeHtml(formatLabel(book.format)) + '</span><div><h3>' + escapeHtml(book.title) +
    '</h3><p class="library-muted">' + escapeHtml(book.creator) + " · " + escapeHtml(description) +
    ' · ' + escapeHtml(book.filename) + '</p><div class="local-book-actions">' +
    '<a class="button primary" href="/reader/' + book.id + '">开始阅读</a>' +
    '<button class="button secondary" type="button" data-remove="' + book.id +
    '">移除文件</button></div></div></article>';
}

async function loadBooks() {
  const container = $("#local-books");
  try {
    const books = await request("/api/books");
    $("#local-book-count").textContent = "共 " + books.length + " 本";
    container.innerHTML = books.length ? books.map(bookTile).join("") : '<p class="library-empty">书架还空着。导入一本已有的书就能开始阅读。</p>';
  } catch (error) {
    $("#local-book-count").textContent = "";
    container.innerHTML = '<div class="library-empty"><p>' + escapeHtml(error.message) +
      '</p><button class="button secondary" type="button" data-retry-books>重新加载书架</button></div>';
  }
}

function addImportResult(name, outcome, error = false) {
  const item = document.createElement("li");
  item.textContent = name + "：" + outcome;
  item.classList.toggle("error", error);
  $("#upload-results").append(item);
}

function updateMetadataControls() {
  const single = upload.elements.files.files.length === 1;
  upload.elements.title.disabled = !single;
  upload.elements.creator.disabled = !single;
}

async function importFiles(event) {
  event.preventDefault();
  const files = [...upload.elements.files.files];
  const submit = $("#upload-submit");
  if (submit.disabled || !files.length) return;
  const title = files.length === 1 ? upload.elements.title.value.trim() : "";
  const creator = files.length === 1 ? upload.elements.creator.value.trim() : "";
  submit.disabled = true;
  upload.elements.files.disabled = true;
  $("#upload-results").replaceChildren();
  let added = 0;
  let failed = 0;
  try {
    for (const [index, file] of files.entries()) {
      message("#upload-status", "正在导入 " + (index + 1) + " / " + files.length + "…");
      try {
        if (file.size > maxSize) throw new Error("文件超过 25 MB");
        const query = new URLSearchParams({filename: file.name, title, creator});
        const result = await request("/api/books/import?" + query, {
          method: "POST", headers: {"Content-Type": "application/octet-stream"}, body: file,
        });
        if (result.created) added += 1;
        addImportResult(file.name, result.created ? "导入成功" : "已在书架中");
      } catch (error) {
        failed += 1;
        addImportResult(file.name, error.message, true);
      }
    }
    upload.reset();
    await loadBooks();
    message("#upload-status", "已新增 " + added + " 本" + (failed ? "，" + failed + " 个文件未导入。" : "。"), failed > 0);
  } finally {
    submit.disabled = false;
    upload.elements.files.disabled = false;
    updateMetadataControls();
  }
}

function setupShelf() {
  upload.addEventListener("submit", importFiles);
  upload.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.isComposing || event.keyCode === 229)) event.preventDefault();
  });
  upload.elements.files.addEventListener("change", updateMetadataControls);
  updateMetadataControls();
  $("#local-books").addEventListener("click", async (event) => {
    if (event.target.closest("[data-retry-books]")) { await loadBooks(); return; }
    const remove = event.target.closest("[data-remove]");
    if (!remove || !window.confirm("移除这本书的文件？已经写下的阅读卡片仍会保留。")) return;
    remove.disabled = true;
    try {
      await request("/api/books/" + remove.dataset.remove, {method: "DELETE"});
      await loadBooks();
    } catch (error) {
      message("#upload-status", error.message, true);
      remove.disabled = false;
    }
  });
  loadBooks();
}

function setupTextReader(endpoint, book) {
  const select = $("#reader-section");
  const previous = $("#reader-prev");
  const next = $("#reader-next");
  const text = $("#reader-text");
  let active = 0;
  let requestNumber = 0;
  select.replaceChildren(...book.sections.map((section, index) => new Option(section.title, index)));
  $("#text-reader").hidden = false;

  async function openSection(index, moveFocus = false) {
    const section = book.sections[index];
    if (!section) return;
    const turn = ++requestNumber;
    active = index;
    select.value = String(index);
    previous.disabled = active === 0;
    next.disabled = active === book.sections.length - 1;
    $("#reader-section-title").textContent = section.title;
    text.textContent = "正在加载正文…";
    message("#reader-status", "");
    try {
      const result = await request(endpoint + "/sections/" + section.position);
      if (turn !== requestNumber) return;
      text.textContent = result.text;
      const url = new URL(location.href);
      url.searchParams.set("section", section.position);
      history.replaceState(null, "", url);
      if (moveFocus) $("#reader-section-title").focus({preventScroll: true});
    } catch (error) {
      if (turn !== requestNumber) return;
      text.replaceChildren();
      message("#reader-status", error.message, true);
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "button secondary";
      retry.textContent = "重新加载章节";
      retry.addEventListener("click", () => openSection(index));
      text.append(retry);
    }
  }
  select.addEventListener("change", () => openSection(Number(select.value)));
  previous.addEventListener("click", () => openSection(active - 1, true));
  next.addEventListener("click", () => openSection(active + 1, true));
  const remembered = new URLSearchParams(location.search).get("section");
  openSection(Math.max(0, book.sections.findIndex((section) => String(section.position) === remembered)));
}

async function setupReader() {
  const bookId = location.pathname.split("/").filter(Boolean).at(-1);
  const endpoint = "/api/books/" + encodeURIComponent(bookId);
  try {
    const book = await request(endpoint);
    document.title = book.title + " · 人生图书馆";
    $("#reader-title").textContent = book.title;
    $("#reader-author").textContent = book.creator + " · " + formatLabel(book.format);
    $("#reader-note").href = "/workspace?source_id=" + book.source_id + "#capture";
    $("#reader-download").href = endpoint + "/file?download=true";
    $("#reader-open-pdf").hidden = book.format !== "pdf";
    $("#reader-actions").hidden = false;
    if (book.format === "pdf") {
      $("#reader-open-pdf").href = endpoint + "/file";
      $("#pdf-frame").src = endpoint + "/file";
      $("#pdf-reader").hidden = false;
    } else {
      setupTextReader(endpoint, book);
    }
  } catch (error) {
    $("#reader-title").textContent = "无法打开书籍";
    message("#reader-status", error.message + "。请从书架重新打开，或检查当前账户。", true);
  }
}

if (upload) setupShelf();
if (reader) setupReader();
