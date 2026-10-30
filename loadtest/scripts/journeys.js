// Simulated visitor sessions. One call of a journey function is one session.
// `exhaustive` (used by the smoke profile) takes every optional branch, so a
// single pass exercises every endpoint group.
//
// Only read-only endpoints are used: GET /{type}/{id}, /assets/{id},
// /content, /image and the parent endpoints write a row to the access log,
// so assets are opened through the platform lookup instead (see data.js).

import { group } from 'k6';
import { config } from './config.js';
import { JOURNEY_WEIGHTS, TYPE_WEIGHTS, SEARCH_TYPE_WEIGHTS, TAXONOMIES, UI_PAGE_SIZES } from './catalogue.js';
import { get, getBatch, json } from './http.js';
import { chance, pick, randInt, recentDate, sample, think, weightedPick } from './random.js';

function pickType(data, weights) {
  return weightedPick(weights || TYPE_WEIGHTS, (t) => Boolean(data.types[t]));
}

function listChecks(limit) {
  return {
    'list size within limit': (r) => {
      const body = json(r);
      return Array.isArray(body) && body.length <= limit;
    },
  };
}

function listPage(type, offset, limit, extraParams) {
  const params = Object.assign({ offset, limit }, extraParams || {});
  return get('/{type}', `/${type}`, { ep: 'list', type, params, checks: listChecks(limit) });
}

function openAsset(type, entry) {
  if (!entry) return; // the type's pool is empty (see data.js)
  const [identifier, platform, platformId] = entry;
  return get(
    '/platforms/{platform}/{type}/{id}',
    `/platforms/${encodeURIComponent(platform)}/${type}/${encodeURIComponent(platformId)}`,
    {
      ep: 'detail',
      type,
      checks: { 'detail is the requested asset': (r) => json(r, 'identifier') === identifier },
    },
  );
}

function search(type, params, ep) {
  return get('/search/{type}', `/search/${type}`, {
    ep: ep || 'search',
    type,
    params,
    checks: { 'search has total_hits': (r) => typeof json(r, 'total_hits') === 'number' },
  });
}

// Pool entry for a search hit. Elasticsearch documents carry no
// platform_resource_identifier, and it cannot be derived from the identifier
// (not even on the aiod platform), so hits are looked up in the pool.
const poolIndexes = {};
function entryForHit(data, type, hit) {
  if (!hit || !hit.identifier) return null;
  if (!poolIndexes[type]) {
    poolIndexes[type] = {};
    for (const entry of data.types[type].pool) poolIndexes[type][entry[0]] = entry;
  }
  return poolIndexes[type][hit.identifier] || null;
}

function browseType(data, type, exhaustive) {
  const info = data.types[type];
  const limit = pick(UI_PAGE_SIZES);
  listPage(type, 0, limit);

  const extraPages = exhaustive ? 1 : randInt(0, 3);
  for (let page = 1; page <= extraPages && page * limit < info.total; page++) {
    think(3, 8);
    listPage(type, page * limit, limit);
  }

  const opens = exhaustive ? 1 : randInt(1, 3);
  for (let i = 0; i < opens; i++) {
    think(3, 10);
    openAsset(type, pick(info.pool));
  }

  if (exhaustive || chance(0.1)) {
    think(2, 5);
    get('/stats/top/{type}', `/stats/top/${type}`, { ep: 'stats_top', type, params: { limit: 10 } });
  }
}

// Landing page, browse one or two asset types, open a few assets.
export function casualBrowser(data, exhaustive) {
  group('casual browser', () => {
    get('/counts', '/counts', { ep: 'counts' });
    think(3, 8);
    browseType(data, pickType(data), exhaustive);
    if (exhaustive || chance(0.3)) {
      think(3, 8);
      browseType(data, pickType(data), false);
    }
  });
}

// Full-text search, refine it, open results.
export function searcher(data, exhaustive) {
  group('searcher', () => {
    const type = pickType(data, SEARCH_TYPE_WEIGHTS);
    if (!type) return;
    const info = data.types[type];
    const term = pick(data.terms);
    let res = search(type, { search_query: term, limit: 10 });

    if (exhaustive || chance(0.4)) {
      think(1, 3);
      const platforms = Object.keys(info.platforms);
      const refinement = exhaustive ? 'platform' : pick(['platform', 'exact', 'term']);
      if (refinement === 'platform' && platforms.length) {
        res = search(type, { search_query: term, limit: 10, platforms: pick(platforms) });
      } else if (refinement === 'exact') {
        res = search(type, { search_query: term, limit: 10, exact_match: 'true' });
      } else {
        res = search(type, { search_query: pick(data.terms), limit: 10 });
      }
    }

    if (exhaustive || chance(0.3)) {
      think(2, 5);
      res = search(type, { search_query: term, limit: 10, offset: 10 });
    }

    const hits = json(res, 'resources') || [];
    const opens = exhaustive ? 1 : randInt(1, 2);
    for (let i = 0; i < opens; i++) {
      think(3, 10);
      openAsset(type, entryForHit(data, type, pick(hits)) || pick(info.pool));
    }

    if (exhaustive || chance(0.2)) {
      think(2, 5);
      search(type, { search_query: term, limit: 10, get_all: 'true' }, 'search_full');
    }
  });
}

// Load the filter panels, browse by platform and with filters, open assets.
export function filterExplorer(data, exhaustive) {
  group('filter explorer', () => {
    const taxonomies = sample(TAXONOMIES, exhaustive ? 3 : randInt(2, 4));
    getBatch(
      taxonomies.map((t) => ({
        name: '/{taxonomy}',
        path: `/${t}`,
        opts: { ep: 'taxonomy', checks: { 'taxonomy is a list': (r) => Array.isArray(json(r)) } },
      })),
    );
    get('/platforms', '/platforms', { ep: 'platforms' });
    think(2, 5);

    const type = pickType(data);
    const info = data.types[type];
    const platform = weightedPick(info.platforms);
    get('/platforms/{platform}/{type}', `/platforms/${encodeURIComponent(platform)}/${type}`, {
      ep: 'platform_list',
      type,
      params: { offset: 0, limit: 20 },
      checks: listChecks(20),
    });
    think(3, 8);

    listPage(type, 0, 20, {
      sort: 'date_created',
      direction: 'desc',
      date_modified_after: recentDate(30, 365),
    });

    const fromPlatform = info.pool.filter((e) => e[1] === platform);
    const opens = exhaustive ? 1 : randInt(1, 2);
    for (let i = 0; i < opens; i++) {
      think(3, 10);
      openAsset(type, pick(fromPlatform.length ? fromPlatform : info.pool));
    }
  });
}

// A script or SDK paging through a whole asset type with large pages.
export function apiConsumer(data, exhaustive) {
  group('api consumer', () => {
    const type = pickType(data);
    const info = data.types[type];
    const limit = 100;
    const totalPages = Math.ceil(info.total / limit);
    const pages = exhaustive ? 2 : randInt(10, Math.max(10, config.consumerMaxPages));
    // Half start from the beginning, the others resume somewhere in the list.
    const start = exhaustive || chance(0.5) ? 0 : randInt(0, totalPages - 1);
    for (let i = 0; i < pages && start + i < totalPages; i++) {
      listPage(type, (start + i) * limit, limit);
      think(0.2, 1);
    }
  });
}

// A UI loading the keyword list for autocompletion.
export function autocomplete() {
  if (!config.includeKeywords) return;
  group('autocomplete', () => {
    // The body is several MB; it is not kept in memory.
    get('/keywords', '/keywords', { ep: 'keywords', responseType: 'none' });
  });
}

const JOURNEYS = { casualBrowser, searcher, filterExplorer, apiConsumer, autocomplete };

// One session of a journey picked by JOURNEY_WEIGHTS.
export function randomSession(data) {
  const journey = weightedPick(JOURNEY_WEIGHTS, (j) => j !== 'autocomplete' || config.includeKeywords);
  JOURNEYS[journey](data, false);
}

// Every journey once, taking every optional branch.
export function allJourneys(data) {
  for (const name of Object.keys(JOURNEYS)) {
    JOURNEYS[name](data, true);
    think(1, 3);
  }
}
