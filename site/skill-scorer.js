/* LLM-RTF Quick Check — deterministic in-browser scorers.
   Mirrors .github/skills/llm-rtf-quick-check/quick_eval.py and
   src/llm_rtf/scoring.py (P1–P4). No network access, no dependencies.
   Exposes window.LLM_RTF_SKILL, and module.exports under Node for tests. */
(function (root) {
  'use strict';

  const codePoints = (s) => Array.from(String(s));
  const stripCRLF = (s) => s.replace(/^[\r\n]+/, '').replace(/[\r\n]+$/, '');
  const same = (a, b) => a === b;

  /* Character error rate over Unicode code points (edit distance / len(expected)). */
  function cer(a, b) {
    const A = codePoints(a), B = codePoints(b);
    if (!A.length) return B.length ? 1 : 0;
    let prev = Array.from({ length: B.length + 1 }, (_, j) => j);
    for (let i = 1; i <= A.length; i++) {
      const cur = new Array(B.length + 1);
      cur[0] = i;
      for (let j = 1; j <= B.length; j++) {
        cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (A[i - 1] === B[j - 1] ? 0 : 1));
      }
      prev = cur;
    }
    return prev[B.length] / A.length;
  }

  function p1Exact(sample, output, finishReason) {
    const expected = sample.expected_answer;
    const got = stripCRLF(output);
    const exact = same(got, expected) ? 1 : 0;
    const limit = Math.max(64, codePoints(expected).length * 8);
    return {
      exact_match: exact,
      cer: cer(expected, got),
      valid_output: got.length && codePoints(got).length <= limit ? 1 : 0,
      completion: finishReason !== 'length' ? 1 : 0,
    };
  }

  function p2YesNo(sample, output, finishReason) {
    const expected = sample.expected_answer;
    const raw = output.trim();
    const normalized = raw.replace(/[.!]+$/, '').trim().replace(/^["']+|["']+$/g, '');
    const lower = normalized.toLowerCase();
    const answer = lower === 'yes' ? 'Yes' : lower === 'no' ? 'No' : null;
    const exact = answer === expected ? 1 : 0;
    return {
      exact_match: exact,
      valid_answer: answer !== null ? 1 : 0,
      invalid_output: answer !== null ? 0 : 1,
      expected_answer_match: exact,
      completion: finishReason !== 'length' ? 1 : 0,
    };
  }

  function p3Retrieval(sample, output, finishReason) {
    const expected = sample.expected_answer;
    const values = (sample.metadata && sample.metadata.expected_values) || [expected];
    const got = output.trim();
    const exact = same(got, expected) ? 1 : 0;
    const parts = got.split(/,|\s+/).map((p) => p.trim()).filter(Boolean);
    const hits = values.length === 1
      ? [same(got, values[0]) ? 1 : 0]
      : values.map((v, i) => (i < parts.length && parts[i] === v ? 1 : 0));
    const multi = hits.length ? hits.reduce((a, b) => a + b, 0) / hits.length : 0;
    return {
      exact_match: exact,
      retrieval_accuracy: exact,
      multi_target_accuracy: multi,
      invalid_output: got ? 0 : 1,
      cer: cer(expected, got),
      completion: finishReason !== 'length' ? 1 : 0,
    };
  }

  function p4Repetition(sample, output, finishReason) {
    const md = sample.metadata || {};
    const expected = sample.expected_answer;
    const count = md.repetition_count;
    const structure = md.structure;
    let unit = md.unit;
    if (!unit) {
      if (structure === 'delimited') unit = expected.split('\n')[0].replace(/^\d+\.\s*/, '');
      else if (structure === 'line_by_line') unit = expected.split('\n')[0];
      else { const parts = expected.split(md.separator_text); unit = parts.length ? parts[0] : expected; }
    }
    const got = stripCRLF(output);
    let countOk;
    let formatValid;
    const sequenceOk = same(got, expected) ? 1 : 0;
    if (structure === 'delimited') {
      const lines = got.split('\n').filter((ln) => ln.trim().length);
      const numbered = lines.filter((ln) => /^\s*\d+\.\s+/.test(ln));
      countOk = numbered.filter((ln, i) => new RegExp('^\\s*' + (i + 1) + '\\.\\s+').test(ln)).length;
      formatValid = numbered.length === lines.length ? 1 : 0;
    } else {
      countOk = unit ? got.split(unit).length - 1 : 0;
      formatValid = sequenceOk;
    }
    return {
      exact_sequence_match: sequenceOk,
      repetition_count_accuracy: count ? Math.min(countOk, count) / count : 0,
      completion: finishReason !== 'length' ? 1 : 0,
      format_validity: formatValid,
      repetition_error_rate: 1 - sequenceOk,
    };
  }

  const SCORERS = {
    p1_exact: p1Exact,
    p2_yes_no: p2YesNo,
    p3_retrieval: p3Retrieval,
    p4_repetition: p4Repetition,
  };

  function scoreItem(item, output, finishReason) {
    const scores = SCORERS[item.scorer](item, String(output), finishReason == null ? null : finishReason);
    scores.correct = scores[item.probe === 'P4' ? 'exact_sequence_match' : 'exact_match'] === 1;
    return scores;
  }

  const MARKER_RE = /^\s*<<<(RTF-P[1-4]-\d{5})>>>\s*$/;
  const END_RE = /^\s*<<<END>>>\s*$/;

  /* Split a chat reply into one block per sample. Text outside blocks is ignored.
     A block opens on a line <<<SAMPLE_ID>>> and closes on a line <<<END>>>. */
  function parseChatReply(text, items) {
    const ids = items.map((it) => it.sample_id);
    const blocks = {};
    ids.forEach((id) => { blocks[id] = []; });
    const unclosed = [];
    let openId = null;
    let buf = [];
    for (const line of String(text).split(/\r\n|\r|\n/)) {
      const m = MARKER_RE.exec(line);
      if (m) {
        if (openId !== null) { unclosed.push(openId); openId = null; buf = []; }
        const sid = m[1];
        if (Object.prototype.hasOwnProperty.call(blocks, sid)) {
          blocks[sid].push('');
          openId = sid;
          buf = [];
        } else {
          openId = null;
        }
        continue;
      }
      if (END_RE.test(line)) {
        if (openId !== null) {
          blocks[openId][blocks[openId].length - 1] = buf.join('\n');
          openId = null;
          buf = [];
        }
        continue;
      }
      if (openId !== null) buf.push(line);
    }
    if (openId !== null) unclosed.push(openId);

    const out = {};
    for (const sid of ids) {
      const found = blocks[sid];
      if (unclosed.indexOf(sid) !== -1) {
        out[sid] = { output: '', status: 'unclosed', note: 'marker found but no <<<END>>> line followed it' };
      } else if (found.length > 1) {
        out[sid] = { output: '', status: 'duplicate', note: found.length + ' blocks for this sample; exactly one is required' };
      } else if (found.length === 1) {
        out[sid] = { output: found[0], status: 'ok', note: '' };
      } else {
        out[sid] = { output: '', status: 'missing', note: 'no <<<' + sid + '>>> block found' };
      }
    }
    return out;
  }

  function scoreChat(text, items) {
    const parsed = parseChatReply(text, items);
    return items.map((it) => {
      const p = parsed[it.sample_id];
      const row = {
        sample_id: it.sample_id,
        probe: it.probe,
        status: p.status === 'ok' ? 'scored' : 'error',
        parse_status: p.status,
        parse_note: p.note,
        correct: null,
        finish_reason: null,
        output: p.output,
        error: p.status === 'ok' ? null : p.note,
        scores: {},
      };
      if (p.status === 'ok') {
        row.scores = scoreItem(it, p.output, null);
        row.correct = row.scores.correct;
        if (p.output.indexOf('```') !== -1) row.parse_note = 'answer contains a code fence; left as written (scored as-is)';
      }
      return row;
    });
  }

  const api = {
    cer, p1Exact, p2YesNo, p3Retrieval, p4Repetition,
    scoreItem, parseChatReply, scoreChat,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.LLM_RTF_SKILL = api;
})(typeof window !== 'undefined' ? window : globalThis);
