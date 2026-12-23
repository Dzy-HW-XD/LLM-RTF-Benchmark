/* LLM-RTF Benchmark — bilingual (English / 简体中文) front-end.
   Reads only lightweight aggregate JSON; dataset prompts stay on the server. */
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n) => Number(n).toLocaleString('en-US');
  const COLORS = { P1: '#1f5c43', P2: '#18201c', P3: '#345c8a', P4: '#d97745' };
  const I18N = window.LLMRTF_I18N || { en: {}, zh: {} };
  const LANGS = ['en', 'zh'];

  function initialLang() {
    const q = new URLSearchParams(location.search).get('lang');
    if (q === 'zh' || q === 'en') return q;
    try {
      const saved = localStorage.getItem('llm-rtf-lang');
      if (saved === 'zh' || saved === 'en') return saved;
    } catch (e) { /* storage may be unavailable */ }
    return (navigator.language || '').toLowerCase().startsWith('zh') ? 'zh' : 'en';
  }

  let lang = initialLang();
  let summaryData = null;
  let examplesData = [];
  const state = { exampleProbe: 'P1' };

  function t(key, vars) {
    let s = (I18N[lang] && I18N[lang][key]) || (I18N.en && I18N.en[key]) || key;
    if (vars) {
      for (const k of Object.keys(vars)) s = s.split('{' + k + '}').join(String(vars[k]));
    }
    return s;
  }
  function enumLabel(group, value) {
    const key = 'enum.' + group + '.' + value;
    const found = (I18N[lang] && I18N[lang][key]) || (I18N.en && I18N.en[key]);
    return found || value;
  }

  function applyStatic() {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
    document.title = t('meta.title');
    const meta = document.getElementById('meta-description');
    if (meta) meta.setAttribute('content', t('meta.description'));
    $$('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $$('[data-i18n-html]').forEach((el) => { el.innerHTML = t(el.dataset.i18nHtml); });
    $$('[data-i18n-aria]').forEach((el) => { el.setAttribute('aria-label', t(el.dataset.i18nAria)); });
    const toggle = $('#lang-toggle');
    if (toggle) {
      toggle.textContent = lang === 'zh' ? 'EN' : '中文';
      toggle.setAttribute('aria-label', lang === 'zh' ? 'Switch to English' : '切换为中文');
      toggle.setAttribute('title', lang === 'zh' ? 'Switch to English' : '切换为中文');
      toggle.setAttribute('lang', lang === 'zh' ? 'en' : 'zh-CN');
    }
    $$('.example-tabs button').forEach((b) => {
      b.setAttribute('aria-label', t('examples.tabsAria') + ' · ' + t('probeNames.' + b.dataset.probe));
    });
  }

  function setLang(next) {
    if (!LANGS.includes(next) || next === lang) return;
    lang = next;
    try { localStorage.setItem('llm-rtf-lang', lang); } catch (e) { /* ignore */ }
    // Keep a shareable ?lang= URL in sync without reloading.
    try {
      const url = new URL(location.href);
      url.searchParams.set('lang', lang);
      history.replaceState(null, '', url.toString());
    } catch (e) { /* ignore */ }
    applyStatic();
    if (summaryData) renderData();
    const toggle = $('#lang-toggle');
    if (toggle) toggle.focus();
  }

  async function loadJson(url) {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error(url + ' → ' + res.status);
    return res.json();
  }

  function renderLengthChart(summary) {
    const host = $('#length-chart');
    if (!host) return;
    const dist = summary.context_length_distribution || {};
    const lengths = [128, 512, 2048, 8192, 16384, 32768, 65536];
    const buckets = lengths.map((L) => {
      const vals = {};
      let total = 0;
      for (const p of ['P1', 'P2', 'P3', 'P4']) {
        const n = (dist[p] && (dist[p][String(L)] || 0)) || 0;
        vals[p] = n; total += n;
      }
      return { L, vals, total };
    }).filter((b) => b.total > 0);
    const max = Math.max(...buckets.map((b) => b.total), 1);
    host.innerHTML = buckets.map((b) => {
      const h = 24 + 170 * Math.sqrt(b.total / max);
      const segs = ['P4', 'P3', 'P2', 'P1'].map((p) => {
        const share = b.vals[p] / b.total;
        return share ? `<span class="seg ${p}" style="height:${(share * h).toFixed(1)}px" title="${p} · ${fmt(b.vals[p])}"></span>` : '';
      }).join('');
      return `<div class="length-col" title="${esc(t('lengthChart.tooltip', { length: Lbl(b.L), samples: fmt(b.total) }))}">
        <div class="len-total">${fmt(b.total)}</div>
        <div class="bar" style="height:${h.toFixed(0)}px">${segs}</div>
        <div class="len-label">${Lbl(b.L)}</div></div>`;
    }).join('') + '<div class="length-key" style="grid-column:1/-1">' +
      ['P1', 'P2', 'P3', 'P4'].map((p) => `<span><i style="background:${COLORS[p]}"></i>${p} · ${esc(t('probeNames.' + p))}</span>`).join('') +
      '</div>';
  }
  function Lbl(L) { return L >= 1024 ? (L / 1024) + 'K' : String(L); }

  function renderValidation(summary) {
    const v = summary.validation || {};
    const set = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
    set('val-total', fmt(v.total_samples || summary.total_samples || 0));
    set('val-ids', fmt(v.unique_sample_ids || 0));
    set('val-hashes', fmt(v.unique_prompt_hashes || 0));
    set('val-lengths', fmt(v.context_length_verified || 0));
    set('val-leak', v.template_family_split_leakage ?? 0);
    set('val-tmpl', v.template_id_cross_split_overlap ?? 0);
    set('stat-total', fmt(summary.total_samples || 0));
    const sc = summary.split_counts || {};
    for (const k of ['train', 'validation', 'test']) set('split-' + k, fmt(sc[k] || 0));
    const tm = summary.tokenizer || {};
    const fp = $('#fingerprints');
    if (fp) {
      const entries = Object.entries(tm).map(([name, m]) => `<div class="fp"><b>${esc(m.model_name || name)}</b>sha256:${esc(String(m.tokenizer_revision || '').slice(0, 12))}…</div>`);
      fp.innerHTML = entries.join('');
    }
    const models = Object.values((summary.evaluation || {}).models || {});
    set('stat-models', String(models.length).padStart(2, '0'));
  }

  function metricValue(m, probe) {
    if (!m) return null;
    if (probe === 'P4') return m.exact_sequence_match;
    return m.exact_match;
  }
  function metricLabel(probe) { return probe === 'P4' ? t('metric.exactSequence') : t('metric.exactMatch'); }

  function renderScorecards(summary) {
    const host = $('#scorecards');
    const runs = (summary.evaluation || {}).models || {};
    const models = Object.values(runs);
    const meta = $('#result-meta');
    if (!models.length) {
      host.innerHTML = '<p class="example-empty">' + esc(t('result.noResults')) + '</p>';
      return;
    }
    meta.innerHTML = models.map((m) => `<span class="pill">${esc(m.model)}</span>`).join('') +
      `<span class="pill">${esc(t('result.testSplitPill'))}</span><span class="pill">vLLM 0.29.0</span>`;
    host.innerHTML = ['P1', 'P2', 'P3', 'P4'].map((probe) => {
      const rows = models.map((m) => {
        const p = (m.probes || {})[probe];
        if (!p) return '';
        const val = metricValue(p, probe);
        const sub = probe === 'P2' ? t('result.validAnswer', { value: p.valid_answer_rate?.toFixed(1), n: fmt(p.n) })
          : probe === 'P1' ? t('result.cer', { value: p.cer?.toFixed(3), n: fmt(p.n) })
          : probe === 'P3' ? t('result.multiTarget', { value: p.multi_target_accuracy?.toFixed(1), n: fmt(p.n) })
          : t('result.countAcc', { value: p.repetition_count_accuracy?.toFixed(1), n: fmt(p.n) });
        return `<div class="sc-model">${esc(m.model)}</div>
          <div class="sc-value">${val == null ? '—' : val.toFixed(1)}<small>%</small></div>
          <div class="sc-sub">${esc(sub)}</div>`;
      }).join('<div class="sc-divider"></div>');
      const totalN = models.reduce((a, m) => a + (((m.probes || {})[probe] || {}).n || 0), 0);
      return `<article class="scorecard"><div class="sc-top"><span>${probe}</span><span>${esc(metricLabel(probe))}</span></div>
        <h3>${esc(t('probeNames.' + probe))}</h3>${rows}<div class="sc-divider"></div><div class="sc-sub">${esc(t('result.evaluatedResponses', { n: fmt(totalN) }))}</div></article>`;
    }).join('');
  }

  function lineChart(host, models, probe) {
    const series = models.map((m, i) => ({ name: m.model, color: ['#1f5c43', '#d97745', '#345c8a'][i % 3], data: ((m.probes || {})[probe] || {}).by_length || [] }))
      .filter((s) => s.data.length);
    if (!series.length) { host.innerHTML = '<p class="example-empty">' + esc(t('chart.noData')) + '</p>'; return; }
    const allL = Array.from(new Set(series.flatMap((s) => s.data.map((d) => d.length)))).sort((a, b) => a - b);
    const W = 560, H = 250, L = 42, R = 28, T = 18, B = 36;
    const x = (l) => L + (W - L - R) * (Math.log2(l) - Math.log2(allL[0])) / (Math.log2(allL[allL.length - 1]) - Math.log2(allL[0]) || 1);
    const y = (v) => T + (H - T - B) * (1 - Math.min(100, Math.max(0, v)) / 100);
    let svg = '';
    for (let v = 0; v <= 100; v += 25) {
      svg += `<line class="gridline" x1="${L}" y1="${y(v)}" x2="${W - R}" y2="${y(v)}"/><text class="axis-label" x="${L - 7}" y="${y(v) + 3}" text-anchor="end">${v}</text>`;
    }
    for (const l of allL) svg += `<text class="axis-label" x="${x(l)}" y="${H - 12}" text-anchor="middle">${Lbl(l)}</text>`;
    for (const s of series) {
      const pts = s.data.map((d) => ({ ...d, cx: x(d.length), cy: y(d.exact_match) }));
      svg += `<path class="series-line" stroke="${s.color}" d="${pts.map((p, i) => (i ? 'L' : 'M') + p.cx.toFixed(1) + ' ' + p.cy.toFixed(1)).join(' ')}"/>`;
      for (const p of pts) svg += `<circle class="series-point" cx="${p.cx.toFixed(1)}" cy="${p.cy.toFixed(1)}" r="4" fill="${s.color}"><title>${esc(t('chart.tooltip', { model: s.name, length: Lbl(p.length), value: p.exact_match, n: p.n }))}</title></circle>`;
      const last = pts[pts.length - 1];
      svg += `<text class="direct-label" fill="${s.color}" x="${last.cx}" y="${last.cy - 10}" text-anchor="${last.cx > W - 120 ? 'end' : 'middle'}">${esc(shortName(s.name))} ${last.exact_match.toFixed(0)}%</text>`;
    }
    host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t('chart.aria', { probe }))}">${svg}</svg>
      <div class="chart-legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>`;
  }
  function shortName(s) { return s.replace('-Instruct', '').replace('-2507', '').replace('Qwen', 'Qwen '); }

  function separatorLabel(e) {
    if (e.separator_text === '\n') return t('enum.separator.newline');
    if (e.separator_text === ' ') return t('enum.separator.space');
    if (e.separator_text === ', ') return t('enum.separator.comma');
    if (e.separator_text === ' | ') return t('enum.separator.pipe');
    return e.separator_text;
  }

  function renderExamples(examples) {
    const tabs = $('#example-tabs'), grid = $('#example-grid');
    if (!tabs || !grid) return;
    const probes = ['P1', 'P2', 'P3', 'P4'];
    tabs.innerHTML = probes.map((p) => `<button role="tab" aria-label="${esc(t('examples.tabsAria') + ' · ' + t('probeNames.' + p))}" aria-selected="${p === state.exampleProbe}" data-probe="${p}">${p} · ${esc(t('probeNames.' + p))}</button>`).join('');
    tabs.onclick = (ev) => {
      const b = ev.target.closest('button[data-probe]');
      if (!b) return;
      state.exampleProbe = b.dataset.probe;
      renderExamples(examples);
      const active = $('#example-tabs button[data-probe="' + state.exampleProbe + '"]');
      if (active) active.focus();
    };
    const p = state.exampleProbe;
    const items = examples.filter((e) => e.probe === p);
    grid.innerHTML = items.map((e) => {
      if (p === 'P1') {
        return `<article class="example-card"><div class="ex-top"><span>${esc(e.sample_id)}</span><span>${esc(t('example.tokensShort', { n: e.context_length }))}</span></div>
          <div class="ex-target">${esc(e.target)}</div>
          <p class="ex-question">${esc(t('example.p1Question'))}</p>
          <div class="ex-meta"><span>${esc(enumLabel('charType', e.char_type))}</span><span>${esc(e.target_token_length === 1 ? t('example.meta.tokenOne', { n: 1 }) : t('example.meta.tokenMany', { n: e.target_token_length }))}</span><span>${esc(enumLabel('taskForm', e.task_form))}</span><span>${esc(t('example.meta.position', { label: enumLabel('position', e.position_label) }))}</span></div></article>`;
      }
      if (p === 'P2') {
        return `<article class="example-card"><div class="ex-top"><span>${esc(e.sample_id)}</span><span>${esc(t('example.tokensShort', { n: e.context_length }))}</span></div>
          <div class="ex-target" style="font-family:var(--sans);font-size:17px;line-height:1.45">${esc(e.question)}</div>
          <p class="ex-question"><code>${esc(e.evidence)}</code></p>
          <div class="ex-meta"><span>${esc(enumLabel('taskType', e.task_type))}</span><span>${esc(enumLabel('complexity', e.complexity))}</span><span>${esc(t('example.meta.distractors', { level: enumLabel('distractor', e.distractor_level) }))}</span><span>${esc(t('example.meta.answer', { answer: e.answer }))}</span></div></article>`;
      }
      if (p === 'P3') {
        const n = e.expected_values.length;
        return `<article class="example-card"><div class="ex-top"><span>${esc(e.sample_id)}</span><span>${esc(t('example.tokensShort', { n: e.context_length }))}</span></div>
          <div class="ex-target" style="font-size:15px;font-family:var(--mono);line-height:1.5">${esc(e.record)}</div>
          <p class="ex-question">${esc(e.question)}</p>
          <div class="ex-meta"><span>${esc(enumLabel('retrievalForm', e.retrieval_form))}</span><span>${esc(n === 1 ? t('example.meta.targetOne', { n }) : t('example.meta.targetMany', { n }))}</span></div></article>`;
      }
      return `<article class="example-card"><div class="ex-top"><span>${esc(e.sample_id)}</span><span>${e.count} × ${esc(enumLabel('unitType', e.unit_type))}</span></div>
        <div class="ex-target" style="font-size:19px">${esc(e.unit)}</div>
        <p class="ex-question">${esc(t('example.p4Question', { count: e.count, structure: enumLabel('structure', e.structure), unitType: enumLabel('unitType', e.unit_type), separator: separatorLabel(e) }))}</p>
        <div class="ex-meta"><span>${esc(enumLabel('structure', e.structure))}</span><span>${esc(enumLabel('unitType', e.unit_type))}</span><span>${esc(t('example.meta.tokens', { n: e.unit_token_length || '' }))}</span></div></article>`;
    }).join('');
  }
  function renderData() {
    if (!summaryData) return;
    renderValidation(summaryData);
    renderLengthChart(summaryData);
    renderScorecards(summaryData);
    const models = Object.values((summaryData.evaluation || {}).models || {});
    lineChart($('#p2-chart'), models, 'P2');
    lineChart($('#p3-chart'), models, 'P3');
    renderExamples(examplesData);
  }

  async function init() {
    applyStatic();
    const toggle = $('#lang-toggle');
    if (toggle) {
      toggle.addEventListener('click', () => setLang(lang === 'en' ? 'zh' : 'en'));
    }
    try {
      const [summary, examples] = await Promise.all([loadJson('data/summary.json'), loadJson('data/examples.json')]);
      summaryData = summary;
      examplesData = examples.examples || [];
      renderData();
    } catch (e) {
      console.error(e);
      const meta = $('#result-meta');
      if (meta) meta.innerHTML = '<span class="pill">' + esc(t('result.unavailable')) + '</span>';
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
