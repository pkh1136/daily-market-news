/* 데일리 마켓뉴스 — 섹션 링크 복사, 검색. 의존성 없음. */
(function () {
  "use strict";

  // 🔗 이 섹션 링크: 앵커로 이동하면서 전체 주소를 클립보드에 복사
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a.permalink");
    if (!a) return;
    var url = location.href.split("#")[0] + a.getAttribute("href");
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(url).then(function () {
        a.classList.add("copied");
        setTimeout(function () { a.classList.remove("copied"); }, 1800);
      }, function () {});
    }
  });

  // ← / → : 이전 호 / 다음 호 (입력 중이거나 보조키를 누른 경우는 무시)
  document.addEventListener("keydown", function (e) {
    if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    var t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    var rel = e.key === "ArrowLeft" ? "prev" : e.key === "ArrowRight" ? "next" : null;
    if (!rel) return;
    var link = document.querySelector('a.pn[rel="' + rel + '"]');
    if (link) { e.preventDefault(); location.href = link.href; }
  });

  // ---------- 검색 ----------
  var input = document.getElementById("q");
  var results = document.getElementById("results");
  if (!input || !results) return;
  var status = document.getElementById("status");
  var catSel = document.getElementById("cat");
  var root = document.documentElement.getAttribute("data-root") || "";
  var data = [];
  var LIMIT = 200;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function safeHttp(u) {
    return /^https?:\/\//i.test(u) ? u : null;
  }
  function highlight(parent, text, terms) {
    var lower = text.toLowerCase();
    var marks = [];
    terms.forEach(function (t) {
      var from = 0, i;
      while (t && (i = lower.indexOf(t, from)) !== -1) { marks.push([i, i + t.length]); from = i + t.length; }
    });
    marks.sort(function (a, b) { return a[0] - b[0]; });
    var pos = 0;
    marks.forEach(function (m) {
      if (m[0] < pos) return;
      parent.appendChild(document.createTextNode(text.slice(pos, m[0])));
      parent.appendChild(el("mark", null, text.slice(m[0], m[1])));
      pos = m[1];
    });
    parent.appendChild(document.createTextNode(text.slice(pos)));
  }
  function fmtDate(d) { var p = d.split("-"); return p[0] + "." + p[1] + "." + p[2]; }

  function run() {
    var q = input.value.trim().toLowerCase();
    var cat = catSel ? catSel.value : "";
    var terms = q.split(/\s+/).filter(Boolean);
    results.textContent = "";
    if (!terms.length && !cat) {
      status.textContent = "기사 " + data.length + "건에서 제목을 검색합니다.";
      return;
    }
    var hits = data.filter(function (r) {
      if (cat && r.c !== cat) return false;
      var t = r.t.toLowerCase();
      return terms.every(function (w) { return t.indexOf(w) !== -1; });
    });
    status.textContent = hits.length
      ? hits.length + "건" + (hits.length > LIMIT ? " 중 최근 " + LIMIT + "건을 보여 줍니다." : "을 찾았습니다.")
      : "일치하는 제목이 없습니다.";
    var frag = document.createDocumentFragment();
    hits.slice(0, LIMIT).forEach(function (r) {
      var li = el("li");
      var href = safeHttp(r.u);
      var a = el(href ? "a" : "span", "r-title");
      if (href) { a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; }
      highlight(a, r.t, terms);
      li.appendChild(a);
      var meta = el("span", "r-meta", r.s + " · " + r.c + " · ");
      var issue = el("a", null, fmtDate(r.d) + " 호");
      issue.href = root + r.p + "#cat-" + encodeURIComponent(r.c);
      meta.appendChild(issue);
      li.appendChild(meta);
      frag.appendChild(li);
    });
    results.appendChild(frag);
  }

  function syncUrl() {
    var p = new URLSearchParams();
    if (input.value.trim()) p.set("q", input.value.trim());
    if (catSel && catSel.value) p.set("cat", catSel.value);
    var s = p.toString();
    history.replaceState(null, "", location.pathname + (s ? "?" + s : ""));
  }

  var timer;
  input.addEventListener("input", function () {
    clearTimeout(timer);
    timer = setTimeout(function () { run(); syncUrl(); }, 120);
  });
  if (catSel) catSel.addEventListener("change", function () { run(); syncUrl(); });
  input.form.addEventListener("submit", function (e) { e.preventDefault(); run(); syncUrl(); });

  fetch(root + "search.json", { cache: "no-cache" })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(function (json) {
      data = json;
      var cats = [];
      data.forEach(function (r) { if (cats.indexOf(r.c) === -1) cats.push(r.c); });
      cats.forEach(function (c) { catSel.appendChild(new Option(c, c)); });
      var params = new URLSearchParams(location.search);
      input.value = params.get("q") || "";
      if (params.get("cat")) catSel.value = params.get("cat");
      run();
      if (!input.value) input.focus();
    })
    .catch(function () { status.textContent = "검색 데이터를 불러오지 못했습니다."; });
})();
