// Test configuration, read from environment variables (k6 `__ENV`).
// Every value has a default except BASE_URL, so that a run never targets an
// environment by accident.

const env = __ENV;

function str(name, fallback) {
  const value = env[name];
  return value === undefined || value === '' ? fallback : value;
}

function num(name, fallback) {
  const value = str(name, undefined);
  if (value === undefined) return fallback;
  const parsed = Number(value);
  if (Number.isNaN(parsed)) throw new Error(`${name} must be a number, got '${value}'`);
  return parsed;
}

function bool(name, fallback) {
  const value = str(name, undefined);
  if (value === undefined) return fallback;
  return ['1', 'true', 'yes'].includes(value.toLowerCase());
}

const PROFILES = ['smoke', 'load', 'stress'];
export const PROFILE = str('PROFILE', 'smoke');
if (!PROFILES.includes(PROFILE)) {
  throw new Error(`PROFILE must be one of ${PROFILES.join(', ')}, got '${PROFILE}'`);
}

const baseUrl = str('BASE_URL', '');
if (!baseUrl) {
  throw new Error(
    'BASE_URL is required, e.g. http://aiod-metadata-catalogue-api-svc.ncsr.svc.cluster.local:8000',
  );
}
export const BASE_URL = baseUrl.replace(/\/+$/, '');

// Load tests have previously been pointed at production by mistake.
const PRODUCTION_HOSTS = ['api.aiodp.eu', 'api.aiod.eu'];
const host = BASE_URL.replace(/^https?:\/\//, '').split('/')[0].split(':')[0];
if (PRODUCTION_HOSTS.includes(host) && !bool('ALLOW_PRODUCTION', false)) {
  throw new Error(`Refusing to test production (${host}). Set ALLOW_PRODUCTION=true to override.`);
}

export const config = {
  runId: str('RUN_ID', 'local'),
  // Multiplies every pause between page views; 0.5 halves them.
  thinkTimeScale: num('THINK_TIME_SCALE', PROFILE === 'smoke' ? 0.5 : 1),
  requestTimeout: str('REQUEST_TIMEOUT', '60s'),
  setupTimeout: str('SETUP_TIMEOUT', '15m'),

  // Asset pool collected in setup(): POOL_PAGES pages of POOL_PAGE_SIZE per type.
  poolPages: num('POOL_PAGES', 3),
  poolPageSize: num('POOL_PAGE_SIZE', 100),

  // GET /keywords returns the whole keyword table (several MB).
  includeKeywords: bool('INCLUDE_KEYWORDS', true),
  consumerMaxPages: num('CONSUMER_MAX_PAGES', 30),

  // Thresholds.
  p95Ms: num('P95_MS', 2000),
  smokeP95Ms: num('SMOKE_P95_MS', 10000),
  keywordsP95Ms: num('KEYWORDS_P95_MS', 15000),
  maxErrorRate: num('MAX_ERROR_RATE', 0.001),
  recoveryMaxErrorRate: num('RECOVERY_MAX_ERROR_RATE', 0.01),
  // Load and stress runs stop early when this share of requests fails,
  // to avoid keeping a broken shared environment under load.
  abortErrorRate: num('ABORT_ERROR_RATE', 0.3),

  smoke: {
    duration: str('SMOKE_DURATION', '5m'),
  },
  load: {
    peakVus: num('LOAD_PEAK_VUS', 50),
    rampUp: str('LOAD_RAMP_UP', '10m'),
    hold: str('LOAD_HOLD', '30m'),
    rampDown: str('LOAD_RAMP_DOWN', '5m'),
  },
  stress: {
    // Visitor sessions started per minute.
    baseRate: num('STRESS_BASE_RATE', 10),
    spikeRate: num('STRESS_SPIKE_RATE', 50),
    baseline: str('STRESS_BASELINE', '3m'),
    spikeRamp: str('STRESS_SPIKE_RAMP', '30s'),
    hold: str('STRESS_HOLD', '10m'),
    recovery: str('STRESS_RECOVERY', '10m'),
    preAllocatedVus: num('STRESS_PREALLOCATED_VUS', 50),
    maxVus: num('STRESS_MAX_VUS', 1000),
  },

  // When set, handleSummary also writes summary.json and junit.xml here.
  summaryDir: str('SUMMARY_DIR', ''),
};
