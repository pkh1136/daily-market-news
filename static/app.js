/* 데일리 마켓뉴스 — 섹션 링크 복사, 검색. 의존성 없음. */
(function () {
  "use strict";

  // 인사말: 그날 호를 그날(KST) 볼 때만 시간대에 맞춰 바꾸고, 지난 호는 날짜만 남긴다.
  function greet() {
    var kst = new Date(Date.now() + 9 * 3600 * 1000); // UTC 필드로 읽으면 KST
    var today = kst.toISOString().slice(0, 10), h = kst.getUTCHours();
    var word = h >= 5 && h < 11 ? ", 좋은 아침입니다"
             : h >= 11 && h < 17 ? ", 좋은 오후입니다" : ", 편안한 저녁 되세요";
    document.querySelectorAll("[data-greet]").forEach(function (el) {
      var w = el.querySelector(".greet-w");
      if (w) w.textContent = el.getAttribute("data-greet") === today ? word : "";
    });
  }
  greet();
  setInterval(greet, 5 * 60 * 1000); // 페이지를 오래 열어 둬도 시간대가 바뀌면 따라간다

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

  // 기사 '링크 복사': 이 페이지의 기사 위치 주소를 복사
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("button.copy-link");
    if (!b) return;
    var url = location.href.split("#")[0] + b.getAttribute("data-href");
    var done = function () {
      var t = b.textContent; b.textContent = "복사됨"; b.classList.add("copied");
      setTimeout(function () { b.textContent = t; b.classList.remove("copied"); }, 1600);
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(url).then(done, function () {});
    else { window.prompt("이 주소를 복사하세요", url); }
  });

  // 토픽 칩: 누르면 그 토픽 기사만 보기 (다시 누르거나 '전체 기사 보기'로 해제)
  var topicsNav = document.getElementById("topics");
  if (topicsNav) {
    var clearBtn = topicsNav.querySelector(".topic-clear");
    var setTopic = function (key) {
      var on = !!key;
      document.body.classList.toggle("is-filtered", on);
      [].forEach.call(document.querySelectorAll("article.st"), function (a) {
        var keys = (a.getAttribute("data-topics") || "").split(" ");
        a.classList.toggle("match", on && keys.indexOf(key) !== -1);
      });
      [].forEach.call(document.querySelectorAll("section.sec"), function (s) {
        s.classList.toggle("no-match", on && !s.querySelector("article.st.match"));
      });
      [].forEach.call(topicsNav.querySelectorAll("a.topic"), function (c) {
        var cur = c.getAttribute("data-topic") === key;
        c.classList.toggle("on", cur);
        c.setAttribute("aria-pressed", cur ? "true" : "false");
      });
      clearBtn.hidden = !on;
      topicsNav.setAttribute("data-active", key || "");
    };
    document.addEventListener("click", function (e) {
      var c = e.target.closest && e.target.closest("a.topic, a.rel-link");
      if (c) {
        e.preventDefault();
        var key = c.getAttribute("data-topic");
        setTopic(topicsNav.getAttribute("data-active") === key && c.classList.contains("topic") ? "" : key);
        topicsNav.scrollIntoView({ block: "start" });
        return;
      }
      if (e.target === clearBtn) setTopic("");
    });
  }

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
  var srcSel = document.getElementById("src");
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
    var src = srcSel ? srcSel.value : "";
    var terms = q.split(/\s+/).filter(Boolean);
    results.textContent = "";
    if (!terms.length && !cat && !src) {
      status.textContent = "기사 " + data.length + "건에서 제목을 검색합니다.";
      return;
    }
    var hits = data.filter(function (r) {
      if (cat && r.c !== cat) return false;
      if (src && r.s !== src) return false;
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
      var meta = el("span", "r-meta", r.s + " · " + r.c + (r.tm ? " · " + r.tm : "") + " · ");
      var issue = el("a", null, fmtDate(r.d) + " 호에서 보기");
      issue.href = root + r.p + (r.i ? "#art-" + encodeURIComponent(r.i) : "");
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
    if (srcSel && srcSel.value) p.set("src", srcSel.value);
    var s = p.toString();
    history.replaceState(null, "", location.pathname + (s ? "?" + s : ""));
  }

  var timer;
  input.addEventListener("input", function () {
    clearTimeout(timer);
    timer = setTimeout(function () { run(); syncUrl(); }, 120);
  });
  if (catSel) catSel.addEventListener("change", function () { run(); syncUrl(); });
  if (srcSel) srcSel.addEventListener("change", function () { run(); syncUrl(); });
  input.form.addEventListener("submit", function (e) { e.preventDefault(); run(); syncUrl(); });

  fetch(root + "search.json", { cache: "no-cache" })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(function (json) {
      data = json;
      var cats = [];
      data.forEach(function (r) { if (cats.indexOf(r.c) === -1) cats.push(r.c); });
      cats.forEach(function (c) { catSel.appendChild(new Option(c, c)); });
      if (srcSel) {
        var cnt = {};
        data.forEach(function (r) { cnt[r.s] = (cnt[r.s] || 0) + 1; });
        Object.keys(cnt).sort(function (a, b) { return cnt[b] - cnt[a] || a.localeCompare(b); })
          .forEach(function (s) { srcSel.appendChild(new Option(s + " (" + cnt[s] + ")", s)); });
      }
      var params = new URLSearchParams(location.search);
      input.value = params.get("q") || "";
      if (params.get("cat")) catSel.value = params.get("cat");
      if (srcSel && params.get("src")) srcSel.value = params.get("src");
      run();
      if (!input.value) input.focus();
    })
    .catch(function () { status.textContent = "검색 데이터를 불러오지 못했습니다."; });
})();
