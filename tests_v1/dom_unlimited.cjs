/* Real CMS scripts with simulated HTTP responses. Run with an external jsdom install:
 * NODE_PATH=/absolute/path/to/test-tools/node_modules node tests_v1/dom_unlimited.cjs
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM, VirtualConsole } = require('jsdom');
const source = name => fs.readFileSync(path.resolve(__dirname, '../modelmanager/static', name), 'utf8');
const errors = [];
async function wait(predicate) {
  for (let i = 0; i < 150; i++) {
    if (predicate()) return;
    await new Promise(resolve => setTimeout(resolve, 10));
  }
  throw new Error('Timed out waiting for ' + predicate);
}

function workspace(role, route = '#/imports') {
  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', err => errors.push(err.message));
  const dom = new JSDOM(source('index.html'), {
    url: 'http://local.example/' + route, runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole
  });
  const w = dom.window;
  const q = selector => w.document.querySelector(selector);
  const running = {
    id: 73, kind: 'import', mode: 'crawl', unlimited: true, crawl_host: 'gallery.example.org',
    status: 'running', progress: 10, result: {
      pages_visited: 54, pages_pending: 86, errors: 1, created: 365, skipped: 7, failed: 3,
      warnings: ['Skipped <em>error</em>'], media_ids: [51, 52]
    }
  };
  const controls = { reject: true, calls: [], running };
  w.scrollTo = () => {};
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.fetch = async (url, options) => {
    const method = options.method || 'GET', endpoint = new URL(url, w.location.href).pathname;
    const body = options.body ? JSON.parse(options.body) : null;
    controls.calls.push({ method, endpoint, body, headers: options.headers });
    let data = {}, status = 200;
    if (endpoint === '/api/v1/session') data = { user: { id: 1, username: 'tester', role }, csrf: 'test-crawl-csrf' };
    else if (endpoint === '/api/v1/settings') data = { site_name: 'Test', theme: 'ocean' };
    else if (endpoint === '/api/v1/models') data = { items: [{ id: 25, name: 'Test destination', can_edit: true }] };
    else if (endpoint === '/api/v1/imports' && method === 'POST') {
      status = controls.reject ? 400 : 202;
      data = controls.reject ? { error: 'Check <b>source</b>' } : { jobs: [running] };
    } else if (endpoint === '/api/v1/jobs') data = { items: [
      running,
      { id: 74, kind: 'import', mode: 'crawl', progress: 40, status: 'running' },
      { id: 75, kind: 'import', mode: 'crawl', unlimited: true, status: 'queued', progress: 0 }
    ], total: 3 };
    else if (endpoint === '/api/v1/jobs/73/cancel' && method === 'POST') {
      running.cancel_requested = true;
      running.result.pages_visited++;
    } else errors.push('Unexpected request ' + method + ' ' + endpoint);
    return { ok: status < 400, status, json: async () => data };
  };
  for (const file of ['profile-lookup.js', 'shared-pages.js', 'eporner.js', 'app.js']) w.eval(source(file));
  return { w, q, controls };
}

async function admin() {
  const { w, q, controls } = workspace('administrator');
  const imports = () => controls.calls.filter(c => c.endpoint === '/api/v1/imports');
  try {
    await wait(() => q('#import-form'));
    const form = q('#import-form');
    const { mode, max_pages: pages, unlimited, download, rights_confirmed: rights, urls, model_id } = form.elements;
    const submit = form.querySelector('button[type=submit]');
    const setMode = value => {
      mode.value = value;
      mode.dispatchEvent(new w.Event('change', { bubbles: true }));
    };
    const submitFailure = async () => {
      const n = imports().length;
      if (!rights.checked) rights.click();
      submit.click();
      await wait(() => imports().length === n + 1 && !submit.disabled);
      assert.equal(q('#import-form .form-error').textContent, 'Check <b>source</b>');
      assert(!q('#import-form .form-error b'));
      return imports().at(-1).body;
    };
    assert(unlimited.disabled && unlimited.closest('.crawl-options').hidden);
    urls.value = 'https://gallery.example.org/';
    model_id.value = '25';
    setMode('crawl');
    assert(!unlimited.checked && !unlimited.disabled && !unlimited.closest('.crawl-options').hidden);
    assert(!pages.disabled && pages.value === '10');
    pages.value = '17';
    rights.click();
    unlimited.click();
    assert(!rights.checked && pages.disabled && pages.closest('.field').hidden);
    assert.match(q('#import-tip').textContent, /same website.*Cancel in Job queue/);
    submit.click();
    assert.equal(imports().length, 0);
    unlimited.click();
    assert(!pages.disabled && pages.value === '17');
    const finite = await submitFailure();
    assert.equal(finite.max_pages, 17);
    assert(!('unlimited' in finite));
    console.log('PASS Explicit opt-in, permission reset, validation and preserved finite page count');

    for (const name of ['metadata', 'public_media', 'bookmark']) {
      setMode('crawl');
      if (!unlimited.checked) unlimited.click();
      setMode(name);
      assert(!rights.checked && !unlimited.checked && unlimited.disabled && pages.disabled);
      const other = await submitFailure();
      assert.equal(other.mode, name);
      assert(!('unlimited' in other) && !('max_pages' in other));
      if (name === 'public_media') assert.equal(other.limit, 10);
    }
    setMode('crawl');
    pages.value = '999'; // Stale invalid page counts cannot invalidate an unlimited crawl.
    unlimited.click();
    const selected = await submitFailure();
    assert.deepEqual(selected, {
      urls: [urls.value], mode: 'crawl', model_id: 25, rights_confirmed: true, download: false, unlimited: true
    });
    assert(unlimited.checked && pages.disabled);
    download.click();
    assert(!rights.checked);
    rights.click();
    controls.reject = false;
    submit.click();
    await wait(() => q('#jobs-container .crawl-progress'));
    assert.deepEqual(imports().at(-1).body, { ...selected, download: true });
    assert.equal(imports().at(-1).headers['X-CSRF-Token'], 'test-crawl-csrf');
    console.log('PASS Other import modes isolated, failed submission retains draft, download opt-in and strict unlimited payload');

    const [job, finiteJob, queued] = w.document.querySelectorAll('#jobs-container .job-card');
    const cancel = '[data-action=cancel-job]';
    assert.equal(job.querySelector('h3').textContent, 'Unlimited crawl');
    assert.equal(job.querySelector('.crawl-progress strong').textContent, 'gallery.example.org');
    assert.deepEqual(Array.from(job.querySelectorAll('dd'), n => n.textContent), ['54','86','1','365','7','3']);
    assert.equal(job.querySelector('.crawl-warning').textContent, 'Skipped <em>error</em>');
    assert(!job.querySelector('em') && !job.querySelector('progress'));
    assert.equal(finiteJob.querySelector('progress').value, 40);
    assert(!queued.querySelector('progress') && queued.querySelector(cancel));
    job.querySelector(cancel).click();
    await wait(() => q('.crawl-progress').textContent.includes('Stopping crawl'));
    const request = controls.calls.find(c => c.endpoint.endsWith('/73/cancel'));
    assert.equal(request.method, 'POST');
    assert.equal(request.headers['X-CSRF-Token'], 'test-crawl-csrf');
    assert(!q('.job-card').querySelector(cancel));
    assert.equal(q('.crawl-progress dd').textContent, '55');
    controls.running.status = 'cancelled';
    q('[data-action=refresh-jobs]').click();
    await wait(() => q('.job-card').textContent.includes('Cancelled'));
    assert(q('.job-card').querySelector('[data-action=retry-job]'));
    assert(!q('.job-card').querySelector(cancel));
    assert.equal(q('.crawl-progress dd').textContent, '55');
    console.log('PASS Live counts, escaped warnings, queued and running cancellation controls, stopping and cancelled states');
  } finally { w.close(); }
}

(async () => {
  await admin();
  for (const role of ['model', 'administrator']) {
    const { w, q } = workspace(role, '#/imports?mode=crawl&unlimited=true');
    try {
      await wait(() => q('#import-form'));
      const form = q('#import-form');
      if (role === 'administrator') {
        assert.equal(form.elements.mode.value, 'crawl');
        assert(!form.elements.unlimited.checked && !form.elements.max_pages.disabled);
      } else {
        assert(!form.querySelector('option[value=crawl]'));
        assert(!form.elements.unlimited && !form.elements.max_pages);
        w.location.hash = '#/jobs';
        await wait(() => q('#jobs-container .job-card'));
        assert(!q('[data-action=cancel-job]'));
      }
    } finally { w.close(); }
  }
  assert.deepEqual(errors, []);
  console.log('PASS Administrator-only control, links cannot opt in, no unhandled DOM errors');
})().catch(error => { console.error(error); process.exitCode = 1; });
