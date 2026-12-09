import axios from 'axios';

const TOKEN_KEY = 'fg_jwt_token';
const REFRESH_KEY = 'fg_refresh_token';

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function getRefreshToken() {
  return localStorage.getItem(REFRESH_KEY);
}

export function setToken(token, refreshToken) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
  if (refreshToken) {
    localStorage.setItem(REFRESH_KEY, refreshToken);
  } else if (!token) {
    localStorage.removeItem(REFRESH_KEY);
  }
}

export const api = axios.create({
  baseURL: '/api',
  timeout: 15000,
});

api.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// One silent refresh attempt on 401 (rotating refresh token), then retry once.
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;
    const url = original?.url || '';
    const isAuthEndpoint =
      url.includes('/auth/login') ||
      url.includes('/auth/refresh') ||
      url.includes('/auth/bootstrap-admin');
    if (
      error.response?.status !== 401 ||
      !original ||
      original._retried ||
      isAuthEndpoint ||
      !getRefreshToken()
    ) {
      return Promise.reject(error);
    }
    original._retried = true;
    try {
      const { data } = await axios.post('/api/auth/refresh', {
        refresh_token: getRefreshToken(),
      });
      setToken(data.access_token, data.refresh_token);
      original.headers = original.headers || {};
      original.headers.Authorization = `Bearer ${data.access_token}`;
      return api(original);
    } catch (refreshErr) {
      setToken(null);
      return Promise.reject(refreshErr);
    }
  }
);

// FastAPI `detail` is a string for handled errors but an ARRAY of validation
// objects ({type, loc, msg, input, ctx}) for 422s. Rendering that directly
// crashes React ("Objects are not valid as a React child") -> blank page.
// Always normalize to a plain string before putting it in state.
export function apiErrorMessage(err, fallback = 'Request failed.') {
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((item) => {
        if (typeof item === 'string') return item;
        const msg = item?.msg || 'Invalid value';
        const loc = Array.isArray(item?.loc) ? item.loc.filter((p) => p !== 'body').join('.') : '';
        return loc ? `${loc}: ${msg}` : String(msg);
      })
      .join('; ');
  }
  if (detail && typeof detail === 'object' && typeof detail.msg === 'string') {
    return detail.msg;
  }
  return fallback;
}

export function buildWsUrl(path) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const token = encodeURIComponent(getToken() || '');
  return `${proto}//${window.location.host}${path}?token=${token}`;
}

export function buildStreamUrl(path) {
  const token = encodeURIComponent(getToken() || '');
  return `${path}?token=${token}`;
}
