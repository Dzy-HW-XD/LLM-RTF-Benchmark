/* LLM-RTF Benchmark — reads only lightweight aggregate JSON (no dataset records). */
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n) => Number(n).toLocaleString('en-US');
  const PROBE_NAMES = { P1: 'Rare Token', P2: 'Binary Decision', P3: 'Retrieval', P4: 'Repetition' };
  const COLORS = { P1: '#1f5c43', P2: '#18201c', P3: '#345c8a', P4: '#d97745' };

  let DATA = null;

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
      return `<div class="length-col" title="${Lbl(b.L)} tokens · ${fmt(b.total)} samples">
        <div class="len-total">${fmt(b.total)}</div>
        <div class="bar" style="height:${h.toFixed(0)}px">${segs}</div>
        <div class="len-label">${Lbl(b.L)}</div></div>`;
    }).join('') + '<div class="length-key" style="grid-column:1/-1">' +
      ['P1', 'P2', 'P3', 'P4'].map((p) => `<span><i style="background:${COLORS[p]}"></i>${p} · ${PROBE_NAMES[p]}</span>`).join('') +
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
  }

  function metricValue(m, probe) {
    if (!m) return null;
    if (probe === 'P1') return m.exact_match;
    if (probe === 'P2') return m.exact_match;
    if (probe === 'P3') return m.exact_match;
    return m.exact_sequence_match;
  }
  function metricLabel(probe) { return probe === 'P4' ? 'exact sequence' : 'exact match'; }

  function renderScorecards(summary) {
    const host = $('#scorecards');
    const runs = (summary.evaluation || {}).models || {};
    const models = Object.values(runs);
    const meta = $('#result-meta');
    if (!models.length) {
      host.innerHTML = '<p class="example-empty">Evaluation results are not available in this build.</p>';
      return;
    }
    meta.innerHTML = models.map((m) => `<span class="pill">${esc(m.model)}</span>`).join('') +
      '<span class="pill">test split · greedy · temperature 0</span><span class="pill">vLLM 0.29.0</span>';
    host.innerHTML = ['P1', 'P2', 'P3', 'P4'].map((probe) => {
      const rows = models.map((m) => {
        const p = (m.probes || {})[probe];
        if (!p) return '';
        const val = metricValue(p, probe);
        const sub = probe === 'P2' ? `valid answer ${p.valid_answer_rate?.toFixed(1)}% · n=${fmt(p.n)}`
          : probe === 'P1' ? `CER ${p.cer?.toFixed(3)} · n=${fmt(p.n)}`
          : probe === 'P3' ? `multi-target ${p.multi_target_accuracy?.toFixed(1)}% · n=${fmt(p.n)}`
          : `count acc ${p.repetition_count_accuracy?.toFixed(1)}% · n=${fmt(p.n)}`;
        return `<div class="sc-model">${esc(m.model)}</div>
          <div class="sc-value">${val == null ? '—' : val.toFixed(1)}<small>%</small></div>
          <div class="sc-sub">${sub}</div>`;
      }).join('<div class="sc-divider"></div>');
      const totalN = models.reduce((a, m) => a + (((m.probes || {})[probe] || {}).n || 0), 0);
      return `<article class="scorecard"><div class="sc-top"><span>${probe}</span><span>${metricLabel(probe)}</span></div>
        <h3>${PROBE_NAMES[probe]}</h3>${rows}<div class="sc-divider"></div><div class="sc-sub">${fmt(totalN)} evaluated responses</div></article>`;
    }).join('');
  }

  function lineChart(host, models, probe) {
    const series = models.map((m, i) => ({ name: m.model, color: ['#1f5c43', '#d97745', '#345c8a'][i % 3], data: ((m.probes || {})[probe] || {}).by_length || [] }))
      .filter((s) => s.data.length);
    if (!series.length) { host.innerHTML = '<p class="example-empty">No data</p>'; return; }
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
      for (const p of pts) svg += `<circle class="series-point" cx="${p.cx.toFixed(1)}" cy="${p.cy.toFixed(1)}" r="4" fill="${s.color}"><title>${esc(s.name)} · ${Lbl(p.length)}: ${p.exact_match}% (n=${p.n})</title></circle>`;
      const last = pts[pts.length - 1];
      svg += `<text class="direct-label" fill="${s.color}" x="${last.cx}" y="${last.cy - 10}" text-anchor="${last.cx > W - 120 ? 'end' : 'middle'}">${esc(shortName(s.name))} ${last.exact_match.toFixed(0)}%</text>`;
    }
    host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${probe} exact match by context length">${svg}</svg>
      <div class="chart-legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>`;
  }
  function shortName(s) { return s.replace('-Instruct', '').replace('-2507', '').replace('Qwen', 'Qwen '); }

  function renderExamples(examples) {
    const tabs = $('#example-tabs'), grid = $('#example-grid');
    if (!tabs || !grid) return;
    const probes = ['P1', 'P2', 'P3', 'P4'];
    tabs.innerHTML = probes.map((p, i) => `<button role="tab" aria-selected="${i === 0}" data-probe="${p}">${p} · ${PROBE_NAMES[p]}</button>`).join('');
    function show(p) {
      $$('#example-tabs button').forEach((b) => b.setAttribute('aria-selected', b.dataset.probe === p));
      const items = examples.filter((e) => e.probe === p);
      grid.innerHTML = items.map((e) => {
        if (p === 'P1') {
          return `<article class="example-card"><div class="ex-top"><span>${esc(e.sample_id)}</span><span>${e.context_length} tok</span></div>
            <div class="ex-target">${esc(e.target)}</div>
            <p class="ex-question">Reproduce the marked target string exactly.</p>
            <div class="ex-meta"><span>${esc(e.char_type)}</span><span>${e.target_token_length} token${e.target_token_length > 1 ? 's' : ''}</span><span>${esc(e.task_form)}</span><span>pos ${e.position_label}</span></div></article>`;
        }
        if (p === 'P2') {
          return `<article class="example-card"><div class="ex-top"><span>${esc(e.sample_id)}</span><span>${e.context_length} tok</span></div>
            <div class="ex-target" style="font-family:var(--sans);font-size:17px;line-height:1.45">${esc(e.question)}</div>
            <p class="ex-question"><code>${esc(e.evidence)}</code></p>
            <div class="ex-meta"><span>${esc(e.task_type)}</span><span>${esc(e.complexity)}</span><span>${esc(e.distractor_level)} distractors</span><span>answer ${esc(e.answer)}</span></div></article>`;
        }
        if (p === 'P3') {
          return `<article class="example-card"><div class="ex-top"><span>${esc(e.sample_id)}</span><span>${e.context_length} tok</span></div>
            <div class="ex-target" style="font-size:15px;font-family:var(--mono);line-height:1.5">${esc(e.record)}</div>
            <p class="ex-question">${esc(e.question)}</p>
            <div class="ex-meta"><span>${esc(e.retrieval_form)}</span><span>${e.expected_values.length} target${e.expected_values.length > 1 ? 's' : ''}</span></div></article>`;
        }
        return `<article class="example-card"><div class="ex-top"><span>${esc(e.sample_id)}</span><span>${e.count} × ${esc(e.unit_type)}</span></div>
          <div class="ex-target" style="font-size:19px">${esc(e.unit)}</div>
          <p class="ex-question">Repeat exactly ${e.count} times · ${esc(e.structure)} · ${esc(e.unit_type)} unit (${e.separator_text === '\n' ? 'newline' : e.separator_text === ' ' ? 'space' : esc(e.separator_text)})</p>
          <div class="ex-meta"><span>${esc(e.structure)}</span><span>${esc(e.unit_type)}</span><span>${esc(e.unit_token_length || '')} tokens</span></div></article>`;
      }).join('');
    }
    tabs.addEventListener('click', (ev) => {
      const b = ev.target.closest('button[data-probe]');
      if (b) show(b.dataset.probe);
    });
    show('P1');
  }

  async function init() {
    try {
      const [summary, examples] = await Promise.all([loadJson('data/summary.json'), loadJson('data/examples.json')]);
      DATA = summary;
      renderValidation(summary);
      renderLengthChart(summary);
      renderScorecards(summary);
      const models = Object.values((summary.evaluation || {}).models || {});
      lineChart($('#p2-chart'), models, 'P2');
      lineChart($('#p3-chart'), models, 'P3');
      renderExamples(examples.examples || []);
      const sw = summary.publication || {};
      if (sw.swarm_reference) {
        const link = $('#swarm-link');
        link.href = sw.gateway_url || ('https://gateway.ethswarm.org/bzz/' + sw.swarm_reference + '/');
        link.textContent = 'Swarm · ' + sw.swarm_reference.slice(0, 10) + '…';
        link.target = '_blank'; link.rel = 'noopener';
      }
    } catch (e) {
      console.error(e);
      const meta = $('#result-meta');
      if (meta) meta.innerHTML = '<span class="pill">data not available in this build</span>';
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
