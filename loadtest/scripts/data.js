// Test data, collected once in setup() with read-only requests.
//
// For each asset type: the number of published assets per platform, and a
// pool of real assets [identifier, platform, platform_resource_identifier]
// taken from pages spread over the whole list. Journeys open assets through
// GET /platforms/{platform}/{type}/{platform_resource_identifier}, which
// returns the same asset as GET /{type}/{identifier} but is not recorded in
// the access log, so the test writes nothing to the database.

import { config } from './config.js';
import { TYPE_WEIGHTS, CURATED_SEARCH_TERMS, STOPWORDS } from './catalogue.js';
import { get, json } from './http.js';
import { sample } from './random.js';

function countsPerPlatform(type) {
  const res = get('/counts/{type}', `/counts/${type}`, {
    ep: 'counts',
    type,
    phase: 'setup',
    params: { detailed: 'true' },
  });
  if (res.status !== 200) {
    console.warn(`setup: GET /counts/${type} returned ${res.status}; skipping ${type}`);
    return null;
  }
  return json(res) || {};
}

// Whether GET /platforms/{platform}/{type}/{id} accepts the platform, probed
// once per platform. The API checks a hard-coded list of platforms
// (PlatformName) there, not the platform table, so some registered platforms
// (e.g. robotics4eu, aida_cms) are rejected with 400.
const openable = {};
function canOpen(type, entry) {
  const platform = entry[1];
  if (!(platform in openable)) {
    const res = get(
      '/platforms/{platform}/{type}/{id}',
      `/platforms/${encodeURIComponent(platform)}/${type}/${encodeURIComponent(entry[2])}`,
      { ep: 'detail', type, phase: 'setup' },
    );
    openable[platform] = res.status !== 400;
    if (!openable[platform]) {
      console.warn(`setup: the API cannot open '${platform}' assets by platform id (400); leaving them out of the pool`);
    }
  }
  return openable[platform];
}

function harvestType(type, names) {
  const platforms = countsPerPlatform(type);
  if (platforms === null) return null;
  const total = Object.keys(platforms).reduce((sum, p) => sum + platforms[p], 0);
  if (total === 0) return null;

  // Distinct pages spread over the whole list.
  const pageSize = config.poolPageSize;
  const pageCount = Math.ceil(total / pageSize);
  const pages = Math.min(config.poolPages, pageCount);
  const pool = [];
  const seen = new Set();
  for (let i = 0; i < pages; i++) {
    const offset = Math.floor((i * pageCount) / pages) * pageSize;
    const res = get('/{type}', `/${type}`, {
      ep: 'list',
      type,
      phase: 'setup',
      params: { offset, limit: pageSize },
    });
    const items = json(res);
    if (res.status !== 200 || !Array.isArray(items)) {
      console.warn(`setup: GET /${type}?offset=${offset} returned ${res.status}`);
      continue;
    }
    for (const item of items) {
      if (item.name) names.push(item.name);
      // Assets without a platform (some publications) cannot be opened by
      // platform id. Never substitute the identifier: even on the aiod
      // platform the platform id usually differs (e.g. '957_aiod_wp').
      if (!item.platform || !item.platform_resource_identifier) continue;
      const platformId = String(item.platform_resource_identifier);
      // An encoded '/' is decoded again by the server and breaks routing.
      if (platformId.includes('/') || seen.has(item.identifier)) continue;
      seen.add(item.identifier);
      pool.push([item.identifier, item.platform, platformId]);
    }
  }
  // A type whose pool is empty is still listed and searched, just not opened.
  return { total, platforms, pool: pool.filter((entry) => canOpen(type, entry)) };
}

function searchTerms(names) {
  const words = new Set();
  for (const name of names) {
    for (const word of String(name).toLowerCase().split(/[^a-z]+/)) {
      if (word.length >= 4 && word.length <= 20 && !STOPWORDS.has(word)) words.add(word);
    }
  }
  return CURATED_SEARCH_TERMS.concat(sample(Array.from(words), 300));
}

function platformNames() {
  const res = get('/platforms', '/platforms', { ep: 'platforms', phase: 'setup', params: { limit: 100 } });
  const platforms = json(res);
  return Array.isArray(platforms) ? platforms.map((p) => p.name) : [];
}

export function harvest() {
  const started = Date.now();
  const names = [];
  const types = {};
  for (const type of Object.keys(TYPE_WEIGHTS)) {
    const info = harvestType(type, names);
    if (info) types[type] = info;
  }
  if (Object.keys(types).length === 0) {
    throw new Error('setup: no assets could be collected; is BASE_URL correct and the API healthy?');
  }

  const data = {
    types,
    platforms: platformNames(),
    terms: searchTerms(names),
    unopenable: Object.keys(openable).filter((p) => !openable[p]),
  };
  const summary = Object.keys(types)
    .map((t) => `${t}=${types[t].pool.length}/${types[t].total}`)
    .join(' ');
  console.log(`setup: collected pools in ${Math.round((Date.now() - started) / 1000)}s: ${summary}`);
  return data;
}
