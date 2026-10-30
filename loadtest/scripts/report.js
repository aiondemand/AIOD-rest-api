// HTML report of a run, rendered from the same data as summary.json. The page
// is self-contained (no external scripts, styles or fonts), so it opens from
// a CI artifact or a local folder.
//
// Plain JavaScript without k6 imports, so that an existing summary.json can
// also be rendered with Node:
//
//   node -e "import('./loadtest/scripts/report.js').then((r) => process.stdout.write(
//     r.renderReport(JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8')))))" \
//     loadtest-results/summary.json > loadtest-results/report.html

const LABELS = {
  http_req_duration: 'Latency',
  http_req_failed: 'Failed requests',
  checks: 'Checks',
  dropped_iterations: 'Dropped sessions',
};

const OPERATORS = { '<': '&lt;', '<=': '&le;', '>': '&gt;', '>=': '&ge;', '==': '=', '===': '=', '!=': '&ne;' };

const DASH = '&ndash;';

function esc(value) {
  return String(value).replace(/[<>&'"]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', "'": '&#39;', '"': '&quot;' })[c]);
}

function int(n) {
  return n === undefined || n === null ? DASH : String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

function ms(v) {
  if (v === undefined || v === null) return DASH;
  if (v < 1000) return `${Math.round(v)} ms`;
  return `${(v / 1000).toFixed(v < 10000 ? 2 : 1)} s`;
}

function pct(rate) {
  if (rate === undefined || rate === null) return DASH;
  const p = rate * 100;
  if (p === 0 || p === 100) return `${p}%`;
  return `${p.toFixed(p < 1 || p > 99 ? 2 : 1)}%`;
}

function bytes(n) {
  if (n === undefined) return DASH;
  return n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.round(n / 1e3)} kB`;
}

function elapsed(msValue) {
  if (msValue === undefined) return DASH;
  const s = Math.round(msValue / 1000);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const two = (n) => String(n).padStart(2, '0');
  return h ? `${h}h ${two(m)}m` : `${m}m ${two(s % 60)}s`;
}

// 'http_req_duration{phase:test,ep:list}' -> {base: 'http_req_duration', tags: {phase: 'test', ep: 'list'}}
function parseMetric(name) {
  const m = /^([a-z_]+)(?:\{(.*)\})?$/.exec(name);
  const tags = {};
  if (m && m[2]) {
    for (const pair of m[2].split(',')) {
      const i = pair.indexOf(':');
      tags[pair.slice(0, i)] = pair.slice(i + 1);
    }
  }
  return { base: m ? m[1] : name, tags };
}

function metricLabel(name) {
  const { base, tags } = parseMetric(name);
  const parts = [];
  if (tags.ep) parts.push(tags.ep);
  if (tags.stage) parts.push(`${tags.stage} stage`);
  const label = esc(LABELS[base] || base);
  return parts.length ? `${label} &middot; ${esc(parts.join(', '))}` : label;
}

// 'p(95)<2000' -> {agg: 'p(95)', op: '<', value: 2000}
function parseExpression(expression) {
  const m = /^\s*([a-z]+(?:\(\d+(?:\.\d+)?\))?)\s*(<=|>=|===|==|!=|<|>)\s*(-?[\d.]+)\s*$/.exec(expression);
  return m ? { agg: m[1], op: m[2], value: Number(m[3]) } : null;
}

function formatAgg(agg, value) {
  if (agg === 'rate') return pct(value);
  if (agg === 'count') return int(value);
  return ms(value);
}

function condition(expression) {
  const e = parseExpression(expression);
  if (!e) return esc(expression);
  const prefix = e.agg === 'rate' || e.agg === 'count' ? '' : `${esc(e.agg.replace(/[()]/g, ''))} `;
  return `${prefix}${OPERATORS[e.op]} ${formatAgg(e.agg, e.value)}`;
}

function observed(report, threshold) {
  const e = parseExpression(threshold.expression);
  const values = report.metrics[threshold.metric];
  if (!e || !values || values[e.agg] === undefined) return DASH;
  return formatAgg(e.agg, values[e.agg]);
}

// Names of the `ep` or `stage` sub-metrics, in the order the test defines them.
function tagValues(report, tag, listed) {
  if (listed && listed.length) return listed;
  const found = [];
  const pattern = new RegExp(`^http_req_duration\\{phase:test,${tag}:([a-z_]+)\\}$`);
  for (const name of Object.keys(report.metrics)) {
    const m = pattern.exec(name);
    if (m) found.push(m[1]);
  }
  return found;
}

function latencyLimit(report, ep) {
  for (const t of report.thresholds) {
    const { base, tags } = parseMetric(t.metric);
    const e = parseExpression(t.expression);
    if (base === 'http_req_duration' && tags.ep === ep && e && e.agg === 'p(95)' && e.op[0] === '<') {
      return { value: e.value, stage: tags.stage };
    }
  }
  return null;
}

function badge(ok, yes, no) {
  return `<span class="badge ${ok ? 'good' : 'bad'}">${ok ? yes : no}</span>`;
}

function tile(label, value, detail, tone) {
  return `<div class="tile${tone ? ` ${tone}` : ''}"><div class="tile-label">${label}</div>` +
    `<div class="tile-value">${value}</div><div class="tile-detail">${detail || '&nbsp;'}</div></div>`;
}

function section(title, intro, body) {
  return `<section><h2>${title}</h2>${intro ? `<p class="intro">${intro}</p>` : ''}${body}</section>`;
}

function tableHtml(head, rows) {
  const th = head.map((h) => `<th${h.num ? ' class="num"' : ''}>${h.label}</th>`).join('');
  return `<div class="table-wrap"><table><thead><tr>${th}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
}

function verdict(report) {
  const failed = report.thresholds.filter((t) => !t.ok);
  if (!report.thresholds.length) return 'No thresholds were defined.';
  if (!failed.length) return `All ${report.thresholds.length} thresholds passed.`;
  return `${failed.length} of ${report.thresholds.length} thresholds failed: ` +
    `${failed.map((t) => metricLabel(t.metric)).join('; ')}.`;
}

function tiles(report, stages) {
  const m = report.metrics;
  const failed = m['http_req_failed{phase:test}'];
  // For a Rate metric, `passes` counts true values, i.e. failed requests.
  const requests = failed ? failed.passes + failed.fails : m.http_reqs && m.http_reqs.count;
  const latency = m['http_req_duration{phase:test}'] ||
    (stages.length === 1 ? m[`http_req_duration{phase:test,stage:${stages[0]}}`] : undefined);
  const checks = m['checks{phase:test}'];
  const dropped = m.dropped_iterations;
  return [
    tile('Requests', int(requests), 'sent during the test'),
    tile('Failed', failed ? pct(failed.rate) : DASH, failed ? `${int(failed.passes)} requests` : '',
      failed && failed.passes ? 'bad' : ''),
    tile('Latency p95', latency ? ms(latency['p(95)']) : DASH, latency ? `median ${ms(latency.med)}` : ''),
    tile('Checks passed', checks ? pct(checks.rate) : DASH, checks ? `${int(checks.fails)} failed` : '',
      checks && checks.fails ? 'bad' : ''),
    tile('Sessions', int(m.iterations && m.iterations.count),
      dropped && dropped.count ? `${int(dropped.count)} dropped` : 'visitor journeys run', dropped && dropped.count ? 'bad' : ''),
    tile('Data received', bytes(m.data_received && m.data_received.count), ''),
  ].join('');
}

function thresholdSection(report) {
  if (!report.thresholds.length) return '';
  const rows = report.thresholds
    .slice()
    .sort((a, b) => Number(a.ok) - Number(b.ok))
    .map((t) => `<tr class="${t.ok ? '' : 'row-bad'}"><td>${badge(t.ok, 'PASS', 'FAIL')}</td>` +
      `<td>${metricLabel(t.metric)}<div class="sub">${esc(t.metric)}</div></td>` +
      `<td class="num">${condition(t.expression)}</td><td class="num">${observed(report, t)}</td></tr>`);
  return section('Thresholds', 'The pass/fail criteria of this profile. Failed ones are listed first.',
    tableHtml([{ label: 'Result' }, { label: 'Measure' }, { label: 'Required', num: true }, { label: 'Measured', num: true }], rows));
}

function latencyRows(report, keys, tag, withLimits) {
  const rows = [];
  for (const key of keys) {
    const d = report.metrics[`http_req_duration{phase:test,${tag}:${key}}`];
    const f = report.metrics[`http_req_failed{phase:test,${tag}:${key}}`];
    if (d && d.count) rows.push({ key, d, f, limit: withLimits ? latencyLimit(report, key) : null });
  }
  return rows;
}

function latencyTable(rows, firstColumn) {
  const scale = Math.max(1, ...rows.map((r) => Math.max(r.d['p(95)'] || 0, r.limit ? r.limit.value : 0))) * 1.05;
  const anyLimit = rows.some((r) => r.limit);
  const html = rows.map((r) => {
    const p95 = r.d['p(95)'] || 0;
    const over = r.limit && p95 >= r.limit.value;
    const marker = r.limit ? `<span class="limit" style="left:${((r.limit.value / scale) * 100).toFixed(1)}%"></span>` : '';
    const limitText = r.limit ? `${ms(r.limit.value)}${r.limit.stage ? ` <span class="sub-inline">(${esc(r.limit.stage)})</span>` : ''}` : DASH;
    const failedCount = r.f ? r.f.passes : 0;
    return `<tr class="${over || failedCount ? 'row-bad' : ''}"><td>${esc(r.key)}</td>` +
      `<td class="num">${int(r.d.count)}</td>` +
      `<td class="num${failedCount ? ' text-bad' : ''}">${r.f ? `${pct(r.f.rate)}${failedCount ? ` <span class="sub-inline">(${int(failedCount)})</span>` : ''}` : DASH}</td>` +
      `<td class="num">${ms(r.d.med)}</td><td class="num${over ? ' text-bad' : ''}">${ms(r.d['p(95)'])}</td>` +
      `<td class="num">${ms(r.d['p(99)'])}</td><td class="num">${ms(r.d.max)}</td>` +
      (anyLimit ? `<td class="num">${limitText}</td>` : '') +
      `<td class="bar-cell"><div class="bar"><span class="fill${over ? ' over' : ''}" style="width:${((p95 / scale) * 100).toFixed(1)}%"></span>${marker}</div></td></tr>`;
  });
  const head = [
    { label: firstColumn }, { label: 'Requests', num: true }, { label: 'Failed', num: true },
    { label: 'Median', num: true }, { label: 'p95', num: true }, { label: 'p99', num: true }, { label: 'Max', num: true },
  ];
  if (anyLimit) head.push({ label: 'p95 limit', num: true });
  head.push({ label: 'p95 vs limit' });
  return tableHtml(head, html);
}

function endpointSection(report) {
  const rows = latencyRows(report, tagValues(report, 'ep', report.endpoints), 'ep', true);
  if (!rows.length) return '';
  return section('Endpoints',
    'All requests sent during the test, grouped by endpoint. The bar shows p95 latency; the vertical line is the p95 limit.',
    latencyTable(rows, 'Endpoint'));
}

function stageSection(report, stages) {
  if (stages.length < 2) return '';
  const rows = latencyRows(report, stages, 'stage', false);
  if (!rows.length) return '';
  return section('Stages', 'The same requests, grouped by the phase of the profile they were sent in.', latencyTable(rows, 'Stage'));
}

function checkSection(report) {
  if (!report.checks || !report.checks.length) return '';
  const test = report.checks.filter((c) => c.group !== 'setup');
  const setup = report.checks.filter((c) => c.group === 'setup');
  const order = (a, b) => b.fails - a.fails || a.group.localeCompare(b.group) || a.check.localeCompare(b.check);
  const row = (c, judged) => {
    const total = c.passes + c.fails;
    return `<tr class="${c.fails && judged ? 'row-bad' : ''}"><td>${esc(c.group || '(none)')}</td><td>${esc(c.check)}</td>` +
      `<td class="num">${int(c.passes)}</td><td class="num${c.fails && judged ? ' text-bad' : ''}">${int(c.fails)}</td>` +
      `<td class="num">${total ? pct(c.passes / total) : DASH}</td></tr>`;
  };
  const rows = test.sort(order).map((c) => row(c, true)).concat(setup.sort(order).map((c) => row(c, false)));
  return section('Checks',
    'Assertions on each response, per journey. Failing checks are listed first; setup checks (collecting test data) are not judged.',
    tableHtml([{ label: 'Journey' }, { label: 'Check' }, { label: 'Passed', num: true }, { label: 'Failed', num: true }, { label: 'Pass rate', num: true }], rows));
}

function setupSection(report) {
  const s = report.setup;
  if (!s || !s.types) return '';
  const rows = Object.keys(s.types).map((type) => {
    const t = s.types[type];
    const platforms = Object.keys(t.platforms || {})
      .sort((a, b) => t.platforms[b] - t.platforms[a])
      .map((p) => `${esc(p)} ${int(t.platforms[p])}`)
      .join(' &middot; ');
    return `<tr><td>${esc(type)}</td><td class="num">${int(t.total)}</td><td class="num">${int(t.pool)}</td><td>${platforms}</td></tr>`;
  });
  const notes = [];
  if (s.unopenable && s.unopenable.length) {
    notes.push(`<p class="note">Not opened, because the API rejects them in <code>GET /platforms/{platform}/{type}/{id}</code>: ` +
      `${s.unopenable.map((p) => `<code>${esc(p)}</code>`).join(', ')}.</p>`);
  }
  return section('Test data',
    `Published assets per type, and the sample the test opened assets from${s.terms ? `; plus ${int(s.terms)} search terms` : ''}.`,
    tableHtml([{ label: 'Type' }, { label: 'Published', num: true }, { label: 'Sample', num: true }, { label: 'Platforms' }], rows) + notes.join(''));
}

const STYLE = `
:root{--bg:#f6f6f3;--surface:#fff;--text:#1c1c1a;--muted:#6a6a64;--border:#e2e1dc;--accent:#3a6bd4;--track:#ecebe6;
--good:#1d7348;--good-soft:#e0f1e7;--bad:#b3261e;--bad-soft:#fbe5e2;--row-bad:#fdf3f1}
@media (prefers-color-scheme:dark){:root{--bg:#131312;--surface:#1c1c1a;--text:#ecebe6;--muted:#a2a19a;--border:#31312d;
--accent:#7ea3f2;--track:#2a2a27;--good:#62c48f;--good-soft:#1a3125;--bad:#f2786e;--bad-soft:#3b1e1b;--row-bad:#261a18}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1120px;margin:0 auto;padding:32px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:flex-start;justify-content:space-between;margin-bottom:8px}
header>div{flex:1 1 320px;min-width:0}
h1{margin:0;font-size:24px;font-weight:650;letter-spacing:-.01em}
h2{margin:0 0 4px;font-size:17px;font-weight:650}
.meta{margin:6px 0 0;color:var(--muted);font-size:13px;display:flex;flex-wrap:wrap;gap:4px 16px}
.meta code{font-size:12px}
.verdict{margin:16px 0 24px;padding:12px 16px;border-radius:8px;border:1px solid var(--border);background:var(--surface)}
.verdict.bad{border-color:transparent;background:var(--bad-soft)}
.verdict.good{border-color:transparent;background:var(--good-soft)}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:700;letter-spacing:.04em}
.badge.good{background:var(--good-soft);color:var(--good)}
.badge.bad{background:var(--bad-soft);color:var(--bad)}
.badge.big{font-size:14px;padding:6px 14px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:32px}
.tile{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:12px 14px}
.tile-label{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.05em}
.tile-value{font-size:24px;font-weight:650;font-variant-numeric:tabular-nums;margin-top:2px}
.tile-detail{color:var(--muted);font-size:13px}
.tile.bad .tile-value{color:var(--bad)}
section{margin-top:32px}
.intro{margin:0 0 12px;color:var(--muted);font-size:14px}
.table-wrap{overflow-x:auto;background:var(--surface);border:1px solid var(--border);border-radius:8px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:8px 12px;text-align:left;border-bottom:1px solid var(--border);vertical-align:top;white-space:nowrap}
th{color:var(--muted);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
tbody tr:last-child td{border-bottom:0}
.num{text-align:right;font-variant-numeric:tabular-nums}
.row-bad{background:var(--row-bad)}
.text-bad{color:var(--bad);font-weight:600}
.sub{color:var(--muted);font-size:12px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;white-space:normal;word-break:break-all}
.sub-inline{color:var(--muted);font-weight:400;font-size:12px}
.bar-cell{width:22%;min-width:140px;vertical-align:middle}
.bar{position:relative;height:8px;border-radius:4px;background:var(--track)}
.fill{position:absolute;left:0;top:0;bottom:0;border-radius:4px;background:var(--accent)}
.fill.over{background:var(--bad)}
.limit{position:absolute;top:-4px;bottom:-4px;width:2px;margin-left:-1px;background:var(--text);opacity:.55}
.note{margin:10px 0 0;font-size:13px;color:var(--muted)}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.92em}
footer{margin-top:40px;color:var(--muted);font-size:13px;border-top:1px solid var(--border);padding-top:16px}
footer p{margin:4px 0}
`;

export function renderReport(report) {
  const stages = tagValues(report, 'stage', (report.stages || []).map((s) => s.stage));
  const finished = report.finishedAt ? report.finishedAt.replace('T', ' ').replace(/\.\d+Z$/, ' UTC') : DASH;
  const title = `AIoD load test: ${esc(report.profile)}`;
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title} &middot; ${esc(report.runId)}</title><style>${STYLE}</style></head>
<body><main>
<header><div><h1>${title}</h1>
<div class="meta"><span>Run <code>${esc(report.runId)}</code></span><span>Finished ${esc(finished)}</span>
<span>Duration ${elapsed(report.testRunDurationMs)}</span>${stages.length ? `<span>Stages: ${esc(stages.join(', '))}</span>` : ''}
<span>Target <code>${esc(report.baseUrl)}</code></span></div></div>
<span class="badge big ${report.passed ? 'good' : 'bad'}">${report.passed ? 'PASSED' : 'FAILED'}</span></header>
<div class="verdict ${report.passed ? 'good' : 'bad'}">${verdict(report)}</div>
<div class="tiles">${tiles(report, stages)}</div>
${thresholdSection(report)}
${endpointSection(report)}
${stageSection(report, stages)}
${checkSection(report)}
${setupSection(report)}
<footer><p>Median: half of the requests were faster. p95 and p99: 95% and 99% of the requests were faster.
Requests made while collecting test data (setup) are not counted, except under Checks and Test data.</p>
<p>Generated by <code>loadtest/scripts/report.js</code> from the run's <code>summary.json</code>.</p></footer>
</main></body></html>
`;
}
