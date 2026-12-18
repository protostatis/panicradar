import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || '';

const client = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Small shared cache for coin lookups used by multiple dashboard panels.
// In-flight deduplication prevents duplicate simultaneous requests, and the
// short TTL avoids serving stale market data across longer sessions.
const requestCache = new Map();
const inFlightRequests = new Map();

const cachedRequest = (key, loader, ttlMs, { forceRefresh = false, validate = null } = {}) => {
  if (forceRefresh) {
    requestCache.delete(key);
  } else {
    const cached = requestCache.get(key);
    if (cached && Date.now() - cached.at < ttlMs) {
      return Promise.resolve(cached.value);
    }
    if (inFlightRequests.has(key)) return inFlightRequests.get(key);
  }

  const promise = loader()
    .then((value) => {
      if (validate && !validate(value)) {
        throw new Error(`Invalid response payload for ${key}`);
      }
      requestCache.set(key, { at: Date.now(), value });
      return value;
    })
    .finally(() => {
      if (inFlightRequests.get(key) === promise) {
        inFlightRequests.delete(key);
      }
    });
  inFlightRequests.set(key, promise);
  return promise;
};

export const fetchDashboardSummary = async () => {
  const response = await client.get('/api/dashboard/summary');
  return response.data;
};

export const fetchDashboardHistory = async (days = 30) => {
  const response = await client.get('/api/dashboard/history', {
    params: { days },
  });
  return response.data;
};

export const fetchHistoryExplorer = (days = 365, { forceRefresh = false } = {}) =>
  cachedRequest(
    `dashboard:history-explorer:${days}`,
    async () =>
      (
        await client.get('/api/dashboard/history/explorer', {
          params: { days },
          timeout: 25000,
        })
      ).data,
    60_000,
    {
      forceRefresh,
      validate: (value) => Boolean(value && Array.isArray(value.data)),
    },
  );

export const fetchSourceRankings = async () => {
  const response = await client.get('/api/dashboard/sources');
  return response.data;
};

export const fetchAffiliates = async () => {
  const response = await client.get('/api/affiliates');
  return response.data;
};

export const fetchBayesianBeliefs = async () => {
  const response = await client.get('/api/dashboard/beliefs');
  return response.data;
};

export const fetchSourceHistory = async (source, days = 30) => {
  const response = await client.get(`/api/dashboard/sources/${source}/history`, {
    params: { days },
  });
  return response.data;
};

export const fetchAllSourcesHistory = async (days = 30) => {
  const response = await client.get('/api/dashboard/sources/history/all', {
    params: { days },
  });
  return response.data;
};

export const fetchSourcesList = async () => {
  const response = await client.get('/api/dashboard/sources/list');
  return response.data;
};

export const fetchCoinsList = () =>
  cachedRequest(
    'coins:list',
    async () => (await client.get('/api/dashboard/coins')).data,
    60_000,
  );

export const fetchCoinPrice = (coin) =>
  cachedRequest(
    `coins:price:${coin}`,
    async () => (await client.get(`/api/dashboard/coins/${coin}`)).data,
    30_000,
  );

export const fetchCoinHistory = (coin, days = 30) =>
  cachedRequest(
    `coins:history:${coin}:${days}`,
    async () =>
      (
        await client.get(`/api/dashboard/coins/${coin}/history`, {
          params: { days },
        })
      ).data,
    60_000,
  );

export const fetchRecentPosts = async (limit = 20, source = null) => {
  const params = { limit };
  if (source) params.source = source;
  const response = await client.get('/api/dashboard/posts/recent', { params });
  return response.data;
};

export const fetchDailySentiment = async (days = 30, source = null) => {
  const params = { days };
  if (source) params.source = source;
  const response = await client.get('/api/dashboard/sentiment/daily', { params });
  return response.data;
};

export const fetchSourceSimilarity = async () => {
  const response = await client.get('/api/dashboard/beliefs/similarity');
  return response.data;
};

export const fetchPanicScore = async () => {
  const response = await client.get('/api/dashboard/panic-score');
  return response.data;
};

export const fetchTrendingSignals = async () => {
  const response = await client.get('/api/news/trending');
  return response.data;
};

export default client;
