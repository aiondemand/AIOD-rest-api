// k6 options for the three test profiles.
//
// Every request is tagged with `ep` (endpoint group, see ENDPOINTS) and
// `stage` (the phase of the profile it was sent in, see timelineFor). The
// thresholds below use those tags, so that e.g. the load SLA is only judged
// while the peak is held, and the stress test reports its recovery phase on
// its own.

export const ENDPOINTS = [
  'counts',
  'list',
  'platform_list',
  'detail',
  'search',
  'search_full',
  'taxonomy',
  'platforms',
  'keywords',
  'stats_top',
];

export function durationMs(duration) {
  const units = { ms: 1, s: 1000, m: 60000, h: 3600000 };
  const pattern = /(\d+(?:\.\d+)?)(ms|s|m|h)/g;
  let total = 0;
  let matched = '';
  let part;
  while ((part = pattern.exec(duration)) !== null) {
    total += Number(part[1]) * units[part[2]];
    matched += part[0];
  }
  if (!matched || matched !== duration) throw new Error(`Invalid duration '${duration}'`);
  return total;
}

function stagesOf(profile, cfg) {
  switch (profile) {
    case 'smoke':
      return [{ stage: 'steady', duration: cfg.smoke.duration }];
    case 'load':
      return [
        { stage: 'ramp_up', duration: cfg.load.rampUp },
        { stage: 'hold', duration: cfg.load.hold },
        { stage: 'ramp_down', duration: cfg.load.rampDown },
      ];
    case 'stress':
      return [
        { stage: 'baseline', duration: cfg.stress.baseline },
        { stage: 'surge_ramp', duration: cfg.stress.spikeRamp },
        { stage: 'surge', duration: cfg.stress.hold },
        { stage: 'drop', duration: cfg.stress.spikeRamp },
        { stage: 'recovery', duration: cfg.stress.recovery },
      ];
    default:
      throw new Error(`Unknown profile '${profile}'`);
  }
}

// [{stage, endMs}], with endMs measured from the start of the scenario.
export function timelineFor(profile, cfg) {
  let end = 0;
  return stagesOf(profile, cfg).map((s) => {
    end += durationMs(s.duration);
    return { stage: s.stage, endMs: end };
  });
}

function scenarioFor(profile, cfg) {
  switch (profile) {
    case 'smoke':
      // One visitor; the last pass through all journeys may finish after
      // the duration has elapsed.
      return {
        executor: 'constant-vus',
        vus: 1,
        duration: cfg.smoke.duration,
        gracefulStop: '15m',
      };
    case 'load':
      // Users ramp up, stay, and ramp down; each VU runs one visitor session
      // after another.
      return {
        executor: 'ramping-vus',
        startVUs: 0,
        stages: [
          { duration: cfg.load.rampUp, target: cfg.load.peakVus },
          { duration: cfg.load.hold, target: cfg.load.peakVus },
          { duration: cfg.load.rampDown, target: 0 },
        ],
        gracefulRampDown: '2m',
        gracefulStop: '2m',
      };
    case 'stress':
      // Sessions are started at a fixed rate whatever the response times,
      // so a slow server does not reduce the offered load.
      return {
        executor: 'ramping-arrival-rate',
        startRate: cfg.stress.baseRate,
        timeUnit: '1m',
        preAllocatedVUs: cfg.stress.preAllocatedVus,
        maxVUs: cfg.stress.maxVus,
        stages: [
          { duration: cfg.stress.baseline, target: cfg.stress.baseRate },
          { duration: cfg.stress.spikeRamp, target: cfg.stress.spikeRate },
          { duration: cfg.stress.hold, target: cfg.stress.spikeRate },
          { duration: cfg.stress.spikeRamp, target: cfg.stress.baseRate },
          { duration: cfg.stress.recovery, target: cfg.stress.baseRate },
        ],
        gracefulStop: '2m',
      };
    default:
      throw new Error(`Unknown profile '${profile}'`);
  }
}

// Thresholds that always pass. They make k6 keep the tagged sub-metric, which
// the summary needs for its per-endpoint and per-stage tables.
export const TRACKING = ['max>=0', 'rate>=0', 'count>=0'];

function tracking(profile, cfg) {
  const thresholds = {
    'http_req_duration{phase:test}': ['max>=0'],
    'checks{phase:test}': ['rate>=0'],
  };
  for (const ep of ENDPOINTS) {
    thresholds[`http_req_duration{phase:test,ep:${ep}}`] = ['max>=0'];
    thresholds[`http_req_failed{phase:test,ep:${ep}}`] = ['rate>=0'];
  }
  for (const { stage } of timelineFor(profile, cfg)) {
    thresholds[`http_req_duration{phase:test,stage:${stage}}`] = ['max>=0'];
    thresholds[`http_req_failed{phase:test,stage:${stage}}`] = ['rate>=0'];
  }
  return thresholds;
}

function latencyLimit(ep, defaultMs, cfg) {
  return ep === 'keywords' ? cfg.keywordsP95Ms : defaultMs;
}

function thresholdsFor(profile, cfg) {
  const thresholds = tracking(profile, cfg);
  const abort = {
    threshold: `rate<${cfg.abortErrorRate}`,
    abortOnFail: true,
    delayAbortEval: '1m',
  };

  if (profile === 'smoke') {
    thresholds['http_req_failed{phase:test}'] = ['rate==0'];
    thresholds['checks{phase:test}'] = ['rate==1'];
    for (const ep of ENDPOINTS) {
      thresholds[`http_req_duration{phase:test,ep:${ep}}`] = [
        `p(95)<${latencyLimit(ep, cfg.smokeP95Ms, cfg)}`,
      ];
    }
  }

  if (profile === 'load') {
    thresholds['http_req_failed{phase:test}'] = [abort];
    thresholds['http_req_failed{phase:test,stage:hold}'] = [`rate<${cfg.maxErrorRate}`];
    thresholds['checks{phase:test,stage:hold}'] = [`rate>${1 - cfg.maxErrorRate}`];
    for (const ep of ENDPOINTS) {
      thresholds[`http_req_duration{phase:test,stage:hold,ep:${ep}}`] = [
        `p(95)<${latencyLimit(ep, cfg.p95Ms, cfg)}`,
      ];
    }
  }

  if (profile === 'stress') {
    // The surge is expected to hurt; what is judged is that the run did not
    // collapse and that the API recovers once the surge is over.
    thresholds['http_req_failed{phase:test}'] = [abort];
    thresholds['http_req_failed{phase:test,stage:recovery}'] = [
      `rate<${cfg.recoveryMaxErrorRate}`,
    ];
    thresholds['http_req_duration{phase:test,stage:recovery}'] = [`p(95)<${cfg.p95Ms}`];
    thresholds.dropped_iterations = ['count>=0'];
  }

  return thresholds;
}

export function optionsFor(profile, cfg) {
  return {
    scenarios: { [profile]: scenarioFor(profile, cfg) },
    thresholds: thresholdsFor(profile, cfg),
    setupTimeout: cfg.setupTimeout,
    summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
    userAgent: `aiod-loadtest/1.0 (k6; run ${cfg.runId})`,
    tags: { profile, run_id: cfg.runId },
  };
}
