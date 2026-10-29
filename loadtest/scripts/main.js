// AIoD metadata catalogue: read-only load test.
//
//   k6 run -e BASE_URL=http://... -e PROFILE=smoke|load|stress main.js
//
// See ../README.md for the scenario and all settings.

import { BASE_URL, PROFILE, config } from './config.js';
import { optionsFor } from './profiles.js';
import { harvest } from './data.js';
import { allJourneys, randomSession } from './journeys.js';
import { think } from './random.js';
import { buildSummary } from './summary.js';

export const options = optionsFor(PROFILE, config);

export function setup() {
  console.log(`setup: profile=${PROFILE} target=${BASE_URL} run=${config.runId}`);
  return harvest();
}

export default function (data) {
  if (PROFILE === 'smoke') {
    allJourneys(data);
    return;
  }
  randomSession(data);
  if (PROFILE === 'load') {
    // In the load profile a VU is a user slot: a new visitor arrives a little
    // after the previous one left. The stress profile starts sessions at a
    // fixed rate instead.
    think(5, 15);
  }
}

export function handleSummary(data) {
  return buildSummary(data);
}
