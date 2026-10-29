// End-of-test report.
//
// Printed to stdout: a readable summary, then two machine-readable lines that
// the CI job extracts from the pod logs (the pod's filesystem is gone once it
// has finished):
//   K6_SUMMARY_JSON <json>
//   K6_JUNIT_B64 <base64 JUnit XML, one test case per threshold>

import encoding from 'k6/encoding';
import { BASE_URL, PROFILE, config } from './config.js';
import { ENDPOINTS, TRACKING, timelineFor } from './profiles.js';

function metric(data, name) {
  return data.metrics[name] ? data.metrics[name].values : undefined;
}

function ms(value) {
  return value === undefined ? '-' : `${Math.round(value)}`;
}

function pct(value) {
  return value === undefined ? '-' : `${(value * 100).toFixed(2)}%`;
}

function pad(value, width) {
  const s = String(value);
  return s.length >= width ? s : s + ' '.repeat(width - s.length);
}

function table(title, rows, keyOf) {
  const header = `${pad(title, 14)}${pad('requests', 10)}${pad('failed', 10)}${pad('median', 9)}${pad('p95', 9)}${pad('p99', 9)}max (ms)`;
  const lines = [header];
  for (const row of rows) {
    const duration = metric(row.data, `http_req_duration{phase:test,${keyOf}:${row.key}}`);
    const failed = metric(row.data, `http_req_failed{phase:test,${keyOf}:${row.key}}`);
    if (!duration || !duration.count) continue;
    lines.push(
      pad(row.key, 14) +
        pad(duration.count, 10) +
        pad(pct(failed && failed.rate), 10) +
        pad(ms(duration.med), 9) +
        pad(ms(duration['p(95)']), 9) +
        pad(ms(duration['p(99)']), 9) +
        ms(duration.max),
    );
  }
  return lines.join('\n');
}

function thresholdResults(data) {
  const results = [];
  for (const name of Object.keys(data.metrics)) {
    const thresholds = data.metrics[name].thresholds || {};
    for (const expression of Object.keys(thresholds)) {
      if (TRACKING.includes(expression)) continue;
      results.push({ metric: name, expression, ok: thresholds[expression].ok });
    }
  }
  return results.sort((a, b) => a.metric.localeCompare(b.metric));
}

function xmlEscape(s) {
  return String(s).replace(/[<>&'"]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', "'": '&apos;', '"': '&quot;' })[c]);
}

function junit(results) {
  const failures = results.filter((r) => !r.ok).length;
  const cases = results
    .map((r) => {
      const name = xmlEscape(`${r.metric} ${r.expression}`);
      const failure = r.ok ? '' : `<failure message="threshold crossed">${name}</failure>`;
      return `    <testcase classname="k6.${PROFILE}" name="${name}">${failure}</testcase>`;
    })
    .join('\n');
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    `<testsuites name="k6 ${PROFILE}" tests="${results.length}" failures="${failures}">`,
    `  <testsuite name="thresholds" tests="${results.length}" failures="${failures}">`,
    cases,
    '  </testsuite>',
    '</testsuites>',
  ].join('\n');
}

function compact(data, results) {
  const metrics = {};
  for (const name of Object.keys(data.metrics)) {
    if (/^(http_req_duration|http_req_failed|http_reqs|checks|iterations|iteration_duration|dropped_iterations|vus_max|data_received)/.test(name)) {
      metrics[name] = data.metrics[name].values;
    }
  }
  return {
    profile: PROFILE,
    baseUrl: BASE_URL,
    runId: config.runId,
    finishedAt: new Date().toISOString(),
    testRunDurationMs: data.state ? data.state.testRunDurationMs : undefined,
    passed: results.every((r) => r.ok),
    thresholds: results,
    metrics,
  };
}

export function buildSummary(data) {
  const results = thresholdResults(data);
  const reqs = metric(data, 'http_reqs');
  const failed = metric(data, 'http_req_failed{phase:test}') || metric(data, 'http_req_failed');
  const dropped = metric(data, 'dropped_iterations');
  const sessions = metric(data, 'iterations');
  const durationS = data.state ? Math.round(data.state.testRunDurationMs / 1000) : '-';

  const lines = [
    '',
    `AIoD load test: profile=${PROFILE} run=${config.runId}`,
    `target=${BASE_URL} duration=${durationS}s`,
    `sessions=${sessions ? sessions.count : 0} requests=${reqs ? reqs.count : 0} ` +
      `failed=${pct(failed && failed.rate)}` +
      (dropped ? ` dropped_sessions=${dropped.count}` : ''),
    '',
    table('endpoint', ENDPOINTS.map((key) => ({ key, data })), 'ep'),
    '',
    table('stage', timelineFor(PROFILE, config).map((s) => ({ key: s.stage, data })), 'stage'),
    '',
    'thresholds:',
    ...results.map((r) => `  ${r.ok ? 'PASS' : 'FAIL'}  ${r.metric}  ${r.expression}`),
    '',
  ];

  const report = compact(data, results);
  const xml = junit(results);
  const output = {
    stdout: `${lines.join('\n')}\nK6_SUMMARY_JSON ${JSON.stringify(report)}\nK6_JUNIT_B64 ${encoding.b64encode(xml)}\n`,
  };
  if (config.summaryDir) {
    output[`${config.summaryDir}/summary.json`] = JSON.stringify(report, null, 2);
    output[`${config.summaryDir}/junit.xml`] = xml;
  }
  return output;
}
