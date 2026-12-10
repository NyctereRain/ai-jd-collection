/* 控制台前端：原生 fetch，无框架 */
const $ = (s) => document.querySelector(s);
const num = (n) => (n ?? 0).toLocaleString('zh-CN');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

let pollTimer = null;

async function api(path, opts = {}) {
  const res = await fetch(path, {
    credentials: 'same-origin',
    ...opts,
    headers: { 'X-Requested-With': 'fetch', ...(opts.headers || {}) },
  });
  if (res.status === 401) { location.href = '/admin/login.html'; throw new Error('unauthorized'); }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

function fmtTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString('zh-CN', { hour12: false });
}
function fmtAge(s) {
  if (s == null) return '—';
  if (s < 60) return `${s} 秒前`;
  if (s < 3600) return `${Math.floor(s / 60)} 分钟前`;
  if (s < 86400) return `${Math.floor(s / 3600)} 小时前`;
  return `${Math.floor(s / 86400)} 天前`;
}

async function loadOverview() {
  const d = await api('/api/overview');
  $('#k-open').textContent = num(d.counts.open);
  $('#k-open-hint').textContent = `总记录 ${num(d.counts.total)} · 已关闭 ${num(d.counts.closed)}`;
  $('#k-companies').textContent = num(d.counts.companies);
  $('#k-new').textContent = num(d.counts.new_7d);
  $('#k-new').nextElementSibling.textContent =
    d.counts.new_7d_basis === 'published_at' ? '按 JD 发布时间' : '按首次发现';

  const cost = d.cost || {};
  $('#k-cost').textContent = `¥${(cost.cost_cny || 0).toFixed(2)}`;
  $('#cost-pill').textContent = `本月 ¥${(cost.cost_cny || 0).toFixed(2)} / 预算 ¥${(cost.budget_cny || 0).toFixed(0)}`;
  const pct = cost.budget_cny ? Math.min(100, (cost.cost_cny / cost.budget_cny) * 100) : 0;
  $('#k-budget').style.width = pct + '%';

  const lr = d.last_run;
  const pill = $('#status-pill');
  if (!lr) { pill.textContent = '从未运行'; pill.className = 'pill bad'; }
  else if (lr.sources_failed && lr.sources_failed.length) {
    pill.textContent = `上次部分失败（${fmtAge(d.last_run_age_s)}）`; pill.className = 'pill bad';
  } else {
    pill.textContent = `上次成功 · ${fmtAge(d.last_run_age_s)}`; pill.className = 'pill ok';
  }
  $('#run-sub').textContent = d.refresh && d.refresh.status !== 'idle'
    ? `任务 ${d.refresh.job_id} · ${d.refresh.status}` : '空闲';

  const fresh = d.data || {};
  $('#freshness').innerHTML = Object.entries(fresh).map(([name, v]) => v
    ? `<tr><td class="mono">${esc(name)}</td><td class="num">${v.size_mb} MB</td><td>${fmtTime(v.mtime)}</td></tr>`
    : `<tr><td class="mono">${esc(name)}</td><td class="num">—</td><td>缺失</td></tr>`).join('')
    || '<tr><td colspan="3" class="empty">无数据</td></tr>';
}

async function loadRuns() {
  const { items } = await api('/api/runs?limit=15');
  $('#runs').innerHTML = items.length ? items.map(r => {
    const s = r.started_at ? new Date(r.started_at) : null;
    const f = r.finished_at ? new Date(r.finished_at) : null;
    const dur = s && f ? `${((f - s) / 1000).toFixed(0)}s` : '—';
    const src = r.sources_failed.length
      ? `<span class="pill bad">${r.sources_failed.length} 失败</span>`
      : '<span class="pill ok">全部成功</span>';
    return `<tr><td>${esc(fmtTime(r.started_at))}</td><td class="num">+${num(r.new)}</td>
      <td class="num">~${num(r.changed)}</td><td class="num">-${num(r.closed)}</td>
      <td>${src}</td><td class="num">${dur}</td></tr>`;
  }).join('') : '<tr><td colspan="6" class="empty">还没有运行记录</td></tr>';
}

async function loadCost() {
  const d = await api('/api/cost');
  const rows = Object.entries(d.by_purpose || {});
  $('#cost-sub').textContent = `${d.month} · ${d.calls} 次调用 · 共 ¥${(d.cost_cny || 0).toFixed(2)}`;
  $('#cost').innerHTML = rows.length ? rows.map(([k, v]) =>
    `<tr><td class="mono">${esc(k)}</td><td class="num">${num(v.calls)}</td>
     <td class="num">${num(v.input_tokens)}</td><td class="num">${num(v.output_tokens)}</td>
     <td class="num">¥${(v.cost_cny || 0).toFixed(3)}</td></tr>`).join('')
    : '<tr><td colspan="5" class="empty">本月还没有 LLM 调用（未配 key 或用 --no-llm 时属正常）</td></tr>';
}

async function loadHealth() {
  const { items } = await api('/api/sources/health?limit=10');
  $('#health').innerHTML = items.length ? items.map(i =>
    `<tr><td class="mono">${esc(i.slug)}</td><td class="num">${i.fails}</td><td class="num">${i.window}</td></tr>`).join('')
    : '<tr><td colspan="3" class="empty">最近 10 次运行没有失败源</td></tr>';
}

async function pollRefresh() {
  const d = await api('/api/refresh?tail=200');
  const pill = $('#status-pill');
  if (d.status === 'running' && d.alive === false) {
    pill.textContent = '任务已失联（进程可能被杀）';
    pill.className = 'pill bad';
    $('#refresh-btn').disabled = false;
  } else if (d.status === 'running') {
    pill.textContent = `运行中 · ${d.step || '…'}`;
    pill.className = 'pill run';
    $('#refresh-btn').disabled = true;
  } else {
    $('#refresh-btn').disabled = false;
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; loadAll(); }
  }
  if (d.tail && d.tail.length) {
    const log = $('#log');
    log.textContent = d.tail.join('');
    log.scrollTop = log.scrollHeight;
  }
  $('#run-sub').textContent = d.status === 'idle' ? '空闲' : `任务 ${d.job_id || '—'} · ${d.status}`;
}

async function resetRefresh() {
  if (!confirm('确认把卡住的任务标记为中断？')) return;
  try {
    await api('/api/refresh/reset', { method: 'POST' });
    $('#log').textContent = '已重置。可以重新提交任务。\n';
    await pollRefresh();
  } catch (e) {
    $('#log').textContent = `重置失败：${e.message}`;
  }
}

async function startRefresh() {
  const steps = [];
  if ($('#step-collect').checked) steps.push('collect');
  if ($('#step-export').checked) steps.push('export');
  if ($('#step-analyze').checked) steps.push('analyze');
  if (!steps.length) { alert('至少选一个步骤'); return; }
  $('#refresh-btn').disabled = true;
  try {
    const r = await api('/api/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steps, llm: $('#use-llm').checked }),
    });
    $('#log').textContent = `已提交任务 ${r.job_id}（${r.steps.join(' → ')}），等待输出…\n`;
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(() => pollRefresh().catch(() => {}), 2000);
  } catch (e) {
    $('#log').textContent = `提交失败：${e.message}`;
    $('#refresh-btn').disabled = false;
  }
}

function loadAll() {
  loadOverview().catch(err => console.error(err));
  loadRuns().catch(() => {});
  loadCost().catch(() => {});
  loadHealth().catch(() => {});
}

$('#refresh-btn').addEventListener('click', startRefresh);
$('#reset-btn').addEventListener('click', resetRefresh);
$('#logout').addEventListener('click', async () => {
  await api('/api/auth/logout', { method: 'POST' }).catch(() => {});
  location.href = '/admin/login.html';
});

loadAll();
pollRefresh().then(() => { if (pollTimer === null) setInterval(() => loadOverview().catch(() => {}), 30000); })
            .catch(() => {});
