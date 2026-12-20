/* Profile lookups are scoped to one open editor. Never transmit a name on input. */
window.attachProfileLookup = function attachProfileLookup(form, helpers) {
  'use strict';
  const {api, esc, external, icon} = helpers;
  const find = selector => form.querySelector(selector);
  const all = selector => Array.from(form.querySelectorAll(selector));
  const get = key => form.elements.namedItem(key);
  const name = get('name'), originalName = name.value.trim();
  const panel = find('#profile-lookup');
  if (!panel) return () => [];
  const sites = {freeones: 'FreeOnes', onlyfans: 'OnlyFans', babepedia: 'Babepedia'};
  const preferred = Object.prototype.hasOwnProperty.call(sites, helpers.preferredSite) ? helpers.preferredSite : '';
  const labels = {
    bio: 'Bio', height_cm: 'Height (cm)', weight_kg: 'Weight (kg)', measurements: 'Measurements',
    appearance: 'Appearance', likes: 'Likes', dislikes: 'Dislikes', links: 'Add to profile links'
  };
  const extra = {
    aliases: 'Aliases', birth_date: 'Birth date as listed', birthplace: 'Birthplace', nationality: 'Nationality',
    professions: 'Professions', career_status: 'Career status', career_start: 'Career start',
    career_end: 'Career end', years_active: 'Years active'
  };
  panel.innerHTML = `
    <div class="lookup-head"><strong>Look up profile details</strong>
      <button type="button" class="text-button" id="lookup-paste" aria-expanded="false" aria-controls="lookup-pasted">${icon('file','icon-sm')}Paste text</button>
    </div>
    <div class="lookup-sites">${Object.entries(sites).map(([id, label]) =>
      `<button type="button" class="btn" data-provider="${id}" aria-pressed="false">${icon('search','icon-sm')}${label}</button>`).join('')}</div>
    <div class="lookup-help"><span>Choose a public profile you have permission to check.</span>
      <button type="button" class="text-button" id="lookup-exact">Use a link or @handle</button>
    </div>
    <div id="lookup-controls" hidden>
      <label id="lookup-target-label" class="field-label" for="lookup-target">Profile URL or @handle</label>
      <div class="lookup-address">
        <input type="text" id="lookup-target" placeholder="Paste a profile URL or @handle" autocomplete="off" autocorrect="off" spellcheck="false" maxlength="2048">
        <button type="button" class="btn" id="lookup-retry">Look up</button>
      </div>
      <div id="lookup-pasted" hidden>
        <div class="lookup-head"><label for="lookup-text" class="field-label">Public profile text</label>
          <button type="button" class="text-button" id="lookup-open">Open .txt file</button>
          <input type="file" id="lookup-file" accept=".txt,text/plain" hidden>
        </div>
        <textarea id="lookup-text" rows="4" maxlength="50000" placeholder="Paste a public bio or a copied profile with its URL. You can paste FreeOnes and Babepedia together."></textarea>
        <div class="lookup-help"><span>Preview text locally without contacting the site.</span>
          <button type="button" class="btn btn-small" id="lookup-parse">Preview text</button>
        </div>
      </div>
    </div>
    <div id="lookup-status" role="status"></div>
    <div id="lookup-preview"></div>
    <div id="lookup-staged"></div>`;

  const target = find('#lookup-target'), pasted = find('#lookup-pasted'), textBox = find('#lookup-text');
  const status = find('#lookup-status'), results = find('#lookup-preview'), staged = find('#lookup-staged');
  const controls = find('#lookup-controls'), exact = find('#lookup-exact'), paste = find('#lookup-paste');
  const buttons = all('#profile-lookup [data-provider]');
  const history = [], previous = new Map();
  let query = '', selected = '', timer, request, preview;
  const displayName = () => name.value.trim();
  const usable = value => /[\p{L}\p{N}]/u.test(value) && !/^Unidentified #\d+$/i.test(value);

  function siteFor(value) {
    if (/^@[\w.]+$/.test(value)) return 'onlyfans';
    try {
      const domain = new URL(value).hostname.replace(/^www\./, '');
      return Object.keys(sites).find(id => domain === id + '.com') || '';
    } catch { return ''; }
  }
  function linkFor(site) {
    if (query !== originalName) return '';
    return get('links').value.split('\n').map(line => line.split('|').pop().trim())
      .find(value => siteFor(value) === site) || '';
  }
  function tell(message = '', warn = false) {
    status.classList.toggle('lookup-warning', warn);
    status.textContent = message;
  }
  function stop() {
    if (request) request.abort();
    request = preview = null;
    results.replaceChildren();
    panel.removeAttribute('aria-busy');
    tell();
  }
  function choose(site) {
    selected = site;
    for (const button of buttons) {
      const key = button.dataset.provider;
      button.setAttribute('aria-pressed', String(key === site));
      const ready = previous.get(key)?.fields;
      button.classList.toggle('lookup-ready', !!ready && Object.keys(ready).some(field => field !== 'name'));
      button.title = ready ? 'View last ' + sites[key] + ' result' : 'Check ' + sites[key] + ' for public details';
    }
    find('#lookup-target-label').textContent = site === 'onlyfans' ? 'OnlyFans profile URL or @handle' :
      site ? sites[site] + ' profile URL' : 'Profile URL or OnlyFans @handle';
  }
  function openControls(show, withPaste = false) {
    controls.hidden = !show;
    exact.hidden = show;
    pasted.hidden = !withPaste;
    paste.setAttribute('aria-expanded', String(withPaste));
  }
  function refreshStaged() {
    if (!history.length) { staged.replaceChildren(); return; }
    const count = new Set(history.flatMap(entry => entry.sources.map(item => item.signature))).size;
    staged.innerHTML = `<div><strong>${esc([...new Set(history.map(entry => sites[entry.site]))].join(' · '))}</strong>
      <p>${count ? `${count} selected detail${count === 1 ? '' : 's'} will be saved as private evidence.` : 'Profile link added to the form.'} Save the model to keep changes.</p></div>
      <button type="button" class="text-button" id="lookup-undo">Undo last</button>`;
  }
  function revert() {
    const last = history.pop();
    if (!last) return;
    for (const [key, {before, after}] of Object.entries(last.changes)) {
      if (get(key).value === after) get(key).value = before;
    }
    refreshStaged();
  }
  function nameChanged(immediate = false) {
    clearTimeout(timer);
    const next = displayName();
    if (next !== query) {
      stop();
      while (history.length) revert();
      previous.clear();
      query = next;
      target.value = textBox.value = '';
      // A shortcut can preselect a source. Only an explicit lookup sends the name.
      choose(preferred);
      openControls(Boolean(preferred));
    }
    if (!usable(next)) { panel.hidden = true; return; }
    if (immediate) panel.hidden = false;
    else if (panel.hidden) timer = setTimeout(() => { panel.hidden = false; }, 400);
  }
  name.addEventListener('input', e => { if (!e.isComposing) nameChanged(); });
  name.addEventListener('compositionend', () => nameChanged());
  name.addEventListener('blur', () => nameChanged(true));
  name.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing) return;
    e.preventDefault();
    nameChanged(true);
    if (!panel.hidden) (preferred ? target : buttons[0]).focus();
  });
  nameChanged(true);
  form.closest('dialog').addEventListener('close', () => {
    clearTimeout(timer);
    stop();
  }, {once: true});

  function showPreview(result) {
    preview = result;
    const {fields, url, name_matches: matches, provider, message} = result;
    const items = Object.entries(labels).filter(([key]) => fields[key]);
    const extras = Object.keys(extra).filter(key => fields[key]);
    if (!items.length && !extras.length) {
      tell(message || 'No profile details found.', true);
      results.innerHTML = external('Check profile on ' + sites[provider], url, 'text-button');
      return;
    }
    tell(matches ? 'Check the source and choose which details to use.' :
      'The source name differs or is missing. Verify this profile before selecting details.', !matches);
    const oldValues = {};
    const row = (key, label, value, privateOnly = false) => {
      const link = key === 'links';
      const current = privateOnly || link ? '' : get(key).value;
      oldValues[key] = current;
      const conflict = current.trim() && current.trim() !== value;
      const checked = !link && !privateOnly && !current.trim() && matches;
      const related = [];
      for (const [site, other] of previous) {
        if (site !== provider && other.name_matches && matches && other.fields[key] && other.fields[key] !== value)
          related.push(`<small>${esc(sites[site])} · ${esc(other.fields[key])}</small>`);
      }
      return `<label class="lookup-row"><input type="checkbox" data-pick="${key}" ${checked ? 'checked' : ''}>
        <span><strong>${esc(label)}</strong><span class="lookup-value">${esc(value)}</span>
        ${current.trim() ? `<small class="${conflict ? 'lookup-warning' : ''}">${conflict ? 'Replaces ' + esc(current) : 'Already in the form'}</small>` : ''}
        ${related.join('')}</span></label>`;
    };
    const linkExists = get('links').value.split('\n').some(line => line.split('|').pop().trim().replace(/\/$/, '') === url.replace(/\/$/, ''));
    results.innerHTML = `<div class="lookup-head"><strong>${esc(fields.name || 'Unnamed profile')} <small class="lookup-method">${result.method === 'pasted' ? 'Pasted text' : 'Public page'}</small></strong>
        ${external(sites[provider], url, 'text-button')}</div>
      <div class="lookup-rows">${items.map(([key, label]) => row(key, label, fields[key])).join('')}
        ${linkExists ? '' : row('links', labels.links, url)}</div>
      ${extras.length ? `<details class="lookup-extra"><summary>Personal and career details (${extras.length})</summary>
        <p>These stay in private evidence. Dates are kept as written.</p>
        ${extras.map(key => row(key, extra[key], fields[key], true)).join('')}</details>` : ''}
      <div class="lookup-actions">
        <button type="button" class="btn btn-primary" id="lookup-apply">Apply selected</button>
        <button type="button" class="btn" id="lookup-keep">Evidence only</button>
        <button type="button" class="text-button" id="lookup-dismiss">Dismiss</button></div>`;
    find('#lookup-apply').onclick = () => apply(false, oldValues);
    find('#lookup-keep').onclick = () => apply(true, oldValues);
    find('#lookup-dismiss').onclick = stop;
  }

  function apply(evidenceOnly, oldValues) {
    if (!preview || displayName() !== query) { nameChanged(true); return; }
    const keys = all('#lookup-preview [data-pick]:checked').map(box => box.dataset.pick);
    const {provider, url, fields, signatures, method} = preview;
    if (!keys.length || (evidenceOnly && keys.every(key => key === 'links'))) {
      tell('Select at least one detail first.', true);
      return;
    }
    // A manual edit made while the preview was open must be reviewed afresh.
    if (!evidenceOnly && keys.some(key => key in labels && key !== 'links' && get(key).value !== oldValues[key])) {
      showPreview(preview);
      tell('The form changed. Review the updated choices before applying.', true);
      return;
    }
    const changes = {}, sources = [];
    for (const key of keys) {
      if (key !== 'links') sources.push({provider, url, method, field: key, value: fields[key], signature: signatures[key]});
      if (evidenceOnly || key in extra) continue;
      const input = get(key), before = input.value;
      if (key === 'links') {
        if (before.split('\n').some(line => line.split('|').pop().trim() === url)) continue;
        input.value = [before.trimEnd(), sites[provider] + ' | ' + url].filter(Boolean).join('\n');
      } else input.value = fields[key];
      changes[key] = {before, after: input.value};
    }
    history.push({site: provider, changes, sources});
    stop();
    openControls(false);
    choose('');
    textBox.value = target.value = '';
    refreshStaged();
  }

  // Handle a copied FreeOnes bio followed by a Babepedia profile. Split by
  // page structure before parsing, so no claim is attributed to both sites.
  function pastedPair(raw) {
    const first = raw.match(/^https:\/\/(?:www\.)?freeones\.com\/[\w-]+\/bio\/?(?=\s)/i);
    const last = raw.match(/https:\/\/(?:www\.)?babepedia\.com\/babe\/[^\s]+$/i);
    if (!first || !last || !/^\s*Personal info\s*$/im.test(raw)) return null;
    const boundary = raw.search(/^(?:Also known as\s*:|[^\r\n]{1,120} Biography\s*\r?\nPersonal\s*$)/im);
    if (boundary <= raw.search(/^\s*Personal info\s*$/im)) return null;
    return [
      {provider: 'freeones', target: first[0], profile_text: raw.slice(0, boundary).trim()},
      {provider: 'babepedia', target: last[0], profile_text: raw.slice(boundary, last.index).trim()}
    ];
  }

  async function lookup(site, manual = false) {
    if (displayName() !== query) { nameChanged(true); return; }
    stop();
    if (!site) { tell('Enter a profile URL or an OnlyFans @handle.', true); target.focus(); return; }
    choose(site);
    openControls(true, manual);
    const body = {provider: site, name: query, target: target.value.trim()};
    if (manual) {
      if (!textBox.value.trim()) { tell('Paste profile text to preview.', true); textBox.focus(); return; }
      body.profile_text = textBox.value.trim();
    }
    const active = new AbortController();
    request = active;
    panel.setAttribute('aria-busy', 'true');
    tell(manual ? 'Reading profile text…' : 'Checking ' + sites[site] + '…');
    const timeout = setTimeout(() => active.abort(), 24000);
    try {
      const pair = manual && pastedPair(body.profile_text);
      const inputs = pair && body.target === pair[0].target ? pair.map(part => ({name: query, ...part})) : [body];
      // Each POST updates the same per-editor rate limit. Process these in
      // order so a first-time two-page paste can't race on a new counter.
      const fetched = [];
      for (const item of inputs) {
        if (request !== active) return;
        fetched.push(await api('/models/profile-lookup', {method: 'POST', body: item, signal: active.signal}));
      }
      if (request !== active || query !== displayName() || !form.isConnected) return;
      for (const result of fetched) previous.set(result.provider, result);
      const result = fetched[0];
      target.value = result.url;
      choose(result.provider);
      showPreview(result);
      if (fetched.length === 2) {
        openControls(true);
        tell('Two pages detected. Review FreeOnes below, then tap Babepedia to compare. ' + status.textContent,
          !result.name_matches || !!result.message);
      }
    } catch (error) {
      if (request === active) tell(active.signal.aborted ? 'Lookup timed out. Check the address or paste profile text.' : error.message, true);
    } finally {
      clearTimeout(timeout);
      if (request === active) { request = null; panel.removeAttribute('aria-busy'); }
    }
  }
  for (const button of buttons) button.addEventListener('click', () => {
    const site = button.dataset.provider;
    const entered = target.value.trim();
    const explicit = siteFor(entered) === site || (selected === site && entered);
    if (!pasted.hidden && textBox.value.trim()) {
      if (entered && !explicit) { tell('Check the source link before previewing pasted text.', true); return; }
      lookup(site, true);
      return;
    }
    stop();
    choose(site);
    openControls(true);
    const cached = previous.get(site);
    target.value = explicit ? entered : cached?.url || linkFor(site);
    if (cached && target.value === cached.url && !cached.message) showPreview(cached);
    else lookup(site);
  });
  exact.onclick = () => { openControls(true); target.focus(); };
  paste.onclick = () => {
    stop();
    openControls(true, pasted.hidden);
    (pasted.hidden || !target.value ? target : textBox).focus();
  };
  target.addEventListener('input', () => { stop(); choose(siteFor(target.value.trim()) || selected); });
  target.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.isComposing) {
      e.preventDefault();
      if (pasted.hidden) find('#lookup-retry').click();
      else textBox.focus();
    }
  });
  textBox.addEventListener('input', () => {
    stop();
    const raw = textBox.value.trim();
    const found = raw.match(/^https:\/\/[^\s]+/i) || raw.match(/https:\/\/[^\s]+$/i);
    if (found && siteFor(found[0])) { target.value = found[0]; choose(siteFor(found[0])); }
  });
  const file = find('#lookup-file');
  find('#lookup-open').onclick = () => file.click();
  file.onchange = async () => {
    const source = file.files[0], before = query;
    file.value = '';
    if (!source) return;
    if (source.size > 200000 || !source.name.toLowerCase().endsWith('.txt')) {
      tell('Choose a plain text file up to 200 KB.', true);
      return;
    }
    try {
      const raw = await source.text();
      if (before !== query || !form.isConnected || pasted.hidden) return;
      if (raw.length > 50000 || raw.includes('\u0000') || raw.includes('\uFFFD')) {
        tell('Use a UTF-8 text file with at most 50,000 characters.', true);
        return;
      }
      textBox.value = raw;
      textBox.dispatchEvent(new Event('input'));
      tell('File loaded. Check the source, then choose Preview text.');
    } catch { tell('Could not read the file. Paste the profile text instead.', true); }
  };
  const currentSite = () => siteFor(target.value.trim()) || selected;
  find('#lookup-retry').onclick = () => lookup(currentSite());
  find('#lookup-parse').onclick = () => lookup(currentSite(), true);
  staged.addEventListener('click', e => {
    if (e.target.closest('#lookup-undo')) { stop(); revert(); }
  });
  return () => {
    if (displayName() !== query) {
      nameChanged(true);
      throw new Error('The name changed. Review the form before saving.');
    }
    const sources = new Map();
    for (const step of history) for (const entry of step.sources) sources.set(entry.signature, entry);
    if (sources.size > 60) throw new Error('Undo a selection to keep at most 60 evidence entries.');
    return [...sources.values()];
  };
};
