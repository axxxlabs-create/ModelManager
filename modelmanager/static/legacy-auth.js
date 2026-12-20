/* Session bridge for the preserved administrator-only ImageSpider tools. */
(() => {
  'use strict';
  const originalFetch = window.fetch.bind(window);
  let sessionRequest;
  async function managerSession() {
    if (!sessionRequest) {
      sessionRequest = originalFetch('/api/v1/session', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
        .then(response => {
          if (!response.ok) throw new Error('Unable to check your Model Manager session.');
          return response.json();
        }).catch(error => { sessionRequest = null; throw error; });
    }
    return sessionRequest;
  }
  window.fetch = async function(input, init = {}) {
    const address = typeof input === 'string' || input instanceof URL ? String(input) : input.url;
    const url = new URL(address, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith('/api/') || url.pathname.startsWith('/api/v1/')) {
      return originalFetch(input, init);
    }
    const session = await managerSession();
    if (!session.user) {
      location.replace('/#/login');
      throw new Error('Sign in to Model Manager to use legacy tools.');
    }
    const method = String(init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    const headers = new Headers(input instanceof Request ? input.headers : undefined);
    new Headers(init.headers || {}).forEach((value, key) => headers.set(key, value));
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) headers.set('X-CSRF-Token', session.csrf);
    const response = await originalFetch(input, { ...init, headers, credentials: 'same-origin' });
    if (response.status === 401) { sessionRequest = null; location.replace('/#/login'); }
    return response;
  };
  document.addEventListener('click', event => {
    const retry = event.target.closest('[data-legacy-retry]');
    const remove = event.target.closest('[data-legacy-remove]');
    const button = retry || remove;
    if (!button) return;
    const jobId = Number(retry ? retry.dataset.legacyRetry : remove.dataset.legacyRemove);
    if (!Number.isInteger(jobId) || jobId < 1) return;
    const handler = retry ? window.retryJob : window.removeJob;
    if (typeof handler === 'function') { event.preventDefault(); handler(jobId); }
  });
})();
