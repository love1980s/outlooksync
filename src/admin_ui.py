"""Self-contained local & Tailnet Web Admin UI (zero external CDN assets)."""
from __future__ import annotations

ADMIN_LOGIN_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OutlookSync 管理台登录</title>
<style>
  :root { color-scheme: light dark; --bg:#0f172a; --card:#1e293b; --text:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8; --danger:#f87171; --border:#334155; }
  @media (prefers-color-scheme: light) {
    :root { --bg:#f1f5f9; --card:#ffffff; --text:#0f172a; --muted:#475569; --accent:#0284c7; --danger:#dc2626; --border:#cbd5e1; }
  }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; background:var(--bg); color:var(--text); display:flex; align-items:center; justify-content:center; min-height:100vh; padding:16px; }
  .card { width:100%; max-width:400px; background:var(--card); border:1px solid var(--border); border-radius:12px; padding:24px; box-shadow:0 10px 30px rgba(0,0,0,.18); }
  h1 { margin:0 0 8px; font-size:20px; }
  p { margin:0 0 18px; color:var(--muted); font-size:14px; line-height:1.5; }
  label { display:block; font-size:13px; margin-bottom:6px; color:var(--muted); }
  input { width:100%; box-sizing:border-box; padding:10px 12px; border-radius:8px; border:1px solid var(--border); background:transparent; color:var(--text); font-size:15px; }
  button { width:100%; margin-top:14px; padding:10px 14px; border:0; border-radius:8px; background:var(--accent); color:#fff; font-weight:600; font-size:15px; cursor:pointer; }
  .err { margin-top:12px; color:var(--danger); font-size:13px; min-height:18px; }
</style>
</head>
<body>
<div class="card">
  <h1>OutlookSync 管理台</h1>
  <p>请输入宿主机托盘面板中的管理口令（Admin Passcode），或在本机托盘点击“打开管理页”。</p>
  <form id="loginForm">
    <label for="passcode">管理口令</label>
    <input id="passcode" type="password" autocomplete="current-password" required autofocus>
    <button type="submit">登录</button>
    <div id="err" class="err"></div>
  </form>
</div>
<script>
document.getElementById("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errEl = document.getElementById("err");
  errEl.textContent = "";
  const passcode = document.getElementById("passcode").value;
  try {
    const res = await fetch("/admin/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "OutlookSyncAdmin" },
      body: JSON.stringify({ passcode })
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      errEl.textContent = data.error || ("登录失败 (" + res.status + ")");
      return;
    }
    window.location.href = "/admin";
  } catch (err) {
    errEl.textContent = "网络请求失败: " + err;
  }
});
</script>
</body>
</html>
"""

ADMIN_DASHBOARD_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OutlookSync 管理台</title>
<style>
  :root { color-scheme: light dark; --bg:#0f172a; --card:#1e293b; --card2:#0b1220; --text:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8; --ok:#22c55e; --warn:#f59e0b; --danger:#ef4444; --border:#334155; }
  @media (prefers-color-scheme: light) {
    :root { --bg:#f1f5f9; --card:#ffffff; --card2:#f8fafc; --text:#0f172a; --muted:#475569; --accent:#0284c7; --ok:#16a34a; --warn:#d97706; --danger:#dc2626; --border:#cbd5e1; }
  }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; background:var(--bg); color:var(--text); font-size:14px; }
  header { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; padding:14px 20px; background:var(--card); border-bottom:1px solid var(--border); }
  .title { font-size:18px; font-weight:700; display:flex; align-items:center; gap:10px; }
  .pill { font-size:12px; padding:2px 8px; border-radius:999px; border:1px solid var(--border); color:var(--muted); }
  .actions { display:flex; gap:8px; align-items:center; }
  button, select, input { font:inherit; }
  .btn { padding:7px 12px; border-radius:8px; border:1px solid var(--border); background:var(--card2); color:var(--text); cursor:pointer; }
  .btn.primary { background:var(--accent); color:#fff; border-color:transparent; font-weight:600; }
  .btn.danger { background:var(--danger); color:#fff; border-color:transparent; }
  .btn.ok { background:var(--ok); color:#fff; border-color:transparent; }
  .btn:disabled { opacity:.5; cursor:not-allowed; }
  nav { display:flex; gap:6px; padding:12px 20px 0; border-bottom:1px solid var(--border); background:var(--card); }
  nav button { padding:10px 14px; border:0; background:transparent; color:var(--muted); cursor:pointer; border-bottom:2px solid transparent; font-weight:600; }
  nav button.active { color:var(--accent); border-bottom-color:var(--accent); }
  main { max-width:1200px; margin:0 auto; padding:18px 20px 48px; }
  .panel { display:none; }
  .panel.active { display:block; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; margin-bottom:16px; }
  .card h2 { margin:0 0 12px; font-size:16px; }
  .row { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-bottom:10px; }
  input[type=text], input[type=url], select { padding:7px 10px; border-radius:8px; border:1px solid var(--border); background:var(--card2); color:var(--text); }
  input.wide { min-width:300px; flex:1; }
  .table-wrap { overflow-x:auto; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { text-align:left; padding:9px 10px; border-bottom:1px solid var(--border); vertical-align:top; }
  th { color:var(--muted); font-weight:600; white-space:nowrap; }
  .badge { display:inline-block; padding:2px 7px; border-radius:6px; font-size:12px; font-weight:600; }
  .badge.read { background:rgba(56,189,248,.16); color:var(--accent); }
  .badge.write { background:rgba(245,158,11,.18); color:var(--warn); }
  .badge.active, .badge.ok, .badge.completed { background:rgba(34,197,94,.16); color:var(--ok); }
  .badge.revoked, .badge.error, .badge.failed, .badge.rejected { background:rgba(239,68,68,.16); color:var(--danger); }
  .badge.pending, .badge.partial, .badge.undone { background:rgba(245,158,11,.16); color:var(--warn); }
  .muted { color:var(--muted); font-size:12px; }
  pre { margin:6px 0 0; padding:10px; border-radius:8px; background:var(--card2); border:1px solid var(--border); overflow-x:auto; font-size:12px; white-space:pre-wrap; word-break:break-all; }
  .batch-card { border:1px solid var(--border); border-radius:8px; padding:12px; margin-bottom:10px; background:var(--card2); }
  .modal-backdrop { position:fixed; inset:0; background:rgba(0,0,0,.55); display:none; align-items:center; justify-content:center; padding:16px; z-index:50; }
  .modal-backdrop.open { display:flex; }
  .modal { width:100%; max-width:680px; max-height:90vh; overflow-y:auto; background:var(--card); border:1px solid var(--border); border-radius:12px; padding:20px; }
  .toast { position:fixed; bottom:18px; right:18px; background:var(--card); border:1px solid var(--accent); padding:10px 14px; border-radius:8px; display:none; z-index:60; }
</style>
</head>
<body>
<header>
  <div class="title">
    <span>OutlookSync 管理台</span>
    <span id="hdrVersion" class="pill">-</span>
    <span id="hdrPort" class="pill">-</span>
  </div>
  <div class="actions">
    <button class="btn" id="btnRefresh">刷新</button>
    <button class="btn" id="btnLogout">退出登录</button>
  </div>
</header>
<nav>
  <button class="active" data-tab="agents">授权 Agent 管理</button>
  <button data-tab="logs">读写访问日志</button>
  <button data-tab="approvals">邮件审批与撤销 <span id="pendingBadge" class="pill">0</span></button>
</nav>
<main>
  <section id="tab-agents" class="panel active">
    <div class="card">
      <h2>服务地址与 Tailscale 接入</h2>
      <div class="row">
        <span class="muted">本机监听：</span><code id="localUrlText">http://127.0.0.1:-</code>
        <span class="muted" id="tailnetHint"></span>
      </div>
      <div class="row">
        <input id="remoteBaseUrl" class="wide" type="url" placeholder="例如 https://your-windows-host.tailnet.ts.net">
        <button class="btn primary" id="btnSaveRemoteUrl">保存远端 HTTPS 地址</button>
      </div>
      <div class="muted">配置后，新增 Agent 时会自动生成可直接粘贴到各设备的 MCP JSON / TOML 和 CLI 配置命令。</div>
    </div>

    <div class="card">
      <h2>新增授权 Agent</h2>
      <div class="row">
        <input id="newAgentName" type="text" placeholder="例如 my-laptop-codex 或 macbook-antigravity" style="min-width:260px;">
        <select id="newAgentLocation">
          <option value="remote">远端设备 (remote)</option>
          <option value="local">本机独立 (local)</option>
        </select>
        <button class="btn primary" id="btnCreateAgent">生成授权 Token</button>
      </div>
    </div>

    <div class="card">
      <h2>已授权 Agent 列表</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>名称</th>
              <th>位置</th>
              <th>Token 前缀</th>
              <th>状态</th>
              <th>读 / 写次数</th>
              <th>最近使用</th>
              <th>最近 IP</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody id="agentsBody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <section id="tab-logs" class="panel">
    <div class="card">
      <h2>读写访问审计日志</h2>
      <div class="row">
        <select id="filterAgent"><option value="">全部 Agent</option></select>
        <select id="filterKind">
          <option value="">全部类型</option>
          <option value="read">只读 (read)</option>
          <option value="write">写入计划 (write)</option>
        </select>
        <select id="filterStatus">
          <option value="">全部状态</option>
          <option value="ok">成功</option>
          <option value="error">失败</option>
        </select>
        <button class="btn primary" id="btnApplyLogFilter">查询</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>Agent</th>
              <th>传输</th>
              <th>读写</th>
              <th>方法</th>
              <th>参数摘要</th>
              <th>耗时</th>
              <th>IP</th>
              <th>状态 / 错误</th>
            </tr>
          </thead>
          <tbody id="logsBody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <section id="tab-approvals" class="panel">
    <div class="card">
      <h2>待审批批次</h2>
      <div id="pendingContainer"></div>
    </div>
    <div class="card">
      <h2>近期批次记录（支持撤销）</h2>
      <div id="historyContainer"></div>
    </div>
  </section>
</main>

<div id="tokenModal" class="modal-backdrop">
  <div class="modal">
    <h2>Agent 授权已生成（明文 Token 仅展示一次）</h2>
    <p class="muted">请立即复制保存，关闭窗口后服务端不再保留明文 Token。</p>
    <div class="row">
      <strong id="modalAgentName"></strong>
      <button class="btn" id="btnCopyToken">复制 Token</button>
    </div>
    <pre id="modalToken"></pre>
    <h3 style="margin:14px 0 4px;font-size:14px;">1. 远程 MCP JSON（Antigravity / Cursor / Claude Code）</h3>
    <button class="btn" data-copy-target="snippetJson">复制 JSON</button>
    <pre id="snippetJson"></pre>
    <h3 style="margin:14px 0 4px;font-size:14px;">2. 远程 MCP TOML（Codex）</h3>
    <button class="btn" data-copy-target="snippetToml">复制 TOML</button>
    <pre id="snippetToml"></pre>
    <h3 style="margin:14px 0 4px;font-size:14px;">3. 远程 CLI 配置（Skill 兜底脚本）</h3>
    <button class="btn" data-copy-target="snippetCli">复制 CLI 命令</button>
    <pre id="snippetCli"></pre>
    <div class="row" style="justify-content:flex-end;margin-top:14px;">
      <button class="btn primary" id="btnCloseModal">我已保存，关闭</button>
    </div>
  </div>
</div>
<div id="toast" class="toast"></div>

<script>
let currentOverview = {};
let activeTab = "agents";

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.display = "block";
  setTimeout(() => { el.style.display = "none"; }, 2600);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (options.method && options.method !== "GET") {
    headers["X-Requested-With"] = "OutlookSyncAdmin";
    if (!headers["Content-Type"]) headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, Object.assign({}, options, { headers }));
  if (res.status === 401) {
    window.location.href = "/admin";
    throw new Error("未登录或会话已过期");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || ("请求失败: " + res.status));
  return data;
}

async function loadOverview() {
  const ov = await api("/admin/api/overview");
  currentOverview = ov;
  document.getElementById("hdrVersion").textContent = "v" + ov.app_version;
  document.getElementById("hdrPort").textContent = "127.0.0.1:" + ov.port;
  document.getElementById("localUrlText").textContent = "http://127.0.0.1:" + ov.port;
  document.getElementById("remoteBaseUrl").value = ov.remote_base_url || "";
  document.getElementById("pendingBadge").textContent = String(ov.pending_count || 0);
  const hint = ov.remote_base_url ? (" · 远端 MCP: " + ov.remote_base_url.replace(/\\/$/, "") + "/mcp") : "";
  document.getElementById("tailnetHint").textContent = hint;
}

async function loadAgents() {
  const data = await api("/admin/api/agents");
  const tbody = document.getElementById("agentsBody");
  tbody.textContent = "";
  const filterSelect = document.getElementById("filterAgent");
  const selectedFilter = filterSelect.value;
  filterSelect.textContent = "";
  filterSelect.appendChild(el("option", "", "全部 Agent")).value = "";

  for (const agent of data.agents || []) {
    const opt = el("option", "", agent.name);
    opt.value = agent.agent_id;
    filterSelect.appendChild(opt);

    const tr = document.createElement("tr");
    tr.appendChild(el("td", "", agent.name));
    tr.appendChild(el("td", "", agent.location === "local" ? "本机" : "远端"));
    tr.appendChild(el("td", "", agent.token_prefix || "—"));
    const stTd = document.createElement("td");
    stTd.appendChild(el("span", "badge " + agent.status, agent.status === "active" ? "启用" : "已吊销"));
    tr.appendChild(stTd);
    tr.appendChild(el("td", "", String(agent.read_count || 0) + " / " + String(agent.write_count || 0)));
    tr.appendChild(el("td", "", fmtTime(agent.last_used_at)));
    tr.appendChild(el("td", "", agent.last_client_ip || "—"));
    const opTd = document.createElement("td");
    if (agent.builtin) {
      opTd.appendChild(el("span", "muted", "内置本机默认"));
    } else if (agent.status === "active") {
      const btn = el("button", "btn danger", "吊销");
      btn.addEventListener("click", async () => {
        if (!confirm("确认吊销 Agent “" + agent.name + "”？吊销后其 Token 立即失效。")) return;
        await api("/admin/api/agents/" + encodeURIComponent(agent.agent_id) + "/revoke", { method: "POST", body: "{}" });
        showToast("已吊销 " + agent.name);
        await refreshAll();
      });
      opTd.appendChild(btn);
    } else {
      opTd.appendChild(el("span", "muted", fmtTime(agent.revoked_at)));
    }
    tr.appendChild(opTd);
    tbody.appendChild(tr);
  }
  filterSelect.value = selectedFilter;
}

async function loadLogs() {
  const q = new URLSearchParams({ limit: "150" });
  const a = document.getElementById("filterAgent").value;
  const k = document.getElementById("filterKind").value;
  const s = document.getElementById("filterStatus").value;
  if (a) q.set("agent_id", a);
  if (k) q.set("access_kind", k);
  if (s) q.set("status", s);
  const data = await api("/admin/api/logs?" + q.toString());
  const tbody = document.getElementById("logsBody");
  tbody.textContent = "";
  for (const row of data.logs || []) {
    const tr = document.createElement("tr");
    tr.appendChild(el("td", "", fmtTime(row.created_at)));
    tr.appendChild(el("td", "", row.agent_name));
    tr.appendChild(el("td", "", row.transport));
    const kindTd = document.createElement("td");
    kindTd.appendChild(el("span", "badge " + row.access_kind, row.access_kind === "write" ? "写" : "读"));
    tr.appendChild(kindTd);
    tr.appendChild(el("td", "", row.method));
    tr.appendChild(el("td", "", row.summary || "—"));
    tr.appendChild(el("td", "", String(row.duration_ms || 0) + " ms"));
    tr.appendChild(el("td", "", row.client_ip || "—"));
    const resTd = document.createElement("td");
    resTd.appendChild(el("span", "badge " + row.status, row.status === "ok" ? "成功" : "失败"));
    if (row.error) {
      resTd.appendChild(el("div", "muted", row.error));
    }
    tr.appendChild(resTd);
    tbody.appendChild(tr);
  }
}

function renderActionLine(action) {
  const line = el("div", "", "");
  line.style.marginTop = "4px";
  let text = "[" + action.type + "] ";
  if (action.target_preview && action.target_preview.subject) {
    text += "《" + action.target_preview.subject + "》";
    if (action.target_preview.sender) text += " (" + action.target_preview.sender + ")";
  }
  if (action.type === "set_categories") {
    text += " -> 标签: " + (action.categories || []).join(", ");
  } else if (action.type === "mark_read") {
    text += " -> 标记为" + (action.read ? "已读" : "未读");
  } else if (action.type === "move") {
    text += " -> 移动到文件夹 " + (action.folder_id || "");
  } else if (action.type === "create_draft") {
    text += "收件人: " + (action.to || "") + " | 主题: " + (action.subject || "");
  }
  line.textContent = text;
  return line;
}

function renderBatchCard(batch, isPending) {
  const box = el("div", "batch-card");
  const head = el("div", "row");
  head.style.justifyContent = "space-between";
  const left = el("div", "");
  left.appendChild(el("strong", "", batch.caller + " · " + (batch.actions || []).length + " 项操作 "));
  left.appendChild(el("span", "badge " + batch.status, batch.status));
  left.appendChild(el("div", "muted", "批次: " + batch.batch_id + " · 创建于 " + fmtTime(batch.created_at)));
  head.appendChild(left);

  const btns = el("div", "row");
  if (isPending) {
    const approveBtn = el("button", "btn ok", "批准并执行");
    approveBtn.addEventListener("click", async () => {
      if (!confirm("确认批准并执行来自 " + batch.caller + " 的 " + batch.actions.length + " 项操作？")) return;
      approveBtn.disabled = true;
      try {
        const res = await api("/admin/api/approvals/" + encodeURIComponent(batch.batch_id) + "/approve", { method: "POST", body: "{}" });
        showToast("已执行: 成功 " + (res.completed || 0) + "，失败 " + (res.failed || 0));
        await refreshAll();
      } finally {
        approveBtn.disabled = false;
      }
    });
    const rejectBtn = el("button", "btn danger", "拒绝");
    rejectBtn.addEventListener("click", async () => {
      await api("/admin/api/approvals/" + encodeURIComponent(batch.batch_id) + "/reject", { method: "POST", body: "{}" });
      showToast("已拒绝批次");
      await refreshAll();
    });
    btns.appendChild(approveBtn);
    btns.appendChild(rejectBtn);
  } else if (batch.status === "completed" || batch.status === "partial") {
    const undoBtn = el("button", "btn", "撤销此批次");
    undoBtn.addEventListener("click", async () => {
      if (!confirm("确认撤销批次 " + batch.batch_id + " 的已完成操作？")) return;
      const res = await api("/admin/api/approvals/" + encodeURIComponent(batch.batch_id) + "/undo", { method: "POST", body: "{}" });
      showToast("撤销完成: 成功 " + (res.completed || 0) + "，失败 " + (res.failed || 0));
      await refreshAll();
    });
    btns.appendChild(undoBtn);
  }
  head.appendChild(btns);
  box.appendChild(head);

  for (const action of batch.actions || []) {
    box.appendChild(renderActionLine(action));
  }
  if (batch.result) {
    const msg = batch.result.error
      ? ("错误: " + batch.result.error)
      : ("结果: 成功 " + (batch.result.completed || 0) + " · 失败 " + (batch.result.failed || 0));
    box.appendChild(el("div", "muted", msg));
  }
  return box;
}

async function loadApprovals() {
  const data = await api("/admin/api/approvals");
  const pendingEl = document.getElementById("pendingContainer");
  const histEl = document.getElementById("historyContainer");
  pendingEl.textContent = "";
  histEl.textContent = "";
  const pending = (data.batches || []).filter((b) => b.status === "pending");
  const history = (data.batches || []).filter((b) => b.status !== "pending");
  if (!pending.length) pendingEl.appendChild(el("div", "muted", "当前没有待审批批次。"));
  for (const b of pending) pendingEl.appendChild(renderBatchCard(b, true));
  if (!history.length) histEl.appendChild(el("div", "muted", "暂无历史批次记录。"));
  for (const b of history) histEl.appendChild(renderBatchCard(b, false));
}

async function refreshAll() {
  await loadOverview();
  await loadAgents();
  if (activeTab === "logs") await loadLogs();
  if (activeTab === "approvals") await loadApprovals();
}

function openTokenModal(agent, token) {
  const base = (currentOverview.remote_base_url || ("https://<your-tailscale-host>.ts.net")).replace(/\\/$/, "");
  const mcpUrl = base + "/mcp";
  document.getElementById("modalAgentName").textContent = agent.name + " (" + agent.location + ")";
  document.getElementById("modalToken").textContent = token;
  document.getElementById("snippetJson").textContent = JSON.stringify({
    mcpServers: {
      outlooksync: {
        url: mcpUrl,
        headers: { Authorization: "Bearer " + token }
      }
    }
  }, null, 2);
  document.getElementById("snippetToml").textContent =
    '[mcp_servers.outlooksync]\\nurl = "' + mcpUrl + '"\\nhttp_headers = { "Authorization" = "Bearer ' + token + '" }';
  document.getElementById("snippetCli").textContent =
    'python client/outlook_client.py configure --url "' + base + '" --token "' + token + '"';
  document.getElementById("tokenModal").classList.add("open");
}

document.querySelectorAll("nav button").forEach((btn) => {
  btn.addEventListener("click", async () => {
    activeTab = btn.dataset.tab;
    document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + activeTab));
    await refreshAll();
  });
});

document.getElementById("btnRefresh").addEventListener("click", () => refreshAll().then(() => showToast("已刷新")));
document.getElementById("btnApplyLogFilter").addEventListener("click", () => loadLogs());
document.getElementById("btnSaveRemoteUrl").addEventListener("click", async () => {
  const url = document.getElementById("remoteBaseUrl").value.trim();
  await api("/admin/api/settings", { method: "POST", body: JSON.stringify({ remote_base_url: url }) });
  await loadOverview();
  showToast("已保存远端 HTTPS 地址");
});
document.getElementById("btnCreateAgent").addEventListener("click", async () => {
  const name = document.getElementById("newAgentName").value.trim();
  const location = document.getElementById("newAgentLocation").value;
  if (!name) { showToast("请输入 Agent 名称"); return; }
  const data = await api("/admin/api/agents", { method: "POST", body: JSON.stringify({ name, location }) });
  document.getElementById("newAgentName").value = "";
  await refreshAll();
  openTokenModal(data.agent, data.token);
});
document.getElementById("btnLogout").addEventListener("click", async () => {
  await api("/admin/api/logout", { method: "POST", body: "{}" });
  window.location.href = "/admin";
});
document.getElementById("btnCloseModal").addEventListener("click", () => {
  document.getElementById("tokenModal").classList.remove("open");
});
document.getElementById("btnCopyToken").addEventListener("click", async () => {
  await navigator.clipboard.writeText(document.getElementById("modalToken").textContent);
  showToast("Token 已复制");
});
document.querySelectorAll("[data-copy-target]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const id = btn.getAttribute("data-copy-target");
    await navigator.clipboard.writeText(document.getElementById(id).textContent);
    showToast("配置已复制");
  });
});

refreshAll().catch((e) => showToast(e.message));
</script>
</body>
</html>
"""
