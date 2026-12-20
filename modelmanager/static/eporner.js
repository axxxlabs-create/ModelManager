'use strict';

// Preview tokens and imported names stay in memory for this view only.
window.MMEporner = async function ({
  api, esc, id, icon, badge, check, panel, linkbtn, external, pageHeader, notice
}) {
  const base = '/admin/eporner', pageSize = 20;
  const {pages} = await api(base);
  const source = `<fieldset class="stack" id="ep-source">
    <div class="button-row" role="group" aria-label="Directory source">
      <button type="button" class="btn" id="ep-web" aria-pressed="true">${icon('globe')}Public pages</button>
      <button type="button" class="btn" id="ep-files" aria-pressed="false">${icon('file')}Saved pages</button>
    </div>
    <details>
      <summary>Female directory · Age up to 32 · View filters</summary>
      <p>Maximums in inches — height 79.57885866, bust 47, waist 28, hips 36.
        Cup sizes BB, C, D or DD. Ethnicity Caucasian. Black, blue, green or grey eyes.</p>
      <p>These filters apply to the directory search. Model Manager does not use them as profile details.</p>
    </details>
    <small class="muted" id="ep-file-help" hidden>Choose one or more matching public pages saved as HTML (up to 4 MiB) or MHTML (up to 32 MiB).
      Reading files works offline. Pages without a new file keep their preview.</small>
    <div class="ep-pages">${pages.map(({number, url}) => `
      <section class="stack-sm">
        ${external('Page ' + number, url, 'text-button')}
        <input id="ep-file-${id(number)}" aria-label="Saved file for page ${id(number)}" type="file"
          accept=".html,.htm,.mhtml,.mht,text/html,multipart/related" hidden>
        <output id="ep-status-${id(number)}" aria-live="polite">Ready</output>
      </section>`).join('')}
    </div>
    ${check('rights_confirmed','I have permission to import the selected profiles and any requested pages.')}
    <div class="button-row">
      <button type="button" class="btn btn-primary" id="ep-live">${icon('scan')}Scan all 3 pages</button>
      <button type="button" class="btn btn-primary" id="ep-local" hidden>${icon('file')}Read saved pages</button>
      <small class="muted" id="ep-progress" role="status"></small>
    </div>
  </fieldset>`;
  const preview = `<fieldset class="stack" id="ep-review">
    <div id="ep-summary" role="status"></div>
    <div id="ep-alerts" class="stack-sm"></div>
    <div class="button-row">
      <button type="button" class="btn btn-small" id="ep-select-all">Select all new</button>
      <button type="button" class="btn btn-small" id="ep-clear">Clear selection</button>
      <small id="ep-count" role="status"></small>
    </div>
    <div class="stack-sm">
      ${check('capture','Also fetch profile HTML online for review in Shared URLs (up to 120 per hour).')}
      <div class="button-row">
        <button type="button" id="ep-import" class="btn btn-primary">${icon('plus')}Add selected</button>
        <small class="muted">Private drafts only. Existing profiles stay unchanged.</small>
      </div>
      <div id="ep-result" role="status" tabindex="-1"></div>
    </div>
    <div class="button-row" id="ep-toolbar">
      <input type="search" id="ep-search" placeholder="Find a model…" aria-label="Find a model" maxlength="120">
      <select id="ep-filter" aria-label="Filter profiles">
        <option value="all">All profiles</option><option value="new">New profiles</option>
        <option value="similar">Name matches</option><option value="known">In Model Manager</option>
      </select>
    </div>
    <div id="ep-list"></div>
    <nav class="pagination" aria-label="Preview pages" hidden>
      <p id="ep-range"></p>
      <div class="button-row">
        <button type="button" class="btn" id="ep-prev">Previous</button>
        <button type="button" class="btn" id="ep-next">Next</button>
      </div>
    </nav>
  </fieldset>`;
  const html = `<div id="eporner">
    ${pageHeader('Import Eporner models','Review names and profile links from your filtered directory before adding them to Models.','','Administration')}
    <div class="stack">
      ${panel('Directory pages', source)}
      <div id="ep-preview" hidden>${panel('Review profiles',preview)}</div>
    </div>
  </div>`;

  function mount() {
    const root = document.getElementById('eporner');
    const get = selector => root.querySelector(selector);
    const rights = get('[name=rights_confirmed]'), capture = get('[name=capture]');
    const file = page => get('#ep-file-' + page.number);
    const status = page => get('#ep-status-' + page.number);
    const result = get('#ep-result');
    const key = row => row.url.toLowerCase();
    const omitted = new Set(), added = new Set();
    let offline = false, busy = false, rows = [], offset = 0;
    const selected = row => !row.existing_id && !omitted.has(key(row));
    const similar = row => !row.existing_id && (row.similar_ids.length || row.repeatedName);

    function controls() {
      get('#ep-source').disabled = get('#ep-review').disabled = busy;
      get('#ep-live').disabled = !rights.checked;
      get('#ep-local').disabled = !rights.checked || !pages.some(p => file(p).files.length);
      for (const page of pages) {
        const retry = get('[data-retry="' + page.number + '"]');
        if (retry) retry.disabled = !rights.checked || (offline && !file(page).files.length);
      }
      const count = rows.filter(selected).length;
      get('#ep-count').textContent = count + ' selected across all results';
      get('#ep-select-all').disabled = !rows.some(row => !row.existing_id && !selected(row));
      get('#ep-clear').disabled = !count;
      get('#ep-import').disabled = !count || !rights.checked;
      capture.disabled = !count;
    }

    function sourceMode(saved) {
      offline = saved;
      capture.checked = false;
      get('#ep-web').setAttribute('aria-pressed', String(!saved));
      get('#ep-files').setAttribute('aria-pressed', String(saved));
      get('#ep-live').hidden = saved;
      get('#ep-local').hidden = get('#ep-file-help').hidden = !saved;
      for (const page of pages) file(page).hidden = !saved;
      controls();
    }

    function modelLink(modelID, text) {
      return `<a href="#/models/${id(modelID)}" target="_blank" rel="noopener noreferrer">${esc(text)} #${id(modelID)}</a>`;
    }

    function rowHtml(row) {
      const known = id(row.existing_id);
      const info = `<span class="ep-info"><strong>${esc(row.name)}</strong>
        <small>Page ${row.numbers.join(', ')} · ${esc(new URL(row.url).pathname)}</small></span>`;
      return `<div class="ep-model">
        ${known ? `<div class="check-field">${icon('check','icon-sm')}${info}</div>` :
          `<label class="check-field"><input type="checkbox" data-pick="${esc(key(row))}" ${selected(row) ? 'checked' : ''}>${info}</label>`}
        <div class="ep-status">
          ${known ? modelLink(known, added.has(known) ? 'Added' : 'Existing') :
            similar(row) ? badge('Same name', 'yellow') + row.similar_ids.slice(0,3).map(n => modelLink(n,'Model')).join('') : badge('New','violet')}
          ${external('Profile',row.url,'text-button')}
        </div></div>`;
    }

    function drawList() {
      const text = get('#ep-search').value.trim().toLowerCase(), mode = get('#ep-filter').value;
      const filtered = rows.filter(row => (mode === 'all' || (mode === 'new' && !row.existing_id) ||
        (mode === 'known' && row.existing_id) || (mode === 'similar' && similar(row))) &&
        (!text || row.name.toLowerCase().includes(text) || key(row).includes(text)));
      if (offset >= filtered.length) offset = 0;
      const visible = filtered.slice(offset, offset + pageSize);
      get('#ep-list').innerHTML = visible.map(rowHtml).join('') || '<p class="muted">No profiles match this view.</p>';
      get('.pagination').hidden = filtered.length <= pageSize;
      get('#ep-range').textContent = `${offset + 1}–${offset + visible.length} of ${filtered.length}`;
      get('#ep-prev').disabled = !offset;
      get('#ep-next').disabled = offset + pageSize >= filtered.length;
      controls();
    }

    function review() {
      const unique = new Map(), counts = new Map();
      const complete = pages.filter(page => page.rows);
      for (const page of complete) {
        for (const row of page.rows) {
          const other = unique.get(key(row));
          if (other) {
            other.numbers.push(id(page.number));
            if (row.existing_id) other.existing_id = row.existing_id;
          } else {
            unique.set(key(row), {...row, numbers:[id(page.number)]});
            const name = row.name.toLowerCase();
            counts.set(name, (counts.get(name) || 0) + 1);
          }
        }
      }
      rows = Array.from(unique.values());
      for (const row of rows) row.repeatedName = counts.get(row.name.toLowerCase()) > 1;
      const existing = rows.filter(row => row.existing_id).length;
      const matches = rows.filter(similar).length;
      get('#ep-preview').hidden = !rows.length;
      get('#ep-summary').textContent = `${rows.length} unique profiles · ${rows.length - existing} new · ${existing} in Model Manager`;
      const missing = pages.filter(page => !page.rows).map(page => page.number);
      get('#ep-alerts').innerHTML =
        (missing.length ? notice('Partial preview. Missing pages — ' + missing.join(', ') + '. Only loaded profiles can be added.', 'warning') : '') +
        (matches ? notice(`${matches} new profiles share a name with another entry. Check the profile links. Different URLs create separate drafts.`,'warning') : '');
      drawList();
    }

    async function scan(targets) {
      if (busy || !rights.checked || !targets.length) return;
      busy = true;
      result.replaceChildren();
      capture.checked = false;
      get('#ep-search').value = '';
      get('#ep-filter').value = 'all';
      offset = 0;
      controls();
      try {
        for (const page of targets) {
          if (!root.isConnected) return;
          const number = page.number;
          page.rows = null;
          review();
          get('#ep-progress').textContent = `Reading page ${number}…`;
          status(page).innerHTML = '<span class="spinner small" aria-hidden="true"></span> Reading…';
          try {
            let body = {number, rights_confirmed:true};
            if (offline) {
              const saved = file(page).files[0];
              if (!saved || !saved.size || saved.size > 32 * 1024 * 1024) throw new Error('Choose a nonempty HTML file up to 4 MiB or MHTML file up to 32 MiB.');
              body = new FormData();
              body.set('number', String(number));
              body.set('rights_confirmed', '1');
              body.set('file', saved);
            }
            const found = await api(base + '/scan', {method:'POST', body});
            if (found.number !== number || !Array.isArray(found.rows)) throw new Error('Could not verify this page. Try a saved copy.');
            page.rows = found.rows;
            status(page).innerHTML = badge(`${found.rows.length} profiles`, 'green') + (offline ? ' · File' : ' · Web');
          } catch (error) {
            status(page).innerHTML = `<p>${esc(error.message)}</p>
              <button type="button" class="btn btn-small" data-retry="${id(number)}">Retry page ${id(number)}</button>`;
          }
          review();
        }
      } finally {
        busy = false;
        const completed = pages.filter(p => p.rows).length;
        get('#ep-progress').textContent = `${completed} of ${pages.length} pages read.` +
          (!offline && completed < pages.length ? ' Try Saved pages for any missing results.' : '');
        controls();
      }
    }

    async function commit() {
      const tokens = rows.filter(selected).map(row => row.token);
      const known = rows.filter(row => row.existing_id).length;
      if (busy || !tokens.length || !rights.checked) return;
      busy = true;
      controls();
      result.textContent = 'Adding selected profiles…';
      try {
        const {created, existing, queued, warning} = await api(base + '/import', {
          method:'POST', body:{tokens, confirmed:true, capture:capture.checked}
        });
        const linked = new Map([...created,...existing].map(model => [key(model), model.id]));
        for (const model of created) added.add(model.id);
        for (const page of pages) {
          for (const row of page.rows || []) {
            if (linked.has(key(row))) row.existing_id = linked.get(key(row));
          }
        }
        capture.checked = false;
        get('#ep-filter').value = 'all';
        get('#ep-search').value = '';
        offset = 0;
        review();
        result.innerHTML = notice(`${created.length} added · ${known + existing.length} already in Models · ${queued} profile pages queued`, 'success') +
          (warning ? notice(warning,'warning') : '') +
          `<div class="button-row">${linkbtn('Open models','#/models?tag=Eporner','users','btn-small')}
             ${queued ? linkbtn('Shared URLs','#/admin/shares','link','btn-small') : ''}</div>`;
      } catch (error) {
        result.innerHTML = notice(error.message,'error');
      } finally {
        busy = false;
        controls();
        if (root.isConnected) result.focus();
      }
    }

    get('#ep-web').onclick = () => sourceMode(false);
    get('#ep-files').onclick = () => sourceMode(true);
    get('#ep-live').onclick = () => scan(pages);
    get('#ep-local').onclick = () => scan(pages.filter(p => file(p).files.length));
    get('#ep-source').addEventListener('click', event => {
      const retry = event.target.closest('[data-retry]');
      if (retry) scan(pages.filter(p => p.number === Number(retry.dataset.retry)));
    });
    rights.onchange = controls;
    for (const page of pages) {
      file(page).onchange = () => {
        page.rows = null;
        status(page).textContent = file(page).files.length ? 'Ready to read' : 'Choose a saved page';
        get('#ep-progress').textContent = '';
        result.replaceChildren();
        review();
      };
    }
    get('#ep-import').onclick = commit;
    get('#ep-select-all').onclick = () => { omitted.clear(); drawList(); };
    get('#ep-clear').onclick = () => { rows.forEach(row => omitted.add(key(row))); drawList(); };
    get('#ep-list').onchange = event => {
      if (!event.target.matches('[data-pick]')) return;
      const {checked, dataset} = event.target;
      if (checked) omitted.delete(dataset.pick); else omitted.add(dataset.pick);
      controls();
    };
    get('#ep-search').oninput = get('#ep-filter').onchange = () => { offset = 0; drawList(); };
    function turn(step) {
      offset = Math.max(0, offset + step * pageSize);
      drawList();
      get('#ep-toolbar').scrollIntoView({block:'start'});
    }
    get('#ep-prev').onclick = () => turn(-1);
    get('#ep-next').onclick = () => turn(1);
    sourceMode(false);
  }
  return {html, mount};
};
