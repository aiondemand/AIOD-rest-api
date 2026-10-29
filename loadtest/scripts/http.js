import http from 'k6/http';
import { check } from 'k6';
import exec from 'k6/execution';
import { BASE_URL, PROFILE, config } from './config.js';
import { timelineFor } from './profiles.js';

const TIMELINE = timelineFor(PROFILE, config);

// The profile stage the current request belongs to (see profiles.js).
function currentStage() {
  const elapsed = Date.now() - exec.scenario.startTime;
  for (const { stage, endMs } of TIMELINE) {
    if (elapsed < endMs) return stage;
  }
  return 'tail';
}

function queryString(params) {
  const parts = Object.keys(params)
    .filter((k) => params[k] !== undefined && params[k] !== null)
    .map((k) => `${encodeURIComponent(k)}=${encodeURIComponent(params[k])}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

export function json(res, selector) {
  try {
    return selector === undefined ? res.json() : res.json(selector);
  } catch (e) {
    return undefined;
  }
}

function tagsFor(name, ep, type, phase) {
  return {
    name,
    ep,
    type: type || 'none',
    phase,
    stage: phase === 'test' ? currentStage() : phase,
  };
}

function requestParams(tags, responseType) {
  return {
    tags,
    timeout: config.requestTimeout,
    // /content endpoints redirect to external sites; never follow redirects.
    redirects: 0,
    responseType: responseType || 'text',
    headers: { Accept: 'application/json', 'X-Loadtest-Run': config.runId },
  };
}

function verify(res, tags, checks) {
  const all = {
    'status is 200': (r) => r.status === 200,
    'response is json': (r) => String(r.headers['Content-Type'] || '').includes('application/json'),
  };
  for (const label of Object.keys(checks || {})) all[label] = checks[label];
  check(res, all, tags);
}

// GET `path` (relative to BASE_URL).
//   name:  URL template used to group requests, e.g. '/{type}'
//   opts:  ep, type, params (query), phase ('test' | 'setup'), checks, responseType
export function get(name, path, opts) {
  const o = opts || {};
  const phase = o.phase || 'test';
  const tags = tagsFor(name, o.ep, o.type, phase);
  const res = http.get(`${BASE_URL}${path}${queryString(o.params || {})}`, requestParams(tags, o.responseType));
  verify(res, tags, o.checks);
  return res;
}

// Several GETs sent in parallel, as a browser loads a page's resources.
// requests: [{name, path, opts}]
export function getBatch(requests) {
  const prepared = requests.map((r) => {
    const o = r.opts || {};
    const tags = tagsFor(r.name, o.ep, o.type, o.phase || 'test');
    return {
      tags,
      checks: o.checks,
      request: {
        method: 'GET',
        url: `${BASE_URL}${r.path}${queryString(o.params || {})}`,
        params: requestParams(tags, o.responseType),
      },
    };
  });
  const responses = http.batch(prepared.map((p) => p.request));
  responses.forEach((res, i) => verify(res, prepared[i].tags, prepared[i].checks));
  return responses;
}
