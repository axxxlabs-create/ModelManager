/* Exercise the real admin/settings and job queue scripts with fixture responses.
 * NODE_PATH=/path/to/test-tools/node_modules node tests_v1/dom_robots.cjs
 * Requires jsdom in the separate test-tools folder. No live requests or browser layout.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM, VirtualConsole } = require('jsdom');
const src = path.resolve(__dirname, '../modelmanager/static');
const read = file => fs.readFileSync(path.join(src, file), 'utf8');
const errors = [];
const wait = async predicate => {
  for (let i = 0; i < 150; i++) {
    if (predicate()) return;
    await new Promise(resolve => setTimeout(resolve, 10));
  }
  throw new Error('Timed out waiting for ' + predicate);
};

function workspace(role) {
  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', error => errors.push(error.message));
  const dom = new JSDOM(read('index.html'), {
    url: 'http://local.example/#/admin/settings', runScripts: 'outside-only',
    pretendToBeVisual: true, virtualConsole
  });
  const w = dom.window;
  const q = selector => w.document.querySelector(selector);
  const user = { id: 1, role, username: 'tester' };
  const settings = { site_name: 'Studio', theme: 'ocean', registration_open: false, ignore_robots: false };
  const denial = {
    status: 'failed', kind: 'facebook', policy_blocked: true, can_import: true,
    facebook: { model_id: 5, model_name: 'Studio', source: 'https://facebook.example/studio' },
    error: "Facebook's robots policy does not permit this request."
  };
  const calls = [], state = { settings, calls };
  w.scrollTo = () => {};
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.fetch = async (url, options) => {
    const method = options.method || 'GET', endpoint = new URL(url, w.location.href).pathname;
    const body = options.body ? JSON.parse(options.body) : null;
    calls.push({ endpoint, method, body, headers: options.headers });
    let data = {}, status = 200;
    if (endpoint === '/api/v1/session') data = { user, csrf: 'test-csrf', legacy_available: true };
    else if (endpoint === '/api/v1/settings') data = { site_name: settings.site_name, theme: settings.theme };
    else if (endpoint === '/api/v1/admin/health') data = { status: 'OK' };
    else if (endpoint === '/api/v1/face-daemon') data = { running: false };
    else if (endpoint === '/api/v1/admin/settings') {
      if (method === 'PATCH') {
        if (state.hold) await new Promise(resolve => { state.release = resolve; });
        if (state.fail) {
          status = 503;
          data = { error: 'Unable to save <b>changes</b>' };
        } else Object.assign(settings, body);
      }
      if (status === 200) data = { ...settings };
    } else if (endpoint === '/api/v1/jobs') data = { items: [
      { ...denial, id: 1, can_retry_online: settings.ignore_robots },
      { ...denial, id: 2, can_retry_online: false },
      { ...denial, id: 3, kind: 'facebook_archive', can_retry_online: true },
      { ...denial, id: 4, can_import: false, can_retry_online: true }
    ], total: 4 };
    else if (endpoint !== '/api/v1/jobs/1/retry' || method !== 'POST') errors.push('Unexpected request ' + method + ' ' + endpoint);
    return { ok: status < 400, status, json: async () => data };
  };
  for (const file of ['profile-lookup.js', 'shared-pages.js', 'eporner.js', 'app.js']) w.eval(read(file));
  return { w, q, state };
}

async function admin() {
  const { w, q, state } = workspace('administrator');
  const toggle = () => q('#ignore-robots');
  const save = () => q('#robots-settings-form button[type=submit]');
  const status = () => q('#robots-status').textContent;
  const changes = () => state.calls.filter(call => call.method === 'PATCH');
  try {
    await wait(toggle);
    assert.equal(toggle().checked, false);
    assert(save().disabled);
    assert.equal(toggle().getAttribute('role'), 'switch');
    assert.match(status(), /followed/);
    q('#settings-form [name=site_name]').value = 'Draft name';
    toggle().click();
    assert.match(status(), /Unsaved/);
    assert.equal(changes().length, 0);
    state.hold = true;
    save().click();
    await wait(() => state.release);
    assert(toggle().disabled && save().disabled);
    toggle().form.dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true }));
    assert.equal(changes().length, 1);
    assert.deepEqual(changes()[0].body, { ignore_robots: true });
    assert.equal(changes()[0].headers['X-CSRF-Token'], 'test-csrf');
    state.hold = false;
    state.release();
    await wait(() => !toggle().disabled && status().includes('ignored'));
    assert(save().disabled);
    assert.equal(q('#settings-form [name=site_name]').value, 'Draft name');
    assert.equal(state.settings.site_name, 'Studio');
    q('#settings-form button[type=submit]').click();
    await wait(() => state.settings.site_name === 'Draft name' && !q('#settings-form button[type=submit]').disabled);
    assert(!('ignore_robots' in changes()[1].body));
    assert(state.settings.ignore_robots);
    console.log('PASS Independent, CSRF-protected save, off by default, pending state, duplicate submit and general settings isolation');

    w.location.hash = '#/jobs';
    await wait(() => q('#jobs-container'));
    const jobs = w.document.querySelectorAll('#jobs-container .job-card');
    const retry = '[data-action=retry-job]', archive = '[data-action=facebook-bulk]';
    assert(jobs[0].querySelector(archive) && jobs[0].querySelector(retry));
    for (const index of [1, 2]) {
      assert(jobs[index].querySelector(archive));
      assert(!jobs[index].querySelector(retry));
    }
    assert(!jobs[3].querySelector('button'));
    jobs[0].querySelector(retry).click();
    await wait(() => !jobs[0].isConnected);
    assert(state.calls.some(call => call.endpoint === '/api/v1/jobs/1/retry' && call.method === 'POST'));
    console.log('PASS Eligible Facebook jobs expose Retry alongside Import saved file while archives and inaccessible destinations cannot retry online');

    w.location.hash = '#/admin/settings';
    await wait(toggle);
    assert(toggle().checked);
    state.fail = true;
    toggle().click();
    save().click();
    await wait(() => !toggle().disabled && q('#robots-settings-form .form-error').textContent);
    assert.equal(q('#robots-settings-form .form-error').textContent, 'Unable to save <b>changes</b>');
    assert(!q('#robots-settings-form .form-error b'));
    assert.match(status(), /unconfirmed/);
    assert(state.settings.ignore_robots && !toggle().checked && !save().disabled);
    state.fail = false;
    save().click();
    await wait(() => !toggle().disabled && status().includes('followed'));
    assert.deepEqual(changes().at(-1).body, { ignore_robots: false });
    assert(!q('#robots-settings-form .form-error').textContent);
    w.location.hash = '#/jobs';
    await wait(() => q('#jobs-container'));
    assert(!q(retry));
    console.log('PASS Persistence on page return, escaped error, draft preservation, retry and switching robots checks back on');
  } finally { w.close(); }
}

(async () => {
  await admin();
  const { w, q, state } = workspace('model');
  try {
    await wait(() => q('#main').textContent.includes('Administrator access required'));
    assert(!q('#ignore-robots'));
    assert(!state.calls.some(call => call.endpoint.includes('/admin/')));
    assert.deepEqual(errors, []);
    console.log('PASS Administrator-only controls with no unexpected requests or DOM errors');
  } finally { w.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
