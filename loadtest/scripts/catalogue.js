// What the simulated visitors look at, and how often.
// The weights are assumptions; calibrate them against production traffic
// (Prometheus requests per endpoint, ingress logs, GET /stats/top/{type}).

// Share of sessions per journey (see journeys.js).
export const JOURNEY_WEIGHTS = {
  casualBrowser: 40,
  searcher: 30,
  filterExplorer: 15,
  apiConsumer: 10,
  autocomplete: 5,
};

// Popularity of each asset type when browsing.
export const TYPE_WEIGHTS = {
  datasets: 25,
  ml_models: 15,
  publications: 15,
  organisations: 8,
  projects: 8,
  educational_resources: 6,
  events: 5,
  news: 5,
  case_studies: 3,
  experiments: 3,
  services: 3,
  persons: 1,
  teams: 1,
  contacts: 1,
  computational_assets: 1,
  resource_bundles: 1,
};

// Only these types have a /search/{type} endpoint.
export const SEARCH_TYPE_WEIGHTS = {
  datasets: 30,
  ml_models: 20,
  publications: 20,
  organisations: 6,
  projects: 6,
  educational_resources: 5,
  events: 4,
  news: 4,
  case_studies: 2,
  experiments: 2,
  services: 1,
};

// Filter panels in a catalogue UI.
export const TAXONOMIES = [
  'AI_paradigms',
  'research_areas',
  'scientific_domains',
  'industrial_sectors',
  'licenses',
  'languages',
  'countries',
  'publication_types',
  'news_categories',
  'event_modes',
  'educational_levels',
  'organisation_types',
];

// Page sizes a UI would use; API clients use larger pages (see apiConsumer).
export const UI_PAGE_SIZES = [10, 12, 20, 24];

// Mixed with words taken from asset names during setup. The last entry is
// expected to match nothing.
export const CURATED_SEARCH_TERMS = [
  'image classification',
  'language model',
  'climate',
  'medical imaging',
  'speech recognition',
  'robotics',
  'time series',
  'graph neural network',
  'sentiment analysis',
  'computer vision',
  'reinforcement learning',
  'energy',
  'agriculture',
  'translation',
  'benchmark',
  'fairness',
  'explainable',
  'federated learning',
  'anomaly detection',
  'qzxvq nonexistent term',
];

export const STOPWORDS = new Set([
  'about', 'after', 'also', 'among', 'based', 'between', 'data', 'dataset', 'datasets',
  'from', 'have', 'into', 'model', 'models', 'more', 'other', 'over', 'some', 'such',
  'than', 'that', 'their', 'there', 'these', 'this', 'those', 'through', 'using',
  'version', 'what', 'when', 'where', 'which', 'with', 'within', 'without',
]);
