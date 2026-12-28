/* LLM-RTF Benchmark — bilingual (English / 简体中文) front-end, v2.0.0.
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
  const SERIES_COLORS = ['#1f5c43', '#d97745', '#345c8a'];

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
  let walkthroughData = [];
  let skillData = null;
  let chatPromptText = null;
  let agentPromptText = null;
  const state = { p4Count: 'all', p4Unit: 'all' };

  function t(key, vars) {
    let s = (I18N[lang] && I18N[lang][key]) || (I18N.en && I18N.en[key]) || key;
    if (vars) {
      for (const k of Object.keys(vars)) s = s.split('{' + k + '}').join(String(vars[k]));
    }
    return s;
  }
  function applyStatic() {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
    document.title = t('meta.title');
    const meta = document.getElementById('meta-description');
    if (meta) meta.setAttribute('content', t('meta.description'));
    $$('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $$('[data-i18n-html]').forEach((el) => { el.innerHTML = t(el.dataset.i18nHtml); });
    $$('[data-i18n-aria]').forEach((el) => { el.setAttribute('aria-label', t(el.dataset.i18nAria)); });
    $$('[data-i18n-placeholder]').forEach((el) => { el.setAttribute('placeholder', t(el.dataset.i18nPlaceholder)); });
    const toggle = $('#lang-toggle');
    if (toggle) {
      toggle.textContent = lang === 'zh' ? 'EN' : '中文';
      toggle.setAttribute('aria-label', lang === 'zh' ? 'Switch to English' : '切换为中文');
      toggle.setAttribute('title', lang === 'zh' ? 'Switch to English' : '切换为中文');
      toggle.setAttribute('lang', lang === 'zh' ? 'en' : 'zh-CN');
    }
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
    renderSkill();
    const toggle = $('#lang-toggle');
    if (toggle) toggle.focus();
  }

  async function loadJson(url) {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error(url + ' → ' + res.status);
    return res.json();
  }

  function Lbl(L) { return L >= 1024 ? (L / 1024) + 'K' : String(L); }

  /* ---------- Context length coverage: long-context probes + short P4 prompts ---------- */
  function renderLengthChart(summary) {
    const host = $('#length-chart');
    if (!host) return;
    const dist = summary.context_length_distribution || {};
    const longLengths = [8192, 16384, 32768];
    const buckets = longLengths.map((L) => {
      const vals = {};
      let total = 0;
      for (const p of ['P1', 'P2', 'P3']) {
        const n = (dist[p] && (dist[p][String(L)] || 0)) || 0;
        vals[p] = n; total += n;
      }
      return { L, label: Lbl(L), vals, total };
    }).filter((b) => b.total > 0);
    const p4 = dist.P4 || {};
    const p4Total = Object.values(p4).reduce((a, b) => a + b, 0);
    if (p4Total) {
      buckets.push({ L: 0, label: 'P4*', vals: { P4: p4Total }, total: p4Total, p4: true });
    }
    const max = Math.max(...buckets.map((b) => b.total), 1);
    host.innerHTML = buckets.map((b) => {
      const h = 24 + 170 * Math.sqrt(b.total / max);
      const segs = ['P4', 'P3', 'P2', 'P1'].map((p) => {
        const share = (b.vals[p] || 0) / b.total;
        return share ? `<span class="seg ${p}" style="height:${(share * h).toFixed(1)}px" title="${p} · ${fmt(b.vals[p])}"></span>` : '';
      }).join('');
      const tip = b.p4 ? t('dataset.length.p4tip', { samples: fmt(b.total) }) : t('lengthChart.tooltip', { length: Lbl(b.L), samples: fmt(b.total) });
      return `<div class="length-col" title="${esc(tip)}">
        <div class="len-total">${fmt(b.total)}</div>
        <div class="bar" style="height:${h.toFixed(0)}px">${segs}</div>
        <div class="len-label">${esc(b.label)}</div></div>`;
    }).join('') + '<div class="length-key" style="grid-column:1/-1">' +
      ['P1', 'P2', 'P3', 'P4'].map((p) => `<span><i style="background:${COLORS[p]}"></i>${p} · ${esc(t('probeNames.' + p))}</span>`).join('') +
      '</div>';
  }

  /* ---------- Validation ledger ---------- */
  function renderValidation(summary) {
    const v = summary.validation || {};
    const set = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
    set('val-total', fmt(v.total_samples || summary.total_samples || 0));
    set('val-ids', fmt(v.unique_sample_ids || 0));
    set('val-hashes', fmt(v.unique_prompt_hashes || 0));
    set('val-lengths', fmt(v.context_length_verified || 0));
    set('val-partition', String((summary.partitions || ['eval']).length));
    const cov = v.p4_grid_cells_covered, exp = v.p4_grid_cells_expected;
    set('val-p4grid', (cov != null && exp != null) ? cov + ' / ' + exp : '—');
    set('stat-total', fmt(summary.total_samples || 0));
    set('split-eval', fmt(summary.total_samples || 0));
    $$('[data-count]').forEach((el) => {
      const p = el.dataset.count;
      const n = (summary.probe_counts || {})[p];
      if (n != null) el.textContent = fmt(n);
    });
    const tm = summary.tokenizer || {};
    const fp = $('#fingerprints');
    if (fp) {
      const entries = Object.entries(tm).map(([name, m]) => `<div class="fp"><b>${esc(m.model_name || name)}</b>sha256:${esc(String(m.tokenizer_revision || '').slice(0, 12))}…</div>`);
      fp.innerHTML = entries.join('');
    }
    const models = Object.values((summary.evaluation || {}).models || {});
    set('stat-models', String(models.length).padStart(2, '0'));
  }

  /* ---------- Scorecards ---------- */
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
    const deploymentPill = (summary.evaluation || {}).deployment_label || t('result.apiPill');
    meta.innerHTML = models.map((m) => `<span class="pill">${esc(m.model)}</span>`).join('') +
      `<span class="pill">${esc(t('result.evalPartitionPill'))}</span><span class="pill">${esc(deploymentPill)}</span>`;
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

  /* ---------- Generic line chart (P2, P3 by context length) ---------- */
  function lineChart(host, models, probe) {
    const series = models.map((m, i) => ({ name: m.model, color: SERIES_COLORS[i % 3], data: ((m.probes || {})[probe] || {}).by_length || [] }))
      .filter((s) => s.data.length);
    if (!series.length) { host.innerHTML = '<p class="example-empty">' + esc(t('chart.noData')) + '</p>'; return; }
    const allL = Array.from(new Set(series.flatMap((s) => s.data.map((d) => d.length)))).sort((a, b) => a - b);
    const W = 560, H = 250, L = 42, R = 28, T = 18, B = 36;
    const xmin = Math.log2(allL[0]), xmax = Math.log2(allL[allL.length - 1]);
    const x = (l) => L + (W - L - R) * (Math.log2(l) - xmin) / (xmax - xmin || 1);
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
    }
    // Direct labels at the right end, staggered so close series do not overlap.
    const ends = series.map((s) => {
      const pts = s.data.map((d) => ({ ...d, cx: x(d.length), cy: y(d.exact_match) }));
      const last = pts[pts.length - 1];
      return { s, last };
    }).sort((a, b) => a.last.cy - b.last.cy);
    let prevY = -Infinity;
    for (const e of ends) {
      const anchor = e.last.cx > W - 120 ? 'end' : 'middle';
      let ly = Math.max(e.last.cy - 9, 12);
      if (ly - prevY < 17) ly = prevY + 17;
      prevY = ly;
      svg += `<text class="direct-label" fill="${e.s.color}" x="${e.last.cx}" y="${ly}" text-anchor="${anchor}">${esc(shortName(e.s.name))} ${e.last.exact_match.toFixed(0)}%</text>`;
    }
    host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t('chart.aria', { probe }))}">${svg}</svg>
      <div class="chart-legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>`;
  }
  function shortName(s) { return s.replace('-Instruct', '').replace('-2507', '').replace('Qwen', 'Qwen '); }

  /* ---------- P4 by repetition count: charts, filters, table ---------- */
  function p4LineChart(hostId, models, metric, ariaKey, tooltipKey) {
    const host = $(hostId);
    if (!host) return;
    const series = models.map((m, i) => ({ name: m.model, color: SERIES_COLORS[i % 3], data: ((m.probes || {}).P4 || {}).by_rep_count || [] }))
      .filter((s) => s.data.length);
    if (!series.length) { host.innerHTML = '<p class="example-empty">' + esc(t('chart.noData')) + '</p>'; return; }
    const allC = Array.from(new Set(series.flatMap((s) => s.data.map((d) => d.count)))).sort((a, b) => a - b);
    const W = 1000, H = 270, L = 42, R = 30, T = 20, B = 36;
    const xmin = Math.log2(allC[0]), xmax = Math.log2(allC[allC.length - 1]);
    const x = (c) => L + (W - L - R) * (Math.log2(c) - xmin) / (xmax - xmin || 1);
    const y = (v) => T + (H - T - B) * (1 - Math.min(100, Math.max(0, v)) / 100);
    let svg = '';
    for (let v = 0; v <= 100; v += 25) {
      svg += `<line class="gridline" x1="${L}" y1="${y(v)}" x2="${W - R}" y2="${y(v)}"/><text class="axis-label" x="${L - 7}" y="${y(v) + 3}" text-anchor="end">${v}</text>`;
    }
    for (const c of allC) svg += `<text class="axis-label" x="${x(c)}" y="${H - 12}" text-anchor="middle">${fmt(c)}</text>`;
    for (const s of series) {
      const pts = s.data.map((d) => ({ ...d, cx: x(d.count), cy: y(d[metric]) }));
      svg += `<path class="series-line" stroke="${s.color}" d="${pts.map((p, i) => (i ? 'L' : 'M') + p.cx.toFixed(1) + ' ' + p.cy.toFixed(1) + ' ').join(' ')}"/>`;
      for (const p of pts) svg += `<circle class="series-point" cx="${p.cx.toFixed(1)}" cy="${p.cy.toFixed(1)}" r="4" fill="${s.color}"><title>${esc(t(tooltipKey, { model: s.name, count: fmt(p.count), value: p[metric], n: fmt(p.n) }))}</title></circle>`;
    }
    host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t(ariaKey))}">${svg}</svg>
      <div class="chart-legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>`;
  }

  function p4Charts(models) {
    p4LineChart('#p4-chart', models, 'exact_sequence_match', 'chart.p4Aria', 'chart.p4Tooltip');
    p4LineChart('#p4-count-chart', models, 'repetition_count_accuracy', 'chart.p4CountAria', 'chart.p4CountTooltip');
  }

  function p4Options(select, values, current) {
    if (!select) return;
    const opts = [`<option value="all">${esc(t('results.p4.all'))}</option>`]
      .concat(values.map((v) => `<option value="${v}">${fmt(v)}</option>`));
    select.innerHTML = opts.join('');
    select.value = current;
  }

  /* Aggregate the 70 count x unit-length cells for one model under a filter. */
  function p4Filtered(p, count, unit) {
    const cells = p.by_count_unit_length || [];
    const want = cells.filter((c) => (count === 'all' || String(c.count) === String(count)) &&
                                     (unit === 'all' || String(c.unit_token_length) === String(unit)));
    let n = 0, truncated = 0;
    const sum = { exact_sequence_match: 0, repetition_count_accuracy: 0, format_validity: 0, completion_rate: 0,
                  mean_output_tokens: 0, mean_expected_tokens: 0, mean_latency_seconds: 0 };
    for (const c of want) {
      n += c.n;
      truncated += c.truncated_n || 0;
      for (const k of Object.keys(sum)) sum[k] += (c[k] || 0) * c.n;
    }
    const out = { n, truncated_n: truncated };
    for (const k of Object.keys(sum)) out[k] = n ? sum[k] / n : null;
    return out;
  }

  function renderP4(summary) {
    const models = Object.values((summary.evaluation || {}).models || {});
    const p4s = models.map((m) => ((m.probes || {}).P4)).filter(Boolean);
    if (!p4s.length) return;
    const counts = Array.from(new Set(p4s.flatMap((p) => (p.by_rep_count || []).map((d) => d.count)))).sort((a, b) => a - b);
    const units = Array.from(new Set(p4s.flatMap((p) => (p.by_unit_length || []).map((d) => d.unit_token_length)))).sort((a, b) => a - b);
    const cSel = $('#p4-count'), uSel = $('#p4-unit');
    if (state.p4Count !== 'all' && !counts.map(String).includes(String(state.p4Count))) state.p4Count = 'all';
    if (state.p4Unit !== 'all' && !units.map(String).includes(String(state.p4Unit))) state.p4Unit = 'all';
    p4Options(cSel, counts, state.p4Count);
    p4Options(uSel, units, state.p4Unit);
    if (cSel) cSel.onchange = () => { state.p4Count = cSel.value; renderP4(summary); };
    if (uSel) uSel.onchange = () => { state.p4Unit = uSel.value; renderP4(summary); };

    const table = $('#p4-table');
    const body = models.map((m, i) => {
      const p = (m.probes || {}).P4 || {};
      const f = p4Filtered(p, state.p4Count, state.p4Unit);
      if (!f.n) return '';
      const cell = (v, digits = 1) => (v == null ? '—' : Number(v).toFixed(digits));
      return `<tr><td class="p4-model"><i style="background:${SERIES_COLORS[i % 3]}"></i>${esc(m.model)}</td>
        <td>${fmt(f.n)}</td><td class="p4-strong">${cell(f.exact_sequence_match)}</td><td>${cell(f.repetition_count_accuracy)}</td>
        <td>${cell(f.format_validity)}</td><td>${cell(f.completion_rate)}</td><td>${cell(f.mean_output_tokens, 0)}</td>
        <td>${cell(f.mean_expected_tokens, 0)}</td><td>${cell(f.mean_latency_seconds, 2)}</td><td>${fmt(Math.round(f.truncated_n || 0))}</td></tr>`;
    }).filter(Boolean).join('');
    const head = `<thead><tr><th>${esc(t('p4table.model'))}</th><th>${esc(t('p4table.n'))}</th><th>${esc(t('p4table.exactSequence'))}</th>
      <th>${esc(t('p4table.countAccuracy'))}</th><th>${esc(t('p4table.formatValidity'))}</th><th>${esc(t('p4table.completion'))}</th>
      <th>${esc(t('p4table.meanTokens'))}</th><th>${esc(t('p4table.meanExpected'))}</th><th>${esc(t('p4table.meanLatency'))}</th><th>${esc(t('p4table.truncated'))}</th></tr></thead>`;
    if (table) table.innerHTML = body ? head + '<tbody>' + body + '</tbody>' : `<tbody><tr><td class="example-empty">${esc(t('results.p4.empty'))}</td></tr></tbody>`;
    const summaryHost = $('#p4-summary');
    if (summaryHost) {
      const label = (state.p4Count === 'all' ? t('results.p4.all') : fmt(state.p4Count) + ' ×') + ' · ' +
                    (state.p4Unit === 'all' ? t('results.p4.all') : t('results.p4.tokens', { n: state.p4Unit }));
      summaryHost.innerHTML = `<span class="pill">${esc(label)}</span>` +
        models.map((m, i) => {
          const f = p4Filtered((m.probes || {}).P4 || {}, state.p4Count, state.p4Unit);
          return f.n ? `<span class="pill">${esc(shortName(m.model))} · ${f.exact_sequence_match?.toFixed(1)}% · n=${fmt(f.n)}</span>` : '';
        }).join('');
    }
    p4Charts(models);
  }

  /* ---------- Walkthrough: one real eval item per probe, prompt + answer + both models ---------- */
  const PROBE_METRIC = { P1: 'exact_match', P2: 'exact_match', P3: 'exact_match', P4: 'exact_sequence_match' };

  function walkPromptLine(line) {
    const kind = line.kind || 'line';
    return `<div class="wl wl-${esc(kind)}">${esc(line.text)}</div>`;
  }

  function walkModelDetail(e, m) {
    const reason = m.finish_reason == null ? '—' : String(m.finish_reason);
    if (m.finish_reason === 'length') return t('walk.detail.length', { max: fmt(m.max_tokens || 0) });
    if (e.probe === 'P4') return t('walk.detail.lines', { lines: fmt(m.output_line_count || 0), reason });
    return t('walk.detail.tokens', { tokens: fmt(m.completion_tokens || 0), reason });
  }

  function renderWalkthrough(examples, summary) {
    const host = $('#walk-list');
    if (!host) return;
    const runs = Object.values((summary.evaluation || {}).models || {});
    host.innerHTML = examples.map((e) => {
      const name = t('probeNames.' + e.probe);
      const prompt = (e.prompt_lines || []).map(walkPromptLine).join('');
      const answers = (e.answer_preview || []).map((x) => `<div>${esc(x)}</div>`).join('');
      const more = e.answer_lines > (e.answer_preview || []).length
        ? `<div class="walk-more">${esc(t('walk.moreLines', { shown: (e.answer_preview || []).length, n: e.answer_lines }))}</div>` : '';
      const models = (e.models || []).map((m) => {
        const cls = m.correct ? 'is-right' : 'is-wrong';
        return `<div class="walk-model ${cls}">
          <div class="walk-model-head"><span class="walk-model-name">${esc(m.name)}</span><span class="walk-verdict">${esc(t(m.correct ? 'walk.correct' : 'walk.wrong'))}</span></div>
          <pre class="walk-output">${esc(m.output_excerpt)}</pre>
          <div class="walk-model-detail">${esc(walkModelDetail(e, m))}</div>
        </div>`;
      }).join('');
      const chips = runs.map((m) => {
        const p = (m.probes || {})[e.probe] || {};
        const v = p[PROBE_METRIC[e.probe]];
        return v == null ? '' : `<span class="walk-overall-chip">${esc(shortName(m.model))} ${Number(v).toFixed(1)}%</span>`;
      }).join('');
      const metric = e.probe === 'P4' ? t('metric.exactSequence') : t('metric.exactMatch');
      const observation = e.probe === 'P4' ? `<p class="walk-meaning" style="margin-top:18px">${esc(t('walk.p4.observation'))}</p>` : '';
      return `<article class="walk-card" data-probe="${esc(e.probe)}">
        <div class="walk-head">
          <span class="walk-id">${esc(e.probe)}</span>
          <h3>${esc(name)}</h3>
          <span class="walk-meta">${esc(t('walk.meta', { id: e.sample_id, n: fmt(e.context_length) }))}</span>
        </div>
        <p class="walk-meaning">${esc(t('walk.' + e.probe.toLowerCase() + '.meaning'))}</p>
        <div class="walk-body">
          <div class="walk-prompt-col">
            <h4>${esc(t('walk.promptLabel'))}</h4>
            <div class="walk-prompt">${prompt}</div>
          </div>
          <div class="walk-answer-col">
            <h4>${esc(t('walk.answerLabel'))}</h4>
            <div class="walk-answer">${answers}${more}</div>
            <h4 class="walk-models-title">${esc(t('walk.modelsLabel'))}</h4>
            <div class="walk-models">${models}</div>
          </div>
        </div>
        ${observation}
        <div class="walk-overall"><span class="walk-overall-label">${esc(t('walk.overall', { n: '6,000', probe: name, metric }))}</span>${chips}</div>
      </article>`;
    }).join('');
  }

  /* ---------- Skill: copy the self-test prompt, score a pasted reply in the browser ---------- */
  const skill = { rows: null, message: null, busy: false };

  function renderSkill() {
    // Copy/scoring feedback is written in the language that was active when it was produced.
    const message = skill.message && skill.message.lang === lang ? skill.message : null;
    const pre = $('#skill-preview');
    if (pre && skillData && !pre.textContent) pre.textContent = skillData.preview || '';
    const meta = $('#skill-preview-meta');
    if (meta && skillData) meta.textContent = t('skill.previewMeta', { chars: fmt(skillData.chat_prompt_chars || 0) });
    const agentPre = $('#skill-agent-preview');
    if (agentPre && skillData && !agentPre.textContent) agentPre.textContent = skillData.agent_prompt_preview || '';
    const status = $('#skill-copy-status');
    if (status) status.textContent = (message && message.where === 'copy') ? t(message.key, message.vars || {}) : '';
    const agentStatus = $('#skill-agent-status');
    if (agentStatus) agentStatus.textContent = (message && message.where === 'agent') ? t(message.key, message.vars || {}) : '';
    renderSkillResults();
  }

  function renderSkillResults() {
    const host = $('#skill-results');
    if (!host) return;
    const status = $('#skill-score-status');
    if (status) status.textContent = (skill.message && skill.message.lang === lang && skill.message.where === 'score') ? t(skill.message.key, skill.message.vars || {}) : '';
    if (status && skill.message && skill.message.lang !== lang) skill.message = null;
    if (!skill.rows) { host.innerHTML = ''; return; }
    const rows = skill.rows;
    const scored = rows.filter((r) => r.status === 'scored');
    const correct = scored.filter((r) => r.correct).length;
    const errors = rows.filter((r) => r.status !== 'scored').length;
    const cards = rows.map((r) => {
      const verdict = r.status !== 'scored' ? 'error' : (r.correct ? 'correct' : 'wrong');
      let detail;
      if (r.status !== 'scored') {
        detail = t('skill.parse.' + r.parse_status);
      } else if (r.probe === 'P4') {
        detail = t(r.correct ? 'skill.detail.exact' : 'skill.detail.notExact') + ' · ' + t('skill.detail.count', {
          v: Number(r.scores.repetition_count_accuracy * 100).toFixed(1),
          f: t(r.scores.format_validity ? 'skill.detail.formatOk' : 'skill.detail.formatBad'),
        });
      } else {
        detail = t(r.correct ? 'skill.detail.exact' : 'skill.detail.notExact');
      }
      const output = r.status === 'scored'
        ? `<pre class="skill-answer">${esc(r.output.length > 400 ? r.output.slice(0, 400) + '…' : r.output)}</pre>` : '';
      return `<div class="skill-result is-${verdict}">
        <div class="skill-result-head"><b>${esc(r.probe)}</b><code>${esc(r.sample_id)}</code><span class="skill-verdict">${esc(t('skill.verdict.' + verdict))}</span></div>
        <div class="skill-result-detail">${esc(detail)}</div>${output}
      </div>`;
    }).join('');
    host.innerHTML = `<p class="skill-summary">${esc(t('skill.score.summary', { correct, scored: scored.length }))}${errors ? ' · ' + esc(t('skill.score.errors', { n: errors })) : ''}</p>
      <div class="skill-result-grid">${cards}</div>`;
  }

  function legacyCopy(text) {
    try {
      const area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.left = '-9999px';
      area.style.top = '0';
      document.body.appendChild(area);
      area.focus();
      area.select();
      const ok = document.execCommand('copy');
      document.body.removeChild(area);
      return ok;
    } catch (e) { return false; }
  }

  async function copyText(text) {
    let copied = false;
    if (window.navigator && navigator.clipboard && navigator.clipboard.writeText) {
      try { await navigator.clipboard.writeText(text); copied = true; } catch (e) { copied = false; }
    }
    if (!copied) copied = legacyCopy(text);
    return copied;
  }

  async function fetchPrompt(which) {
    if (which === 'agent') {
      if (!agentPromptText) {
        const res = await fetch('skills/llm-rtf-quick-check/agent-quick-start.md', { cache: 'no-store' });
        if (!res.ok) throw new Error('agent-quick-start.md → ' + res.status);
        agentPromptText = await res.text();
      }
      return agentPromptText;
    }
    if (!chatPromptText) {
      const res = await fetch('skills/llm-rtf-quick-check/chat-self-test.md', { cache: 'no-store' });
      if (!res.ok) throw new Error('chat-self-test.md → ' + res.status);
      chatPromptText = await res.text();
    }
    return chatPromptText;
  }

  async function copyPrompt(which) {
    if (!window.navigator) { skill.message = { where: which, key: 'skill.copy.failed' }; renderSkill(); return; }
    const button = $(which === 'agent' ? '#skill-agent-copy' : '#skill-copy');
    if (button) button.disabled = true;
    try {
      const text = await fetchPrompt(which);
      if (!(await copyText(text))) throw new Error('clipboard unavailable');
      skill.message = which === 'agent'
        ? { where: 'agent', lang, key: 'skill.agent.copied', vars: { chars: fmt(text.length) } }
        : { where: 'copy', lang, key: 'skill.copy.copied', vars: { chars: fmt(text.length) } };
    } catch (e) {
      console.error(e);
      skill.message = which === 'agent'
        ? { where: 'agent', lang, key: 'skill.agent.failed' }
        : { where: 'copy', lang, key: 'skill.copy.failed' };
    }
    if (button) button.disabled = false;
    renderSkill();
  }

  async function scoreSkillReply() {
    const box = $('#skill-reply');
    if (!box) return;
    const text = box.value;
    if (!text.trim()) { skill.message = { where: 'score', lang, key: 'skill.score.empty' }; renderSkillResults(); return; }
    const scorer = window.LLM_RTF_SKILL;
    if (!scorer) { skill.message = { where: 'score', lang, key: 'skill.score.error' }; renderSkillResults(); return; }
    try {
      if (!skillData || !skillData.items || !skillData.items[0] || !skillData.items[0].scorer) {
        const data = await loadJson('skills/llm-rtf-quick-check/items.json');
        skillData = Object.assign({}, skillData || {}, { items: data.items });
      }
      skill.rows = scorer.scoreChat(text, skillData.items);
      skill.message = null;
    } catch (e) {
      console.error(e);
      skill.message = { where: 'score', lang, key: 'skill.score.error' };
    }
    renderSkillResults();
  }

  function initSkill() {
    const copy = $('#skill-copy');
    if (copy) copy.addEventListener('click', () => copyPrompt('chat'));
    const agentCopy = $('#skill-agent-copy');
    if (agentCopy) agentCopy.addEventListener('click', () => copyPrompt('agent'));
    const score = $('#skill-score');
    if (score) score.addEventListener('click', scoreSkillReply);
    const clear = $('#skill-clear');
    if (clear) clear.addEventListener('click', () => {
      const box = $('#skill-reply');
      if (box) box.value = '';
      skill.rows = null;
      skill.message = null;
      renderSkillResults();
      if (box) box.focus();
    });
    renderSkill();
  }

  function renderData() {
    if (!summaryData) return;
    renderValidation(summaryData);
    renderLengthChart(summaryData);
    renderScorecards(summaryData);
    const models = Object.values((summaryData.evaluation || {}).models || {});
    lineChart($('#p2-chart'), models, 'P2');
    lineChart($('#p3-chart'), models, 'P3');
    renderP4(summaryData);
    renderWalkthrough(walkthroughData, summaryData);
  }

  async function init() {
    applyStatic();
    const toggle = $('#lang-toggle');
    if (toggle) {
      toggle.addEventListener('click', () => setLang(lang === 'en' ? 'zh' : 'en'));
    }
    initSkill();
    try {
      const [summary, walkthrough, skillInfo] = await Promise.all([
        loadJson('data/summary.json'),
        loadJson('data/walkthrough.json'),
        loadJson('data/skill.json').catch(() => null),
      ]);
      summaryData = summary;
      walkthroughData = walkthrough.examples || [];
      if (skillInfo) skillData = Object.assign({}, skillInfo, skillData || {});
      renderData();
      renderSkill();
    } catch (e) {
      console.error(e);
      const meta = $('#result-meta');
      if (meta) meta.innerHTML = '<span class="pill">' + esc(t('result.unavailable')) + '</span>';
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
