/* Fetch wrapper: JSON, CSRF header, consistent errors, redirect to login on 401. */
(function () {
  class ApiError extends Error {
    constructor(code, message, status, detail) {
      super(message);
      this.code = code;
      this.status = status;
      this.detail = detail || {};
    }
  }

  let csrfToken = null;

  async function request(method, url, body, isForm) {
    const opts = { method, headers: {}, credentials: 'same-origin' };
    if (method !== 'GET') opts.headers['X-CSRF-Token'] = csrfToken || '';
    if (body !== undefined && body !== null) {
      if (isForm) {
        opts.body = body;
      } else {
        opts.headers['Content-Type'] = 'application/json';
        opts.body = JSON.stringify(body);
      }
    }
    let res;
    try {
      res = await fetch(url, opts);
    } catch (e) {
      throw new ApiError('NETWORK', 'Cannot reach the server. Is the Flask app running?', 0);
    }
    let json = null;
    try { json = await res.json(); } catch (e) { /* non-JSON */ }
    if (res.status === 401 && !url.startsWith('/api/auth/')) {
      location.href = '/index.html?next=' + encodeURIComponent(location.pathname + location.search);
      throw new ApiError('UNAUTHENTICATED', 'Session expired. Please log in again.', 401);
    }
    if (!res.ok || !json || json.success === false) {
      const err = (json && json.error) || {};
      throw new ApiError(err.code || 'HTTP_' + res.status, err.message || res.statusText || 'Request failed', res.status, err);
    }
    return json.data;
  }

  window.ApiError = ApiError;
  window.API = {
    setCsrf(t) { csrfToken = t; },
    get: (url) => request('GET', url),
    post: (url, body) => request('POST', url, body === undefined ? {} : body),
    put: (url, body) => request('PUT', url, body === undefined ? {} : body),
    del: (url, body) => request('DELETE', url, body === undefined ? {} : body),
    upload: (url, formData) => request('POST', url, formData, true),
    qs(params) {
      const p = new URLSearchParams();
      Object.entries(params || {}).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') p.set(k, v); });
      const s = p.toString();
      return s ? '?' + s : '';
    },
  };
})();
