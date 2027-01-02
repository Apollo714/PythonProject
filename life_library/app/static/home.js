const ribbon = document.querySelector("#home-cover-ribbon");
const wall = document.querySelector("#home-cover-wall");

const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

function pickAcross(books, count) {
  if (!books.length) return [];
  const picked = [];
  for (let index = 0; index < count; index += 1) {
    const position = Math.min(
      books.length - 1,
      Math.round(index * (books.length - 1) / Math.max(1, count - 1)),
    );
    picked.push(books[position]);
  }
  return [...new Map(picked.map((book) => [book.id, book])).values()];
}

function renderRibbon(books) {
  const picks = pickAcross(books, compactWall() ? 8 : 12);
  ribbon.innerHTML = picks.map((book, index) => {
    const width = 45 + ((index * 13) % 23);
    const height = 248 + ((index * 17) % 58);
    const tilt = ((index % 5) - 2) * .28;
    return `<a class="cover-spine" href="/recommendations" title="${escapeHtml(book.title)}"
      style="--spine-width:${width}px;--spine-height:${height}px;--spine-height-mobile:${Math.round(height * .82)}px;--spine-tilt:${tilt}deg;--i:${index}">
      ${book.edition?.cover_url ? `<img src="${escapeHtml(book.edition.cover_url)}" alt="《${escapeHtml(book.title)}》封面" decoding="async">` : ""}
      <span>${escapeHtml(book.title)}</span>
    </a>`;
  }).join("");
}

function renderWall(books) {
  const picks = pickAcross(books, compactWall() ? 8 : 12);
  wall.innerHTML = picks.map((book) => `<a class="cover-wall-item" href="/recommendations">
    ${book.edition?.cover_url ? '<img src="' + escapeHtml(book.edition.cover_url) + '" alt="《' + escapeHtml(book.title) + '》封面" loading="lazy" decoding="async">' : ""}
    <strong>${escapeHtml(book.title)}</strong>
    <small>${escapeHtml(book.author)} · ${escapeHtml(book.category_label || "")}</small>
  </a>`).join("");
}

function compactWall() {
  return window.matchMedia("(max-width: 700px)").matches;
}

function renderFallback() {
  ribbon.innerHTML = Array.from({ length: 10 }, (_, index) => `<span class="cover-spine"
    style="--spine-width:${48 + (index % 3) * 8}px;--spine-height-mobile:228px;--i:${index}">
    <span>${["阅", "读", "札", "记", "书", "目", "档", "案", "页", "边"][index]}</span>
  </span>`).join("");
  wall.innerHTML = '<div class="book-state"><strong>书架暂时没有打开</strong><p>请确认本地服务正在运行。</p></div>';
}

async function initialize() {
  if (!ribbon || !wall) return;
  try {
    const response = await fetch("/api/recommendations", {signal: AbortSignal.timeout?.(12000)});
    if (!response.ok) throw new Error("recommendations unavailable");
    const books = await response.json();
    renderRibbon(Array.isArray(books) ? books : []);
    renderWall(Array.isArray(books) ? books : []);
  } catch {
    renderFallback();
  }
}

initialize();
