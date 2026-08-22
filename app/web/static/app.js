const $ = (s) => document.querySelector(s);
let token = localStorage.getItem("pdc_token") || "";
let user = null;
let currentConv = null;
let streaming = false;
let lastQuestion = "";
let localOnly = localStorage.getItem("pdc_local_only") === "1";
let abortCtrl = null;
let convTitles = {};

/* ---------- 轻量 Markdown 渲染（先转义防 XSS） ---------- */
function esc(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function inline(s) {
  let o = esc(s);
  o = o.replace(/`([^`]+)`/g, "<code>$1</code>");
  o = o.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  return o;
}
function renderMarkdown(src) {
  const lines = String(src || "").split("\n");
  let html = "", inCode = false, inList = false, buf = [];
  const closeList = () => { if (inList) { html += "</ul>"; inList = false; } };
  for (const raw of lines) {
    if (raw.trim().startsWith("```")) {
      closeList();
      if (inCode) { html += "</code></pre>"; inCode = false; }
      else { inCode = true; html += "<pre><code>"; }
      continue;
    }
    if (inCode) { buf.push(esc(raw)); continue; }
    const t = raw.trim();
    if (t === "") { closeList(); html += "<br>"; continue; }
    const h = t.match(/^(#{1,3})\s+(.*)$/);
    if (h) { closeList(); const lvl = h[1].length; html += `<h${lvl}>${inline(h[2])}</h${lvl}>`; continue; }
    const li = t.match(/^[-*]\s+(.*)$/);
    if (li) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${inline(li[1])}</li>`; continue; }
    closeList();
    html += `<p>${inline(t)}</p>`;
  }
  closeList();
  if (inCode) { html += "</code></pre>" + buf.join("\n"); }
  return html;
}

/* ---------- API ---------- */
async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  if (token) headers["Authorization"] = "Bearer " + token;
  const res = await fetch(path, { ...opts, headers });
  if (res.status === 401) { logout(); throw new Error("登录已失效"); }
  if (!res.ok) {
    let msg = "请求失败";
    try { const j = await res.json(); msg = j?.error?.message || msg; } catch (e) {}
    throw new Error(msg);
  }
  return res;
}

/* ---------- 登录 ---------- */
function renderAuthForm(mode) {
  const form = $("#auth-form");
  if (mode === "login") {
    form.innerHTML = `<input id="a-user" placeholder="用户名"><input id="a-pass" type="password" placeholder="密码"><button class="btn accent" style="width:100%;margin-top:6px" id="a-submit">登录</button>`;
  } else {
    form.innerHTML = `<input id="a-user" placeholder="用户名"><input id="a-pass" type="password" placeholder="密码（至少6位）"><button class="btn accent" style="width:100%;margin-top:6px" id="a-submit">注册</button>`;
  }
  $("#a-submit").onclick = () => doAuth(mode);
}
function showAuth() { $("#auth-view").classList.remove("hidden"); $("#app-view").classList.add("hidden"); }
function showApp() {
  $("#auth-view").classList.add("hidden"); $("#app-view").classList.remove("hidden");
  $("#whoami").textContent = user.username + (user.role === "admin" ? "（管理员）" : "");
  $("#local-only").checked = localOnly;
  if (user.role === "admin") $("#btn-kb").classList.remove("hidden");
  (async () => {
    const list = await loadConversations();
    if (list && list.length) loadConv(list[0].id);
    else showWelcome();
  })();
  setStatus("状态：准备就绪");
}
async function doAuth(mode) {
  const username = $("#a-user").value.trim(), password = $("#a-pass").value;
  const msg = $("#auth-msg"); msg.textContent = "";
  try {
    const res = await api("/api/auth/" + mode, { method: "POST", body: JSON.stringify({ username, password }) });
    if (mode === "login") {
      const data = await res.json();
      token = data.access_token; localStorage.setItem("pdc_token", token);
      user = await (await api("/api/auth/me")).json();
      showApp();
    } else {
      msg.textContent = "注册成功，请登录"; msg.style.color = "#4ade80";
      renderAuthForm("login"); $("#tab-login").classList.add("active"); $("#tab-register").classList.remove("active");
    }
  } catch (e) { msg.textContent = e.message; }
}
function logout() { token = ""; localStorage.removeItem("pdc_token"); user = null; currentConv = null; showAuth(); }
$("#tab-login").onclick = () => { renderAuthForm("login"); $("#tab-login").classList.add("active"); $("#tab-register").classList.remove("active"); };
$("#tab-register").onclick = () => { renderAuthForm("register"); $("#tab-register").classList.add("active"); $("#tab-login").classList.remove("active"); };
$("#btn-logout").onclick = logout;

/* ---------- 消息 ---------- */
function copyText(text) {
  if (navigator.clipboard) { navigator.clipboard.writeText(text); return true; }
  const ta = document.createElement("textarea");
  ta.value = text; document.body.appendChild(ta); ta.select();
  try { document.execCommand("copy"); } catch (e) {}
  document.body.removeChild(ta);
  return true;
}
function addMsg(role, text, who, opts = {}) {
  const row = document.createElement("div");
  row.className = "msg-row " + (role === "user" ? "user" : "assistant");
  const whoEl = document.createElement("div");
  whoEl.className = "who";
  whoEl.textContent = who || (role === "user" ? "你" : "助手");
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (role === "assistant") {
    bubble.innerHTML = renderMarkdown(text);
    const btn = document.createElement("button");
    btn.className = "mini-btn"; btn.textContent = "复制";
    btn.onclick = () => { copyText(text); btn.textContent = "已复制"; setTimeout(() => (btn.textContent = "复制"), 1200); };
    whoEl.appendChild(btn);
  } else {
    bubble.textContent = text;
  }
  if (opts.retry) {
    const rb = document.createElement("button");
    rb.className = "mini-btn"; rb.textContent = "重试";
    rb.onclick = () => { $("#input").value = lastQuestion; send(); };
    whoEl.appendChild(rb);
  }
  row.appendChild(whoEl);
  row.appendChild(bubble);
  $("#messages").appendChild(row);
  $("#messages").scrollTop = $("#messages").scrollHeight;
  return { row, bubble };
}
function setStatus(text) { $("#status").textContent = text; }

/* ---------- 来源卡片 ---------- */
function renderSources(row, sources) {
  if (!row || !sources || !sources.length) return;
  const list = document.createElement("div");
  list.className = "src-list";
  for (const s of sources) {
    const card = document.createElement("div");
    card.className = "src-card";
    const head = document.createElement("div");
    head.className = "src-head";
    const tag = document.createElement("span");
    tag.className = "src-tag";
    tag.textContent = s.label || "资料";
    const file = document.createElement("span");
    file.className = "src-file";
    file.textContent = s.file || "";
    head.appendChild(tag); head.appendChild(file);
    const snip = document.createElement("div");
    snip.className = "src-snippet";
    snip.textContent = s.snippet || "";
    const full = document.createElement("div");
    full.className = "src-full hidden";
    full.textContent = s.full || "";
    card.appendChild(head); card.appendChild(snip); card.appendChild(full);
    card.onclick = () => {
      const isOpen = !full.classList.contains("hidden");
      if (isOpen) { full.classList.add("hidden"); card.classList.remove("open"); }
      else { full.classList.remove("hidden"); card.classList.add("open"); }
    };
    list.appendChild(card);
  }
  row.appendChild(list);
}

/* ---------- 追问建议 ---------- */
const SUGGEST_POOL = [
  "什么是黑暗森林法则？", "面壁计划是什么？", "三体的作者是谁？",
  "三体系列有几部？", "智子是什么？", "水滴是什么？",
  "新员工如何快速了解三体？", "有没有三体读后感？",
];
function addSuggestions(row, question) {
  if (!row) return;
  const picks = SUGGEST_POOL.filter((q) => q !== question).slice(0, 2);
  if (!picks.length) return;
  const wrap = document.createElement("div");
  wrap.className = "suggest";
  const label = document.createElement("span");
  label.className = "suggest-label"; label.textContent = "猜你想问：";
  wrap.appendChild(label);
  for (const q of picks) {
    const b = document.createElement("button");
    b.className = "chip"; b.textContent = q;
    b.onclick = () => { $("#input").value = q; send(); };
    wrap.appendChild(b);
  }
  row.appendChild(wrap);
}

/* ---------- 空状态引导 ---------- */
function showWelcome() {
  if ($("#messages").children.length) return;
  const w = document.createElement("div");
  w.id = "welcome";
  w.className = "welcome";
  const h = document.createElement("h3");
  h.textContent = "👋 欢迎使用 PDC 智能中枢";
  const p = document.createElement("p");
  p.textContent = "问任何关于《三体》（内部资料）或通用知识的问题，也可以直接点下面的示例：";
  const chipsWrap = document.createElement("div");
  chipsWrap.className = "chips";
  for (const q of QUICK) {
    const b = document.createElement("button");
    b.className = "chip"; b.textContent = q;
    b.onclick = () => { $("#input").value = q; send(); };
    chipsWrap.appendChild(b);
  }
  w.appendChild(h); w.appendChild(p); w.appendChild(chipsWrap);
  $("#messages").appendChild(w);
}
function hideWelcome() { const w = $("#welcome"); if (w) w.remove(); }

/* ---------- 会话 ---------- */
async function loadConversations() {
  try {
    const res = await api("/api/conversations");
    const list = await res.json();
    convTitles = {};
    const ul = $("#conv-list"); ul.innerHTML = "";
    for (const c of list) {
      convTitles[c.id] = c.title;
      const li = document.createElement("li");
      li.textContent = c.title;
      li.dataset.id = c.id;
      if (String(currentConv) === String(c.id)) li.classList.add("active");
      const del = document.createElement("button"); del.className = "del"; del.textContent = "✕";
      del.onclick = async (e) => {
        e.stopPropagation();
        try { await api("/api/conversations/" + c.id, { method: "DELETE" }); if (String(currentConv) === String(c.id)) newConversation(); loadConversations(); } catch (err) { alert(err.message); }
      };
      li.appendChild(del);
      li.onclick = () => loadConv(c.id);
      ul.appendChild(li);
    }
    return list;
  } catch (e) { setStatus("加载会话失败：" + e.message); return []; }
}
function highlightConv(id) {
  [...document.querySelectorAll("#conv-list li")].forEach((li) => li.classList.toggle("active", String(li.dataset.id) === String(id)));
}
async function loadConv(id) {
  currentConv = id;
  $("#messages").innerHTML = "";
  try {
    const res = await api("/api/conversations/" + id);
    const msgs = await res.json();
    for (const m of msgs) {
      if (m.role === "user") addMsg("user", m.content, "你");
      else addMsg("assistant", m.content, "助手（" + m.source + "）");
    }
    $("#conv-title").textContent = convTitles[id] || ("会话 #" + id);
  } catch (e) { setStatus(e.message); }
  highlightConv(id);
  if (!$("#messages").children.length) showWelcome();
}
function newConversation() {
  currentConv = null;
  $("#messages").innerHTML = "";
  $("#conv-title").textContent = "新对话";
  highlightConv(null);
  showWelcome();
  $("#input").focus();
}
$("#btn-new").onclick = newConversation;

/* ---------- 输入框 ---------- */
function autoGrow() {
  const el = $("#input");
  el.style.height = "auto";
  el.style.height = Math.min(el.scrollHeight, 160) + "px";
}

/* ---------- 聊天（SSE） ---------- */
async function send() {
  const input = $("#input");
  const question = input.value.trim();
  if (!question || streaming) return;
  streaming = true; lastQuestion = question;
  input.value = ""; autoGrow();
  $("#btn-send").disabled = true; $("#btn-stop").classList.remove("hidden");
  hideWelcome();
  addMsg("user", question, "你");
  let box = null, row = null, buf = "";
  abortCtrl = new AbortController();
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + token },
      body: JSON.stringify({ question, conversation_id: currentConv, prefer_local_only: localOnly }),
      signal: abortCtrl.signal,
    });
    if (!res.ok) { const j = await res.json().catch(() => ({})); throw new Error(j?.error?.message || "请求失败"); }
    const reader = res.body.getReader(), decoder = new TextDecoder();
    let raw = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      raw += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = raw.indexOf("\n\n")) >= 0) {
        const chunk = raw.slice(0, idx); raw = raw.slice(idx + 2);
        if (!chunk.startsWith("data: ")) continue;
        const evt = JSON.parse(chunk.slice(6));
        if (evt.type === "conv") {
          currentConv = evt.id;
          convTitles[evt.id] = evt.title || "新对话";
          $("#conv-title").textContent = convTitles[evt.id];
          highlightConv(evt.id);
        } else if (evt.type === "status") {
          setStatus("状态：" + evt.text);
        } else if (evt.type === "delta") {
          if (!box) { const r = addMsg("assistant", "", "助手"); box = r.bubble; row = r.row; }
          buf += evt.text;
          box.innerHTML = renderMarkdown(buf);
          $("#messages").scrollTop = $("#messages").scrollHeight;
        } else if (evt.type === "done") {
          const sources = evt.sources || [];
          if (box) {
            box.innerHTML = renderMarkdown(evt.answer || buf);
            row = box.closest(".msg-row");
          } else {
            const r = addMsg("assistant", evt.answer, "助手（" + evt.source + "）");
            row = r.row;
          }
          renderSources(row, sources);
          addSuggestions(row, question);
          setStatus("状态：已返回（来源：" + evt.source + "）");
        }
      }
    }
  } catch (e) {
    if (e && e.name === "AbortError") {
      setStatus("状态：已停止生成");
    } else {
      const r = addMsg("assistant", "出错：" + e.message, "助手（错误）", { retry: true });
      row = r.row;
      setStatus("状态：出错，可点重试");
    }
  }
  streaming = false;
  $("#btn-send").disabled = false;
  $("#btn-stop").classList.add("hidden");
  abortCtrl = null;
  loadConversations();
}
$("#btn-send").onclick = send;
$("#btn-stop").onclick = () => { if (abortCtrl) abortCtrl.abort(); };
$("#local-only").onchange = () => {
  localOnly = $("#local-only").checked;
  localStorage.setItem("pdc_local_only", localOnly ? "1" : "0");
};
$("#input").addEventListener("input", autoGrow);
$("#input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
});

/* ---------- 快捷提问 ---------- */
const QUICK = ["新员工如何快速了解三体？", "三体的核心概念有哪些？", "三体的作者是谁？", "什么是黑暗森林法则？"];
function buildChips() {
  const wrap = $("#chips"); wrap.innerHTML = "";
  for (const q of QUICK) {
    const b = document.createElement("button");
    b.className = "chip"; b.textContent = q;
    b.onclick = () => { $("#input").value = q; send(); };
    wrap.appendChild(b);
  }
}

/* ---------- 知识库（admin） ---------- */
async function loadKb() {
  try {
    const res = await api("/api/kb");
    const list = await res.json();
    const ul = $("#kb-list"); ul.innerHTML = "";
    for (const k of list) {
      const li = document.createElement("li");
      li.innerHTML = `<span>${k.source}（${k.count} 段）</span><button class="del">删除</button>`;
      li.querySelector(".del").onclick = async () => {
        if (!confirm("删除「" + k.source + "」？文件将移入 data/_trash/")) return;
        try { await api("/api/kb/" + encodeURIComponent(k.source), { method: "DELETE" }); loadKb(); } catch (e) { alert(e.message); }
      };
      ul.appendChild(li);
    }
  } catch (e) { setStatus(e.message); }
}
$("#btn-kb").onclick = () => { $("#kb-modal").classList.remove("hidden"); loadKb(); };
$("#kb-close").onclick = () => $("#kb-modal").classList.add("hidden");
$("#kb-rebuild").onclick = async () => {
  if (!confirm("将清空现有知识库并按 data/ 重新构建，确定？")) return;
  try { await api("/api/kb/rebuild", { method: "POST" }); loadKb(); alert("重建完成"); } catch (e) { alert(e.message); }
};
$("#kb-import").onclick = () => $("#kb-file").click();
$("#kb-file").onchange = async (e) => {
  const file = e.target.files[0]; if (!file) return;
  const fd = new FormData(); fd.append("file", file);
  try {
    const res = await api("/api/kb/import", { method: "POST", body: fd });
    const data = await res.json();
    alert("导入完成：" + data.imported + " 个文件");
    loadKb();
  } catch (err) { alert(err.message); }
  e.target.value = "";
};

/* ---------- 启动 ---------- */
(async () => {
  buildChips();
  if (token) {
    try { user = await (await api("/api/auth/me")).json(); showApp(); return; } catch (e) {}
  }
  showAuth();
})();