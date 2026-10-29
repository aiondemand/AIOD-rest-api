import { sleep } from 'k6';
import { config } from './config.js';

export function randFloat(min, max) {
  return min + Math.random() * (max - min);
}

export function randInt(min, max) {
  return Math.floor(randFloat(min, max + 1));
}

export function chance(probability) {
  return Math.random() < probability;
}

export function pick(items) {
  return items[Math.floor(Math.random() * items.length)];
}

export function sample(items, count) {
  const copy = items.slice();
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy.slice(0, count);
}

// Picks a key of `weights` ({key: weight}); keys for which `allowed` returns
// false are skipped. Returns undefined when nothing is allowed.
export function weightedPick(weights, allowed) {
  const keys = Object.keys(weights).filter((k) => weights[k] > 0 && (!allowed || allowed(k)));
  const total = keys.reduce((sum, k) => sum + weights[k], 0);
  let roll = Math.random() * total;
  for (const k of keys) {
    roll -= weights[k];
    if (roll < 0) return k;
  }
  return keys[keys.length - 1];
}

// Pause between page views, in seconds, scaled by THINK_TIME_SCALE.
export function think(min, max) {
  sleep(randFloat(min, max) * config.thinkTimeScale);
}

// yyyy-mm-dd between `minDays` and `maxDays` ago.
export function recentDate(minDays, maxDays) {
  const date = new Date(Date.now() - randInt(minDays, maxDays) * 86400000);
  return date.toISOString().slice(0, 10);
}
