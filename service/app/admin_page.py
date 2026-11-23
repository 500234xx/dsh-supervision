"""督办场景管理页：组织与角色（部门三角色/主要负责人/督办专责）。

场景自己的业务管理面——账号在平台（ISC 名录），这里只管"谁在督办里
是什么角色"。数据全部走本服务的既有管理端点：
- GET  /api/org                 当前组织（部门+角色+成员）
- GET  /api/admin/directory     可选人名单（hub 全量账号）
- PUT  /api/admin/org/principal  主要负责人
- PUT  /api/admin/org/inspectors 督办专责
- POST /api/admin/departments    新建部门
- PUT  /api/admin/departments/{id}      改名/启停
- PUT  /api/admin/departments/{id}/roles 部门三角色
- PUT  /api/admin/users/{name}/department 用户分部门
"""
from fastapi import Request
from fastapi.responses import HTMLResponse

HTML = """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>督办组织管理</title><style>
:root{--bg:#f6f8fa;--card:#fff;--fg:#1f2328;--muted:#57606a;
      --border:#d0d7de;--accent:#2563eb;--ok:#1a7f37;--danger:#d1242f}
*{box-sizing:border-box}
body{font:14px/1.65 system-ui,-apple-system,"PingFang SC",sans-serif;
     background:var(--bg);color:var(--fg);margin:0;padding:24px}
h1{font-size:19px;margin:0 0 4px}h2{font-size:15px;margin:0 0 10px}
.sub{color:var(--muted);font-size:12px;margin:0 0 18px}
.card{background:var(--card);border:1px solid var(--border);
      border-radius:12px;box-shadow:0 1px 2px rgba(31,35,40,.05);
      padding:16px;margin:0 0 16px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:6px 0}
label{font-size:12px;color:var(--muted)}
select,input{padding:6px 10px;border:1px solid var(--border);
      border-radius:8px;font:inherit;background:#fff;color:var(--fg)}
button{padding:6px 14px;border-radius:8px;border:1px solid var(--border);
      background:#fff;font:inherit;cursor:pointer}
button.pri{background:var(--accent);color:#fff;border:none}
button.mini{padding:2px 10px;font-size:12px}
button:disabled{opacity:.5;cursor:default}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}
th{text-align:left;font-size:12px;color:var(--muted);
   border-bottom:1px solid var(--border);padding:6px 8px}
td{border-bottom:1px solid #e7ecf0;padding:6px 8px;vertical-align:top}
.tag{display:inline-block;background:#eff1f3;border-radius:6px;
     padding:1px 8px;font-size:11px;color:var(--muted)}
.tag.ok{background:rgba(26,127,55,.1);color:var(--ok)}
.err{color:var(--danger);font-size:12px;margin:8px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:14px}
.dept{border:1px solid var(--border);border-radius:10px;padding:12px}
.dept b{font-size:14px}
.dept .muted{color:var(--muted);font-size:12px}
</style></head><body>
<h1>督办 · 组织与角色</h1>
<p class="sub">账号权威在平台（ISC 名录同步）；这里只管督办业务角色：部门三角色、主要负责人、督办专责、用户分部门。</p>
<div id="gate" class="card" hidden></div>
<div id="main" hidden>
 <div class="card"><h2>主要负责人 · 督办专责</h2>
  <div class="row"><label>主要负责人（公司级，一人）</label>
   <select id="principal"></select>
   <button class="pri" onclick="savePrincipal()">保存</button></div>
  <div class="row"><label>督办专责（可多人，逗号分隔展示）</label>
   <select id="insp-add"></select>
   <button onclick="addInspector()">加入</button>
   <span id="insp-list"></span></div>
 </div>
 <div class="card"><h2>部门与三角色</h2>
  <div class="grid" id="depts"></div>
  <div class="row" style="margin-top:12px">
   <input id="new-dept" placeholder="新部门名称" style="width:180px">
   <button class="pri" onclick="newDept()">新建部门</button></div>
 </div>
 <div class="card"><h2>用户分部门</h2>
  <table id="userdepts"><thead><tr>
   <th>成员</th><th>现属部门</th><th>调整到</th><th></th></tr></thead>
   <tbody></tbody></table>
 </div>
</div>
<div class="err" id="err"></div>
<script>
const A = '/services/supervision/api';
const $ = s => document.querySelector(s);
let DIRECTORY = [], ORG = null;
const esc = s => String(s ?? '').replace(/[&<>"]/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

async function api(path, opts) {
  const r = await fetch(A + path,
    Object.assign({credentials: 'same-origin',
      headers: {'content-type': 'application/json'}}, opts));
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(body.error || r.status),
    {status: r.status});
  return body;
}
function note(e) { $('#err').textContent = e.message || String(e); }
function sel(id, names, cur) {
  const s = $(id); s.innerHTML = '<option value="">（未设）</option>'
    + names.map(n => `<option value="${esc(n)}"${n === cur ? ' selected' : ''}>${esc(n)}</option>`).join('');
}
async function load() {
  try {
    ORG = await api('/org');
  } catch (e) {
    if (e.status === 401) {
      $('#gate').hidden = false;
      $('#gate').innerHTML = '需要先登录平台 <a href="/services/supervision/oauth_login">去登录</a>';
      return;
    }
    return note(e);
  }
  try {
    const d = await api('/admin/directory');
    DIRECTORY = (d.users || [])
      .filter(u => u.authorized).map(u => u.username).sort();
  } catch (e) {
    if (e.status === 403) {
      $('#gate').hidden = false;
      $('#gate').innerHTML = '已登录（' + esc(ORG.me?.username || '') +
        '），但不是平台管理员——督办组织管理需要管理员身份。';
      return;
    }
    return note(e);
  }
  $('#gate').hidden = true; $('#main').hidden = false;
  render();
}
function render() {
  const names = DIRECTORY;
  sel('#principal', names, ORG.principal);
  sel('#insp-add', names, '');
  $('#insp-list').innerHTML = (ORG.inspectors || [])
    .map(u => `<span class="tag ok">${esc(u)}
      <button class="mini" onclick="delInspector('${esc(u)}')">移除</button></span>`)
    .join(' ');
  $('#depts').innerHTML = (ORG.departments || []).map(dp => {
    const roles = dp.roles || {};
    const mem = (dp.members || []).join('、') || '—';
    return `<div class="dept">
      <div class="row"><b>${esc(dp.name)}</b>
        ${dp.enabled ? '' : '<span class="tag">已停用</span>'}
        <span style="flex:1"></span>
        <button class="mini" onclick="toggleDept(${dp.id})">${dp.enabled ? '停用' : '启用'}</button>
      </div>
      <div class="muted">成员：${esc(mem)}</div>
      <div class="row"><label>管理员</label>
        <select id="ad-${dp.id}" style="flex:1"></select></div>
      <div class="row"><label>负责人</label>
        <select id="hd-${dp.id}" style="flex:1"></select></div>
      <div class="row"><label>分管领导</label>
        <select id="ld-${dp.id}" style="flex:1"></select></div>
      <div class="row"><button class="pri mini"
        onclick="saveRoles(${dp.id})">保存角色</button></div>
    </div>`;
  }).join('');
  for (const dp of ORG.departments || []) {
    const roles = dp.roles || {};
    sel(`#ad-${dp.id}`, names, roles.admin);
    sel(`#hd-${dp.id}`, names, roles.head);
    sel(`#ld-${dp.id}`, names, roles.leader);
  }
  const deptOpts = '<option value="">（未分）</option>'
    + (ORG.departments || []).filter(d => d.enabled)
        .map(d => `<option value="${d.id}">${esc(d.name)}</option>`).join('');
  const memberRows = [];
  for (const dp of ORG.departments || []) {
    for (const m of dp.members || []) {
      memberRows.push(`<tr><td>${esc(m)}</td><td>${esc(dp.name)}</td>
        <td><select data-u="${esc(m)}">${deptOpts}</select></td>
        <td><button class="mini" onclick="moveUser('${esc(m)}')">调整</button></td></tr>`);
    }
  }
  $('#userdepts tbody').innerHTML = memberRows.join('')
    || '<tr><td colspan="4" class="muted">名录成员尚未分部门</td></tr>';
}
async function savePrincipal() {
  if (!$('#principal').value)
    return note({message: '主要负责人不能为空'});
  try { await api('/admin/org/principal', {method: 'PUT',
      body: JSON.stringify({username: $('#principal').value})});
    await load(); } catch (e) { note(e); }
}
async function addInspector() {
  const u = $('#insp-add').value; if (!u) return;
  const list = [...new Set([...(ORG.inspectors || []), u])];
  try { await api('/admin/org/inspectors', {method: 'PUT',
    body: JSON.stringify({usernames: list})});
    await load(); } catch (e) { note(e); }
}
async function delInspector(u) {
  const list = (ORG.inspectors || []).filter(x => x !== u);
  try { await api('/admin/org/inspectors', {method: 'PUT',
    body: JSON.stringify({usernames: list})});
    await load(); } catch (e) { note(e); }
}
async function saveRoles(id) {
  try { await api(`/admin/departments/${id}/roles`, {method: 'PUT',
      body: JSON.stringify({
      // 空选 = 清掉该角色：端点按 null 删记录（'' 会被当成用户名拒绝）
      admin: $(`#ad-${id}`).value || null,
      head: $(`#hd-${id}`).value || null,
      leader: $(`#ld-${id}`).value || null})});
    await load(); } catch (e) { note(e); }
}
async function toggleDept(id) {
  const dp = (ORG.departments || []).find(x => x.id === id);
  try { await api(`/admin/departments/${id}`, {method: 'PATCH',
      body: JSON.stringify({enabled: !dp.enabled})});
    await load(); } catch (e) { note(e); }
}
async function newDept() {
  const name = $('#new-dept').value.trim(); if (!name) return;
  try { await api('/admin/departments', {method: 'POST',
    body: JSON.stringify({name})});
    $('#new-dept').value = ''; await load(); } catch (e) { note(e); }
}
async function moveUser(u) {
  const s = document.querySelector(`select[data-u="${CSS.escape(u)}"]`);
  try { await api(`/admin/users/${encodeURIComponent(u)}/department`,
    {method: 'PUT', body: JSON.stringify({dept_id: Number(s.value) || null})});
    await load(); } catch (e) { note(e); }
}
load();
</script></body></html>"""


async def admin_page(request: Request):  # noqa: ARG001
    """GET /services/supervision/admin：督办组织管理页（授权走 API 层）。"""
    return HTMLResponse(HTML)
