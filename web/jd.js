/* AI JD Collection — 前端渲染（无依赖）
   页面结构：总览 / 岗位库 / 技能图谱 / 级别与地域 / 数据源
   所有数字来自 data/*.json，由 pipeline.export 生成 */
(() => {
  'use strict';

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num = (n) => (n ?? 0).toLocaleString('zh-CN');
  const fmtDate = (iso) => { if (!iso) return '—'; const d = new Date(iso); return isNaN(d) ? '—' : `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`; };
  const daysAgo = (iso) => { if (!iso) return null; const d = new Date(iso); return isNaN(d) ? null : Math.floor((Date.now() - d.getTime()) / 864e5); };

  const FAMILY_COLOR = {
    applied:'#8E5DB0', ml:'#6B3F8A', infra:'#4F4B42', research:'#1B1A16',
    product:'#B996D6', data:'#8B8476', safety:'#C9C2B6', gtm:'#DDD6C9', other:'#E7E0D3'
  };
  const FAMILY_SHORT = { applied:'应用工程', ml:'算法', infra:'基础设施', research:'研究', data:'数据', product:'产品' };
  const REGION_LABEL = { US:'美国', CN:'中国', EU:'欧洲' };
  const SKILL_LABEL = {
    Security:'安全', Compliance:'合规', Performance:'性能优化', Observability:'可观测性',
    Distributed:'分布式系统', Recommender:'推荐系统', Search:'搜索', Quantization:'量化',
    Alignment:'对齐', Evals:'评测', 'Fine-tuning':'微调', 'Post-training':'后训练',
    Inference:'推理', Multimodal:'多模态', Speech:'语音', CV:'视觉', RL:'强化学习',
    Prompt:'提示词', Kernel:'算子', 'Data Warehouse':'数仓', Microservices:'微服务',
    Safety:'安全对齐', Interpretability:'可解释性',
  };
  const skl = (s) => SKILL_LABEL[s] || s;
  const noAnim = () => location.search.includes('noanim');
  const params = new URLSearchParams(location.search);

  const state = { jobs: [], insights: {}, meta: {}, filtered: [], shown: 0, pageSize: 24,
                  q: '', family: null, region: null, seniority: null, company: '',
                  onlyRemote: false, sort: 'mixed' };

  /* 按公司轮流取样：避免首页被单家刷屏（综合排序用） */
  function interleave(list) {
    const buckets = new Map();
    for (const j of list) {
      if (!buckets.has(j.company)) buckets.set(j.company, []);
      buckets.get(j.company).push(j);
    }
    const queues = [...buckets.values()], out = [];
    while (queues.some(q => q.length)) { for (const q of queues) if (q.length) out.push(q.shift()); }
    return out;
  }

  const detailCache = new Map();

  /* ---------------------------------------------------------- 启动 */
  async function boot() {
    try {
      const [jobs, insights, meta] = await Promise.all([
        fetch('/data/jobs.json').then(r => r.json()),
        fetch('/data/insights.json').then(r => r.json()),
        fetch('/data/meta.json').then(r => r.json()),
      ]);
      state.jobs = jobs; state.insights = insights; state.meta = meta;
      renderFreshness();
      renderKpis();
      renderOverview();
      renderSkills();
      renderStructure();
      renderSources();
      initFilters();
      applyFilters();
      $('#hero-companies').textContent = meta.companies.length;
      $('#footer-meta').textContent =
        `${meta.companies.length} 家公司 · ${num(insights.total)} 条在招岗位 · 生成于 ${meta.generated_at.replace('T',' ').slice(0,16)} UTC`;
      if (params.get('job')) openJob(params.get('job'));
      const only = params.get('only');
      if (only) {
        const hero = document.querySelector('.hero');
        if (hero) hero.style.display = 'none';
        $$('main > section').forEach(s => { if (s.id !== only) s.style.display = 'none'; });
      }
    } catch (e) {
      console.error(e);
      $('#job-grid').innerHTML = `<div class="empty">数据加载失败：${esc(e.message)}<br>请先运行 <code>python -m pipeline.export</code>。</div>`;
    }
  }

  /* ---------------------------------------------------------- 顶栏更新时间 */
  function renderFreshness() {
    const la = state.meta.last_run || {};
    const finished = la.finished || state.insights.generated_at;
    const d = daysAgo(finished);
    const h = Math.floor((Date.now() - new Date(finished).getTime()) / 36e5);
    $('#freshness-text').textContent = d === 0 ? `今日已更新 · ${h} 小时前` : `最近更新 ${fmtDate(finished)}`;
  }

  /* ---------------------------------------------------------- KPI */
  function countUp(el, target) {
    if (noAnim()) { el.textContent = num(target); return; }
    const dur = 780, t0 = performance.now();
    const step = (t) => {
      const p = Math.min(1, (t - t0) / dur);
      el.textContent = num(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function renderKpis() {
    const i = state.insights;
    const map = { total: i.total, companies: i.companies, cities: i.city_count, new7: i.new_7d };
    $$('[data-kpi]').forEach(el => countUp(el, map[el.dataset.kpi] || 0));
  }

  /* ---------------------------------------------------------- 总览 */
  function renderOverview() {
    const i = state.insights;

    const max = Math.max(...i.by_company.map(c => c.total), 1);
    $('#company-bars').innerHTML = i.by_company.slice(0, 12).map(c => `
      <div class="bar-row">
        <div class="bar-name" title="${esc(c.cn)}"><b>${esc(c.cn)}</b></div>
        <div class="bar-track"><div class="bar-fill" style="width:${(c.total / max * 100).toFixed(1)}%"></div></div>
        <div class="bar-val">${num(c.total)}${c.capped ? '+' : ''}</div>
      </div>`).join('');

    const TECH = ['applied', 'ml', 'infra', 'research', 'product', 'data'];
    const fams = (i.by_family || []).filter(f => TECH.includes(f.key));
    const nonTech = (i.by_family || []).filter(f => !TECH.includes(f.key)).reduce((a, b) => a + b.count, 0);
    const total = fams.reduce((a, b) => a + b.count, 0) || 1;
    const R = 48, C = 2 * Math.PI * R;
    let offset = 0;
    $('#family-donut').innerHTML = `<circle cx="60" cy="60" r="${R}" stroke="#FDF1E9" stroke-width="12"></circle>` +
      fams.map(s => {
        const len = s.count / total * C;
        const seg = `<circle cx="60" cy="60" r="${R}" stroke="${FAMILY_COLOR[s.key] || '#ccc'}" stroke-width="12"
          stroke-dasharray="${Math.max(0, len - 1.2)} ${C - len + 1.2}" stroke-dashoffset="${-offset}"></circle>`;
        offset += len;
        return seg;
      }).join('');
    $('#family-legend').innerHTML = fams.map(s => `
      <li><i style="background:${FAMILY_COLOR[s.key] || '#ccc'}"></i>${esc(s.label)}
        <span class="v">${(s.count / total * 100).toFixed(1)}%</span></li>`).join('');
    $('#family-sub').textContent = `技术族 · 已排除非技术岗 ${num(nonTech)} 个`;

    const regions = Object.entries(i.regions || {});
    const rmax = Math.max(...regions.map(r => r[1]), 1);
    $('#region-split').innerHTML = regions.map(([k, v]) => `
      <div class="region-row">
        <div class="region-name">${REGION_LABEL[k] || k}</div>
        <div class="region-track"><div class="region-fill" style="width:${v / rmax * 100}%"></div></div>
        <div class="region-num">${num(v)}</div>
      </div>`).join('');

    const tr = i.trend || [];
    const w = 320, h = 60, maxv = Math.max(...tr.map(t => t.count), 1);
    const pts = tr.map((t, idx) => [(idx / Math.max(1, tr.length - 1)) * w, h - (t.count / maxv) * (h - 12) - 4]);
    const line = pts.map((p, idx) => `${idx ? 'L' : 'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ');
    $('#trend-spark').innerHTML = `<defs><linearGradient id="sparkGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#FF5C1A" stop-opacity=".22"/>
        <stop offset="100%" stop-color="#FF5C1A" stop-opacity="0"/></linearGradient></defs>
        <path class="area" d="${line} L${w} ${h} L0 ${h} Z"></path><path class="line" d="${line}"></path>`;

    $('#median-years').textContent = i.median_years ?? '–';
  }

  /* ---------------------------------------------------------- 技能 */
  function renderSkills() {
    const i = state.insights;
    const sk = (i.skills || []).slice(0, 24);
    const smax = Math.max(...sk.map(s => s.pct), 1);
    $('#skill-bars').innerHTML = sk.map(s => `
      <div class="skill-row">
        <div class="skill-name" title="${esc(s.name)}">${esc(skl(s.name))}</div>
        <div class="skill-track"><div class="skill-fill" style="width:${(s.pct / smax * 100).toFixed(1)}%"></div></div>
        <div class="skill-val">${s.pct}%</div>
      </div>`).join('');

    const fams = ['applied', 'ml', 'infra', 'research', 'data', 'product'];
    const rows = i.skill_by_family || [];
    const head = `<thead><tr><th>技能</th>${fams.map(f => `<th class="num">${FAMILY_SHORT[f]}</th>`).join('')}</tr></thead>`;
    const body = rows.map(r => `<tr>
        <td class="mono">${esc(skl(r.name))}</td>
        ${fams.map(f => {
          const v = r.cells[f] ?? 0;
          const alpha = Math.min(0.85, v / 45);
          return `<td class="num heat" style="background:rgba(255,92,26,${alpha.toFixed(2)})"
                    title="${FAMILY_SHORT[f]}：${v}%">${v ? v + '%' : '·'}</td>`;
        }).join('')}
      </tr>`).join('');
    $('#skill-matrix').innerHTML = head + `<tbody>${body}</tbody>`;
  }

  /* ---------------------------------------------------------- 级别与地域 */
  function renderStructure() {
    const i = state.insights;

    const sen = i.seniority || [];
    const smax = Math.max(...sen.map(s => s.count), 1);
    $('#seniority-bars').innerHTML = sen.map(s => `
      <div class="bar-row">
        <div class="bar-name"><b>${esc(s.label)}</b></div>
        <div class="bar-track"><div class="bar-fill" style="width:${(s.count / smax * 100).toFixed(1)}%"></div></div>
        <div class="bar-val">${s.pct}%</div>
      </div>`).join('');

    const cities = i.cities || [];
    const cmax = Math.max(...cities.map(c => c.count), 1);
    $('#city-bars').innerHTML = cities.map(c => `
      <div class="bar-row">
        <div class="bar-name" title="${esc(c.name)}">${esc(c.name)}</div>
        <div class="bar-track"><div class="bar-fill soft" style="width:${(c.count / cmax * 100).toFixed(1)}%"></div></div>
        <div class="bar-val">${num(c.count)}</div>
      </div>`).join('');

    const fams = ['applied', 'ml', 'infra', 'research', 'data', 'product'];
    const cos = (i.by_company || []).slice(0, 14);
    const head = `<thead><tr><th>公司</th>${fams.map(f => `<th class="num">${FAMILY_SHORT[f]}</th>`).join('')}<th class="num">合计</th></tr></thead>`;
    const rowsHtml = cos.map(c => {
      const cells = fams.map(f => c.families[f] || 0);
      const maxCell = Math.max(...cells, 1);
      return `<tr>
        <td>${esc(c.cn)}</td>
        ${cells.map(v => {
          const alpha = Math.min(0.75, v / maxCell * 0.7);
          return `<td class="num heat" style="background:rgba(255,92,26,${alpha.toFixed(2)})">${v || '·'}</td>`;
        }).join('')}
        <td class="num"><b>${num(c.total)}${c.capped ? '+' : ''}</b></td>
      </tr>`;
    }).join('');
    $('#company-matrix').innerHTML = head + `<tbody>${rowsHtml}</tbody>`;
  }

  /* ---------------------------------------------------------- 数据源 */
  function renderSources() {
    const meta = state.meta;
    const counts = meta.counts || {};
    const capped = new Set(meta.capped || []);
    const srcName = { ashby:'Ashby', greenhouse:'Greenhouse', bytedance:'飞书招聘', tencent:'腾讯招聘',
                      alibaba:'阿里招聘', feishu:'飞书招聘', moka:'Moka · 渲染' };
    $('#source-rows').innerHTML = meta.companies.map(c => `
      <tr>
        <td>${esc(c.cn)}${c.name && !c.cn.toLowerCase().includes(c.name.toLowerCase()) ? ` <span class="footnote">${esc(c.name)}</span>` : ''}</td>
        <td>${REGION_LABEL[c.region] || c.region}</td>
        <td><span class="pill">${srcName[c.source] || c.source}</span></td>
        <td class="num">${num(counts[c.slug] || 0)}${capped.has(c.slug) ? '+' : ''}</td>
        <td><a href="${esc(c.careers)}" target="_blank" rel="noopener">官网 ↗</a></td>
      </tr>`).join('');
    $('#source-summary').textContent = `${meta.companies.length} 个数据源 · 全部为公开接口`;
    $('#gap-list').innerHTML = (meta.coverage_gaps || []).map(g => `
      <li><b>${esc(g.name)}</b><span>${esc(g.note)}</span></li>`).join('');
  }

  /* ---------------------------------------------------------- 筛选器 */
  function initFilters() {
    const famCounts = {};
    state.jobs.forEach(j => { famCounts[j.family] = (famCounts[j.family] || 0) + 1; });
    const fams = Object.entries(famCounts).sort((a, b) => b[1] - a[1]);
    $('#family-chips').innerHTML = [{ k: '', l: '全部', n: state.jobs.length }]
      .concat(fams.map(([k, n]) => ({ k, l: (state.jobs.find(j => j.family === k) || {}).family_label || k, n })))
      .map(c => `<button class="chip" data-group="family" data-val="${esc(c.k)}" aria-pressed="${c.k === ''}">
        ${esc(c.l)}<span class="n">${num(c.n)}</span></button>`).join('');

    const regions = {};
    state.jobs.forEach(j => { regions[j.region] = (regions[j.region] || 0) + 1; });
    $('#region-chips').innerHTML = [{ k: '', l: '全部地区' }]
      .concat(Object.entries(regions).map(([k, n]) => ({ k, l: `${REGION_LABEL[k] || k} ${num(n)}` })))
      .map(c => `<button class="chip" data-group="region" data-val="${esc(c.k)}" aria-pressed="${c.k === ''}">${esc(c.l)}</button>`).join('');

    const senOrder = ['intern', 'newgrad', 'junior', 'mid', 'senior', 'staff', 'lead'];
    const senLabels = {};
    state.jobs.forEach(j => { if (j.seniority) senLabels[j.seniority] = j.seniority_label; });
    $('#seniority-chips').innerHTML = [{ k: '', l: '全部级别' }]
      .concat(senOrder.filter(k => senLabels[k]).map(k => ({ k, l: senLabels[k] })))
      .map(c => `<button class="chip" data-group="seniority" data-val="${esc(c.k)}" aria-pressed="${c.k === ''}">${esc(c.l)}</button>`).join('');

    $('#company').innerHTML = '<option value="">全部公司</option>' +
      (state.meta.companies || []).map(c => `<option value="${esc(c.slug)}">${esc(c.cn)}</option>`).join('');

    $('#filters').addEventListener('click', (e) => {
      const chip = e.target.closest('.chip');
      if (!chip) return;
      const g = chip.dataset.group, v = chip.dataset.val;
      if (g === 'family') state.family = v || null;
      if (g === 'region') state.region = v || null;
      if (g === 'seniority') state.seniority = v || null;
      $$(`.chip[data-group="${g}"]`).forEach(c => c.setAttribute('aria-pressed', String(c.dataset.val === v)));
      applyFilters();
    });

    let t;
    $('#q').addEventListener('input', (e) => {
      clearTimeout(t);
      t = setTimeout(() => { state.q = e.target.value.trim().toLowerCase(); applyFilters(); }, 160);
    });
    $('#sort').addEventListener('change', (e) => { state.sort = e.target.value; applyFilters(); });
    $('#company').addEventListener('change', (e) => { state.company = e.target.value; applyFilters(); });
    $('#only-remote').addEventListener('change', (e) => { state.onlyRemote = e.target.checked; applyFilters(); });
    $('#load-more').addEventListener('click', () => { state.shown += state.pageSize; paintJobs(); });

    document.addEventListener('keydown', (e) => {
      if (drawer.open) return;
      if (e.key === '/' && document.activeElement !== $('#q')) { e.preventDefault(); $('#q').focus(); }
    });
  }

  function applyFilters() {
    const q = state.q;
    const list = state.jobs.filter(j => {
      if (state.family && j.family !== state.family) return false;
      if (state.region && j.region !== state.region) return false;
      if (state.seniority && j.seniority !== state.seniority) return false;
      if (state.company && j.company !== state.company) return false;
      if (state.onlyRemote && !/remote|hybrid|远程|远程友好/i.test(j.workplace || '')) return false;
      if (q) {
        const hay = `${j.title} ${j.company_cn} ${j.family_label} ${(j.skills || []).join(' ')} ${j.department}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const senRank = { lead: 0, staff: 1, senior: 2, mid: 3, junior: 4, newgrad: 5, intern: 6 };
    const byNew = (a, b) => (b.published_at || '').localeCompare(a.published_at || '')
      || a.company_cn.localeCompare(b.company_cn, 'zh');
    const sorters = {
      new: byNew,
      company: (a, b) => a.company_cn.localeCompare(b.company_cn, 'zh') || byNew(a, b),
      seniority: (a, b) => (senRank[a.seniority] ?? 9) - (senRank[b.seniority] ?? 9) || byNew(a, b),
    };
    let ordered = list;
    if (state.sort === 'mixed') {
      ordered = interleave([...list].sort(byNew));
    } else {
      ordered = [...list].sort(sorters[state.sort] || byNew);
    }

    state.filtered = ordered;
    state.shown = state.pageSize;

    const sortLabel = { mixed: '综合排序', new: '发布时间', company: '公司', seniority: '级别' }[state.sort];
    $('#result-count').textContent = `共 ${num(list.length)} 个岗位`;
    $('#result-hint').textContent = list.length === state.jobs.length
      ? `技术族 ${num(state.insights.tech_total)} 条 · 按${sortLabel}排序`
      : `筛选后 ${num(list.length)} 条 · 按${sortLabel}排序`;
    paintJobs();
  }

  /* ---------------------------------------------------------- 岗位卡片 */
  function initial(cn, name) { return (cn || name || '?').trim().charAt(0).toUpperCase(); }

  function paintJobs() {
    const list = state.filtered.slice(0, state.shown);
    if (!list.length) {
      $('#job-grid').innerHTML = '<div class="empty">没有匹配的岗位，试试放宽筛选条件。</div>';
      $('#load-more').hidden = true;
      return;
    }
    const q = state.q;
    const hl = (s) => {
      const e = esc(s);
      if (!q) return e;
      try { return e.replace(new RegExp(`(${q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'ig'), '<mark>$1</mark>'); }
      catch { return e; }
    };
    $('#job-grid').innerHTML = list.map(j => {
      const age = daysAgo(j.published_at);
      const isNew = age !== null && age <= 7;
      return `
      <article class="job-card" data-id="${esc(j.id)}" role="button" tabindex="0" aria-haspopup="dialog">
        <div class="job-top">
          <div class="logo">${esc(initial(j.company_cn, j.company))}</div>
          <span class="jc-company">${esc(j.company_cn)}</span>
          <span class="jc-region">${REGION_LABEL[j.region] || j.region}</span>
        </div>
        <h3 class="jc-title">${hl(j.title)}</h3>
        <div class="jc-tags">
          <span class="tag">${esc(j.family_label)}</span>
          <span class="tag">${esc(j.seniority_label)}</span>
          ${(j.locations || []).slice(0, 2).map(l => `<span class="tag">${esc(l)}</span>`).join('')}
          ${isNew ? '<span class="tag hot">近期发布</span>' : ''}
        </div>
        <div class="jc-skills">${(j.skills || []).slice(0, 5).map(s => `<span class="sk">${esc(skl(s))}</span>`).join('')}</div>
        <div class="jc-foot">
          <span>${j.published_at ? `发布于 ${fmtDate(j.published_at)}` : '发布时间未知'}</span>
          <span>${esc(j.department || '')}</span>
        </div>
      </article>`;
    }).join('');

    $$('#job-grid .job-card').forEach(el => {
      el.addEventListener('click', () => {
        el.focus({ preventScroll: true });
        openJob(el.dataset.id);
      });
      el.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          el.click();
        }
      });
    });
    const more = state.filtered.length > state.shown;
    $('#load-more').hidden = !more;
    if (more) $('#load-more').textContent = `加载更多（还有 ${num(state.filtered.length - state.shown)} 个）`;
  }

  /* ---------------------------------------------------------- 详情抽屉 */
  const drawer = $('#drawer');
  async function loadDetails(company) {
    if (detailCache.has(company)) return detailCache.get(company);
    const p = fetch(`/data/details/${company}.json`).then(r => r.ok ? r.json() : {});
    detailCache.set(company, p);
    return p;
  }

  function openJob(id) {
    const j = state.jobs.find(x => x.id === id);
    if (!j) return;
    $('#drawer-company').textContent = `${j.company_cn} · ${REGION_LABEL[j.region] || j.region}`;
    $('#drawer-title').textContent = j.title;
    const locs = j.locations || [];
    $('#drawer-tags').innerHTML = [
      `<span class="tag">${esc(j.family_label)}</span>`,
      `<span class="tag">${esc(j.seniority_label)}</span>`,
      ...locs.slice(0, 2).map(l => `<span class="tag" title="${esc(l)}">${esc(l.length > 26 ? l.slice(0, 26) + '…' : l)}</span>`),
      locs.length > 2 ? `<span class="tag">+${locs.length - 2}</span>` : '',
    ].join('');

    const compText = j.comp && j.comp.min
      ? (j.comp.currency === 'USD' ? `$${num(j.comp.min)} – $${num(j.comp.max)} / 年` : `¥${num(j.comp.min)}–${num(j.comp.max)} / 月`)
      : '';
    const kv = [
      ['部门', j.department || ''],
      ['经验要求', j.years ? `${j.years}+ 年` : ''],
      ['办公形式', j.workplace || ''],
      ['薪资', compText],
      ['首次发现', fmtDate(j.first_seen)],
      ['发布', j.published_at ? fmtDate(j.published_at) : ''],
    ].filter(([, v]) => v && v !== '—');

    $('#drawer-body').innerHTML = `
      <div class="kv">${kv.map(([k, v]) => `<div><span>${esc(k)}</span>${esc(v)}</div>`).join('')}</div>
      <h4>技能信号</h4>
      <div class="jc-skills">${(j.skills || []).map(s => `<span class="gap">${esc(skl(s))}</span>`).join('') || '—'}</div>
      <h4>摘要</h4><p>${esc(j.summary)}</p>
      ${j.list_only ? '<p class="footnote">该岗位只采集到列表信息（站点为加密接口 + 前端渲染），完整 JD 请点下方按钮到官网查看。</p>' : ''}
      <div id="drawer-desc">${j.excerpt ? `<h4>职位描述（节选）</h4><p>${esc(j.excerpt)}…</p>` : ''}</div>
      <p class="footnote" style="margin-top:22px">内容来自公司官方招聘页面的公开数据，可能有时效性差异；请以官网原文为准。</p>`;
    $('#drawer-link').href = j.url || '#';
    $('#drawer-link').style.display = j.url ? '' : 'none';
    $('#drawer-footnote').textContent = `来源：${j.company_cn} 官方招聘`;
    drawer.showModal();
    $('#drawer-scroll').scrollTop = 0;
    const target = $('#drawer-desc');

    loadDetails(j.company).then(map => {
      const d = map[j.id];
      if (!d || !target.isConnected) return;
      target.innerHTML =
        (d.d ? `<h4>职位描述</h4><p>${esc(d.d)}</p>` : '') +
        (d.q ? `<h4>任职要求</h4><p>${esc(d.q)}</p>` : '');
    }).catch(() => {});
  }

  $('#drawer-close').addEventListener('click', () => drawer.close());
  drawer.addEventListener('click', e => {
    if (e.target === drawer && e.clientX < drawer.getBoundingClientRect().left) drawer.close();
  });

  boot();
})();
