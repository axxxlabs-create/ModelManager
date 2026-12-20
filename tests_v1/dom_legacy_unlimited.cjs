/* Run with NODE_PATH pointing to an external installation of jsdom. */
const { JSDOM } = require('jsdom');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const read = file => fs.readFileSync(path.resolve(__dirname, '..', file), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));

(async function () {
  const dom = new JSDOM(read('app/static/index.html'), {
    url: 'http://127.0.0.1:8765/legacy', runScripts: 'outside-only'
  });
  const w = dom.window;
  try {
    w.Request = Request;
    w.Headers = Headers;
    const calls = [];
    let jobs = [];
    w.fetch = async (url, options) => {
      const endpoint = new URL(url, w.location.href).pathname;
      let result = {};
      if (options.method === 'POST') calls.push({ endpoint, options });
      if (endpoint === '/api/v1/session') result = { user: { role: 'admin' }, csrf: 'test-token' };
      if (endpoint === '/api/media') result = { results: [], images: 0, videos: 0, total: 0 };
      if (endpoint === '/api/jobs') result = { jobs };
      if (endpoint === '/api/jobs/crawl') {
        jobs = [{ id: 17, kind: 'crawl', status: 'queued' }];
        result = { job_id: 17 };
      }
      if (endpoint === '/api/jobs/17/cancel') jobs[0].status = 'cancelling';
      return { ok: true, status: 200, json: async () => result };
    };
    w.eval(read('modelmanager/static/legacy-auth.js'));
    w.eval(read('app/static/app.js'));
    await flush();
    const form = w.document.querySelector('#crawl-form');
    const { unlimited, url, max_pages, max_depth, max_images, delay } = form.elements;
    assert.equal(unlimited.checked, false);
    url.value = 'https://example.org/';
    max_pages.value = '17';
    unlimited.click();
    for (const limit of [max_pages, max_depth, max_images]) {
      assert.equal(limit.disabled, true);
      assert.equal(limit.closest('label').hidden, true);
    }
    assert.equal(delay.disabled, false);
    form.querySelector('[type=submit]').click();
    await flush();
    assert.equal(calls[0].endpoint, '/api/jobs/crawl');
    assert.deepEqual(Object.fromEntries(calls[0].options.body), {
      url: 'https://example.org/', unlimited: '1', delay: '2'
    });
    unlimited.click();
    assert.equal(max_pages.value, '17');
    assert.equal(max_pages.disabled, false);
    const cancel = () => w.document.querySelector('[data-legacy-cancel="17"]');
    assert.ok(cancel());
    jobs[0].status = 'running';
    w.document.getElementById('refresh-jobs').click();
    await flush();
    cancel().click();
    await flush();
    assert.equal(calls[1].endpoint, '/api/jobs/17/cancel');
    for (const call of calls) assert.equal(call.options.headers.get('X-CSRF-Token'), 'test-token');
    assert.equal(cancel(), null);
    assert.equal(w.document.querySelector('.job-actions button'), null);
    jobs[0].status = 'cancelled';
    w.document.getElementById('refresh-jobs').click();
    await flush();
    assert.ok(w.document.querySelector('[data-legacy-retry="17"]'));
    console.log('Legacy unlimited controls, cancellation, CSRF and retry passed');
  } finally {
    w.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
