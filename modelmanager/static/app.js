/* Model Manager — no external scripts or client build step. */
(() => {
  'use strict';
  const $ = (selector, context = document) => context.querySelector(selector);
  const $$ = (selector, context = document) => [...context.querySelectorAll(selector)];
  const state = { user: null, csrf: '', session: {}, settings: {}, route: 'dashboard', params: new URLSearchParams(), pageToken: 0, dialogHandler: null, models: [], selection: new Set(), jobTimer: null, lastFocus: null };
  const paths = {
    grid: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
    users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/><circle cx="9" cy="7" r="4"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2"/>',
    image: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
    video: '<rect x="3" y="5" width="13" height="14" rx="2"/><path d="m16 10 5-3v10l-5-3z"/>',
    folder: '<path d="M21 19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2z"/>',
    layers: '<path d="m12 3 10 6-10 6L2 9zm-10 12 10 6 10-6M2 12l10 6 10-6"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4m4-7 5-5 5 5m-5-5v12"/>',
    link: '<path d="M10 13a5 5 0 0 0 7 .2l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7-.2l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
    plug: '<path d="m7 3 3 3m7-3-3 3M6 7l11 11M7 6l-3 3a5 5 0 0 0 7 7l3-3m-7 3-4 5m12-14 6-6m-1 8 2-2"/>',
    check: '<path d="m5 12 4 4L19 6"/>',
    review: '<path d="M9 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4M9 3v4h6V3H9zM9 14l2 2 8-8"/>',
    heart: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8z"/>',
    settings: '<path d="m9 3-.7 2.4-2 .9L4 5.7 2 9l1.8 1.7v2.6L2 15l2 3.3 2.3-.6 2 .9L9 21h4l.7-2.4 2-.9 2.3.6 2-3.3-1.8-1.7v-2.6L20 9l-2-3.3-2.3.6-2-.9L13 3z"/><circle cx="11" cy="12" r="3"/>',
    shield: '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6z"/><path d="m8 12 3 3 5-6"/>',
    activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    chevron: '<path d="m9 5 7 7-7 7"/>',
    back: '<path d="m15 5-7 7 7 7"/>',
    arrow: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
    external: '<path d="M15 3h6v6m0-6L10 14M9 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4"/>',
    close: '<path d="m6 6 12 12M6 18 18 6"/>',
    menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1"/>',
    moon: '<path d="M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10z"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4m7 14 5-5-5-5M9 12h12"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    refresh: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 7a7 7 0 0 1 12-1l2 6M4 12l2 6a7 7 0 0 0 12-1"/>',
    edit: '<path d="m16 3 5 5-12 12-6 1 1-6zM14 5l5 5"/>',
    trash: '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
    lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/>',
    globe: '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18M5 6h14M5 18h14"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7h.01"/>',
    alert: '<path d="m12 3 10 18H2zM12 9v5M12 17h.01"/>',
    tag: '<path d="M20 13 11 22 2 13V3h10z"/><circle cx="7" cy="8" r="1"/>',
    star: '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9z"/>',
    like: '<path d="M7 10v11H3V10h4zm0 0 5-7c2 0 3 2 2 5h5a2 2 0 0 1 2 2l-2 9a2 2 0 0 1-2 2H7"/>',
    dislike: '<path d="M7 14V3H3v11h4zm0 0 5 7c2 0 3-2 2-5h5a2 2 0 0 0 2-2l-2-9a2 2 0 0 0-2-2H7"/>',
    comment: '<path d="M21 12a9 9 0 0 1-9 9 10 10 0 0 1-4-.9L3 21l.9-5A10 10 0 0 1 3 12a9 9 0 0 1 18 0z"/>',
    spark: '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5zM20 2v4m-2-2h4"/>',
    scan: '<path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M8 10h.01M16 10h.01M8 16c2 2 6 2 8 0"/>',
    database: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 4 18 4 18 0V5M3 12c0 4 18 4 18 0"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h5"/>',
    flag: '<path d="M4 22V3m0 1c6-4 10 4 16 0v11c-6 4-10-4-16 0"/>',
    copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
    stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
  };
  const icon = (name, cls = '') => `<svg class="icon ${cls}" viewBox="0 0 24 24" aria-hidden="true">${paths[name] || paths.file}</svg>`;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
  const initials = value => String(value || '?').trim().split(/\s+/).slice(0, 2).map(part => part[0] || '').join('').toUpperCase();
  const num = value => Number.isFinite(Number(value)) ? Number(value).toLocaleString() : '—';
  const human = value => String(value || '').replace(/[_-]/g, ' ').replace(/\b\w/g, letter => letter.toUpperCase());
  const id = value => Number.isInteger(Number(value)) && Number(value) > 0 ? Number(value) : 0;
  const safeURL = value => { try { const u = new URL(String(value)); return ['https:', 'http:'].includes(u.protocol) && !u.username && !u.password ? u.href : ''; } catch { return ''; } };
  const localURL = value => { try { const u = new URL(String(value || ''), location.origin); return value && u.origin === location.origin && u.pathname.startsWith('/api/') ? u.pathname + u.search : ''; } catch { return ''; } };
  const bytes = value => { let n = Number(value) || 0; const units = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; } return `${n.toFixed(i && n < 100 ? 1 : 0)} ${units[i]}`; };
  const date = value => { if (!value) return '—'; const d = new Date(typeof value === 'number' ? value * 1000 : value); return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }); };
  const time = value => { if (!value) return ''; const d = new Date(typeof value === 'number' ? value * 1000 : value); return Number.isNaN(d.getTime()) ? '' : d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }); };
  const items = result => Array.isArray(result) ? result : result?.items || result?.results || [];
  const object = (result, key) => result?.[key] && !Array.isArray(result[key]) ? result[key] : result?.item || result;
  const isAdmin = () => state.user?.role === 'administrator';
  const canCreateModel = () => ['administrator', 'model'].includes(state.user?.role);
  const editable = item => Boolean(state.user && (typeof item?.can_edit === 'boolean' ? item.can_edit : isAdmin() || item?.owner_id === state.user.id));
  const qs = data => { const out = new URLSearchParams(); for (const [key, value] of Object.entries(data)) if (value !== '' && value != null && value !== false) out.set(key, String(value)); return out.toString(); };
  const badge = (text, color = '') => `<span class="badge ${color ? `badge-${color}` : ''}">${esc(text)}</span>`;
  const status = value => badge(human(value || 'Unknown'), ({ published: 'green', public: 'green', succeeded: 'green', active: 'green', granted: 'green', approved: 'green', ready: 'green', running: 'blue', pending: 'yellow', queued: 'yellow', unassigned: 'yellow', needs_review: 'yellow', open: 'yellow', draft: 'violet', private: 'violet', unconfirmed: 'yellow', failed: 'red', suspended: 'red', revoked: 'red', rejected: 'red', cancelled: '', manual: '', credentials_required: 'yellow', disabled: '', resolved: 'green', dismissed: '' })[value] || '');
  const btn = (label, action, ico = '', cls = '', attrs = '') => `<button type="button" class="btn ${cls}" data-action="${esc(action)}" ${attrs}>${ico ? icon(ico) : ''}${esc(label)}</button>`;
  const linkbtn = (label, href, ico = '', cls = '') => `<a class="btn ${cls}" href="${esc(href)}">${ico ? icon(ico) : ''}${esc(label)}</a>`;
  const external = (label, url, cls = '') => { const safe = safeURL(url); return safe ? `<a class="${cls}" href="${esc(safe)}" target="_blank" rel="noopener noreferrer">${esc(label)}${icon('external', 'icon-sm')}</a>` : ''; };
  const notice = (text, variant = 'info') => `<div class="notice notice-${esc(variant)}">${icon(variant === 'error' || variant === 'warning' ? 'alert' : 'info')}<span>${esc(text)}</span></div>`;
  const pageHeader = (title, description, actions = '', eyebrow = '') => `<div class="page-header"><div>${eyebrow ? `<div class="eyebrow">${esc(eyebrow)}</div>` : ''}<h1>${esc(title)}</h1>${description ? `<p>${esc(description)}</p>` : ''}</div>${actions ? `<div class="page-actions">${actions}</div>` : ''}</div>`;
  const empty = (title, description, ico = 'folder', action = '', compact = false) => `<div class="empty-state${compact ? ' compact' : ''}"><div class="empty-icon">${icon(ico)}</div><h2>${esc(title)}</h2><p>${esc(description)}</p>${action}</div>`;
  const panel = (title, body, action = '', description = '') => `<section class="panel"><div class="panel-header"><div><h2>${esc(title)}</h2>${description ? `<p>${esc(description)}</p>` : ''}</div>${action}</div><div class="panel-body">${body}</div></section>`;
  const csv = value => Array.isArray(value) ? value.join(', ') : value || '';
  const csvArray = value => [...new Set(String(value || '').split(',').map(v => v.trim()).filter(Boolean))];
  const nullableNumber = value => String(value ?? '').trim() ? Number(value) : null;
  let fieldSequence = 0;
  const field = (name, label, value = '', opts = {}) => {
    const fieldId = `mm-field-${++fieldSequence}`;
    const common = `name="${esc(name)}" id="${fieldId}" ${opts.required ? 'required' : ''} ${opts.attrs || ''}`;
    let control;
    if (opts.type === 'textarea') control = `<textarea ${common} rows="${opts.rows || 4}" ${opts.placeholder ? `placeholder="${esc(opts.placeholder)}"` : ''}>${esc(value)}</textarea>`;
    else if (opts.options) control = `<select ${common}>${opts.options.map(option => { const pair = Array.isArray(option) ? option : [option, human(option)]; return `<option value="${esc(pair[0])}" ${String(value) === String(pair[0]) ? 'selected' : ''}>${esc(pair[1])}</option>`; }).join('')}</select>`;
    else control = `<input ${common} type="${esc(opts.type || 'text')}" value="${esc(value)}" ${opts.placeholder ? `placeholder="${esc(opts.placeholder)}"` : ''}>`;
    return `<div class="field ${opts.full ? 'full' : ''}"><label for="${fieldId}">${esc(label)}</label>${control}${opts.help ? `<span class="field-help">${esc(opts.help)}</span>` : ''}</div>`;
  };
  const check = (name, label, checked = false, required = false) => `<label class="check-field"><input type="checkbox" name="${esc(name)}" ${checked ? 'checked' : ''} ${required ? 'required' : ''}><span>${esc(label)}</span></label>`;
  function toast(message, kind = 'success') {
    const el = document.createElement('div'); el.className = `toast toast-${kind}`; el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    el.innerHTML = `${icon(kind === 'error' ? 'alert' : 'check')}<p>${esc(message)}</p><button type="button" aria-label="Dismiss notification">${icon('close')}</button>`;
    $('button', el).addEventListener('click', () => el.remove()); $('#toasts').append(el); while ($('#toasts').children.length > (window.innerWidth < 761 ? 1 : 3)) $('#toasts').firstElementChild.remove(); setTimeout(() => el.remove(), kind === 'error' ? 11000 : 6500);
  }
  async function api(path, options = {}) {
    const method = options.method || 'GET'; const headers = { Accept: 'application/json', ...(options.headers || {}) };
    if (method !== 'GET' && method !== 'HEAD') headers['X-CSRF-Token'] = state.csrf;
    let body = options.body;
    if (body != null && !(body instanceof FormData)) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
    let response;
    try { response = await fetch(`/api/v1${path}`, { credentials: 'same-origin', ...options, method, headers, body }); }
    catch {
      throw Object.assign(new Error('Cannot reach the server. Check that Model Manager is running, then try again.'), { transport: true });
    }
    const retryAfter = response.status === 429 ? response.headers.get('Retry-After') : null;
    let result = {};
    if (response.status !== 204) {
      try {
        result = await response.json();
        if (!result || typeof result !== 'object') throw new SyntaxError();
      } catch (cause) {
        const message = response.status === 413 ? 'File or request too large (HTTP 413).'
          : `The server returned an unexpected response (HTTP ${response.status}).`;
        throw Object.assign(new Error(message), {
          status: response.status, retryAfter, transport: response.ok && !(cause instanceof SyntaxError)
        });
      }
    }
    if (!response.ok) { const error = new Error(result.error || result.message || `Request failed (${response.status}).`); error.status = response.status; error.retryAfter = retryAfter ?? result.retry_after; throw error; }
    if (result.csrf) state.csrf = result.csrf;
    return result;
  }
  async function refreshSession() { state.session = await api('/session'); state.user = state.session.user || null; state.csrf = state.session.csrf || ''; if (state.session.version) $('#app-version').textContent = state.session.version; }
  function navigate(route, params = {}) { const query = qs(params); const next = `#/${route}${query ? `?${query}` : ''}`; if (location.hash === next) renderRoute(); else location.hash = next; }
  function parseRoute() { let hash = location.hash.replace(/^#\/?/, ''); if (!hash) hash = state.session.setup_required ? 'setup' : state.user ? 'dashboard' : 'models'; const [route, query] = hash.split('?'); state.route = route.replace(/\/$/, ''); state.params = new URLSearchParams(query || ''); }
  function renderChrome() {
    const root = state.route.split('/')[0], admin = state.route.startsWith('admin/');
    const nav = (route, label, ico, count = '') => `<a class="nav-link ${state.route === route || (route !== 'dashboard' && root === route) || (route.startsWith('admin/') && state.route === route) ? 'active' : ''}" href="#/${route}">${icon(ico)}<span>${esc(label)}</span>${count ? `<span class="nav-count">${esc(count)}</span>` : ''}</a>`;
    const site = state.settings.site_name || 'Model Manager';
    $('#sidebar').innerHTML = `<a href="#/${state.user ? 'dashboard' : 'models'}" class="brand"><span class="brand-mark">M</span><span><span class="brand-name">${esc(site)}</span><span class="brand-subtitle">Media workspace</span></span></a><nav><div class="nav-section">Workspace</div>${state.user ? nav('dashboard', 'Overview', 'grid') : ''}${nav('models', 'Models', 'users')}${nav('media', 'Media library', 'image')}${nav('albums', 'Albums', 'folder')}${state.user ? nav('favorites', 'Favorites', 'heart') : ''}${state.user ? `<div class="nav-section">Organize & import</div>${nav('imports', 'Import media', 'download')}${nav('integrations', 'Integrations', 'plug')}${nav('jobs', 'Job queue', 'layers')}${nav('review', 'Review inbox', 'review')}` : ''}${isAdmin() ? `<div class="nav-section">Administration</div>${nav('admin/shares', 'Shared URLs', 'link')}${nav('admin/eporner', 'Eporner import', 'scan')}${nav('admin/users', 'People & roles', 'shield')}${nav('admin/reports', 'Moderation', 'flag')}${nav('admin/audit', 'Activity log', 'activity')}${nav('admin/settings', 'Settings', 'settings')}` : ''}</nav><div class="sidebar-bottom">${state.session.legacy_available && isAdmin() ? `<a href="/legacy" class="nav-link">${icon('external')}<span>Legacy tools</span></a>` : ''}<div class="sidebar-hint">${icon('lock')}<p>Private by default.<br>Publish only what you choose.</p></div>${state.user ? `<a class="account-chip" href="#/account"><span class="avatar">${esc(initials(state.user.display_name || state.user.username))}</span><span><span class="account-name">${esc(state.user.display_name || state.user.username)}</span><br><span class="account-role">${esc(state.user.role)}</span></span>${icon('settings')}</a>` : `<a class="account-chip" href="#/login"><span class="avatar">${icon('user')}</span><span><span class="account-name">Welcome</span><br><span class="account-role">Sign in to your workspace</span></span>${icon('chevron')}</a>`}</div>`;
    const titles = { dashboard: 'Overview', models: 'Models', media: 'Media library', albums: 'Albums', imports: 'Import media', integrations: 'Integrations', jobs: 'Job queue', review: 'Review inbox', favorites: 'Favorites', account: 'Your account', login: 'Sign in', register: 'Create account', setup: 'Set up your workspace', admin: ({ shares: 'Shared URLs', eporner: 'Eporner import', users: 'People & roles', reports: 'Moderation', audit: 'Activity log', settings: 'Settings' })[state.route.split('/')[1]] };
    $('#topbar').innerHTML = `${btn('', 'toggle-menu', 'menu', 'btn-ghost btn-icon mobile-toggle', 'aria-label="Open navigation" aria-controls="sidebar" aria-expanded="false"')}<div class="breadcrumb"><span class="workspace-crumb">${admin ? 'Administration' : 'Workspace'}</span>${icon('chevron', 'icon-sm workspace-crumb')}<strong>${esc(titles[root] || 'Workspace')}</strong></div><div class="topbar-spacer"></div><form id="global-search" class="global-search" role="search">${icon('search')}<label class="sr-only" for="global-query">Search media</label><input id="global-query" name="q" placeholder="Search your media…" autocomplete="off"></form><div class="topbar-actions">${btn('', 'toggle-mode', document.documentElement.dataset.mode === 'dark' ? 'sun' : 'moon', 'btn-ghost btn-icon mode-toggle', 'aria-label="Toggle light and dark theme"')}${state.user ? `<a class="avatar account-avatar" href="#/account" aria-label="Your account">${esc(initials(state.user.display_name || state.user.username))}</a>` : linkbtn('Sign in', '#/login', '', 'btn-small')}</div>`;
    document.title = `${titles[root] || 'Workspace'} · ${site}`;
  }
  function closeMenu() { $('#sidebar').classList.remove('open'); $('#sidebar-backdrop').hidden = true; const button = $('[data-action="toggle-menu"]'); if (button) button.setAttribute('aria-expanded', 'false'); }
  function openDialog(title, content, handler = null, wide = false, description = '') {
    state.lastFocus = document.activeElement; state.dialogHandler = handler; const dialog = $('#dialog');
    dialog.className = `dialog${wide ? ' dialog-wide' : ''}`;
    dialog.innerHTML = `<div class="dialog-header"><div><h2 id="dialog-title">${esc(title)}</h2>${description ? `<p>${esc(description)}</p>` : ''}</div>${btn('', 'close-dialog', 'close', 'btn-ghost btn-icon', 'aria-label="Close dialog"')}</div><div class="dialog-content">${content}</div>`;
    if (!dialog.open) dialog.showModal();
    const input = $('input:not([type="hidden"]), textarea, select', dialog); if (input) input.focus();
  }
  function closeDialog() { $('#dialog').close(); state.dialogHandler = null; if (state.lastFocus?.isConnected) state.lastFocus.focus(); }
  const dialogForm = (content, save = 'Save changes', danger = false) => `<form id="dialog-form"><div class="form-error" role="alert"></div>${content}<div class="form-actions">${btn('Cancel', 'close-dialog', '', 'btn-ghost')}<button type="submit" class="btn ${danger ? 'btn-danger' : 'btn-primary'}">${esc(save)}</button></div></form>`;
  async function submitForm(form, callback) { const error = $('.form-error', form); if (error) error.textContent = ''; const buttons = $$('button[type="submit"]', form); const labels = buttons.map(button => button.innerHTML); buttons.forEach(button => { button.disabled = true; button.innerHTML = '<span class="spinner small" aria-hidden="true"></span> Working…'; }); try { await callback(new FormData(form), form); } catch (err) { if (error) { error.textContent = err.message; error.scrollIntoView({ block: 'nearest' }); } else toast(err.message, 'error'); } finally { buttons.forEach((button, i) => { button.disabled = button.dataset.noSelection === 'true'; button.innerHTML = labels[i]; }); } }
  const actionsFooter = '<div class="form-actions"><button type="submit" class="btn btn-primary">Save changes</button></div>';
  function pagination(result) {
    const page = Number(result.page || state.params.get('page') || 1), per = Number(result.per_page || 24), total = Number(result.total ?? items(result).length), pages = Math.max(1, Math.ceil(total / per));
    if (!total) return '';
    return `<div class="pagination"><p>${num(Math.min((page - 1) * per + 1, total))}–${num(Math.min(page * per, total))} of ${num(total)}</p><div class="button-row">${btn('Previous', 'page', 'back', 'btn-small', `data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}`)}<span class="count-label">${num(page)} / ${num(pages)}</span>${btn('Next', 'page', 'chevron', 'btn-small', `data-page="${page + 1}" ${page >= pages ? 'disabled' : ''}`)}</div></div>`;
  }
  function modelCard(model) {
    const thumb = localURL(model.avatar_url || model.thumbnail_url || (model.avatar_media_id ? `/api/v1/media/${id(model.avatar_media_id)}/thumbnail` : ''));
    return `<article class="model-card"><a class="model-portrait" href="#/models/${id(model.id)}" aria-label="Open ${esc(model.name)}">${thumb ? `<img src="${esc(thumb)}" alt="${esc(model.name)}" loading="lazy">` : `<span class="portrait-placeholder">${esc(initials(model.name))}</span>`}${status(model.status || 'draft')}</a><div class="model-body"><a class="model-name" href="#/models/${id(model.id)}">${esc(model.name)}</a><p class="muted truncate">${esc((model.categories || []).join(' · ') || 'Model profile')}</p>${(model.tags || []).length ? `<div class="chips">${model.tags.slice(0, 3).map(tag => `<a class="chip" href="#/models?tag=${encodeURIComponent(tag)}">${esc(tag)}</a>`).join('')}</div>` : ''}<div class="model-card-footer"><span class="count-label">${icon('image')}${num(model.media_count ?? 0)} media</span>${badge(model.visibility === 'public' ? 'Public' : 'Private', model.visibility === 'public' ? 'green' : '')}</div></div></article>`;
  }
  function mediaCard(media, selectable = false) {
    const thumbnail = localURL(media.thumbnail_url), selected = state.selection.has(id(media.id));
    const preview = thumbnail ? `<img src="${esc(thumbnail)}" alt="${esc(media.title || 'Media preview')}" loading="lazy">` : `<span class="media-empty-icon">${icon(media.kind === 'video' ? 'video' : media.kind === 'link' ? 'link' : 'image')}<span>${media.kind === 'link' ? 'Saved source link' : 'Preview unavailable'}</span></span>`;
    return `<article class="media-card${selected ? ' selected' : ''}" data-media-card="${id(media.id)}">${selectable ? `<label class="sr-only" for="select-media-${id(media.id)}">Select ${esc(media.title || 'media')}</label><input id="select-media-${id(media.id)}" type="checkbox" class="media-select" data-select-media="${id(media.id)}" ${selected ? 'checked' : ''}>` : ''}<a class="media-preview" href="#/media/${id(media.id)}">${preview}${media.kind === 'video' ? badge('Video') : media.kind === 'link' ? badge('Link') : ''}</a><div class="media-body"><a class="media-title" href="#/media/${id(media.id)}">${esc(media.title || `Media ${media.id}`)}</a><div class="media-meta"><span class="truncate">${esc(media.model_name || (media.model_id ? 'Assigned' : 'Unassigned'))}</span><span>${media.size_bytes ? esc(bytes(media.size_bytes)) : esc(human(media.source_platform || 'Local'))}</span></div></div></article>`;
  }
  function albumCard(album) { const thumb = localURL(album.thumbnail_url || album.cover_url); return `<a class="album-card" href="#/albums/${id(album.id)}"><div class="album-art">${thumb ? `<img src="${esc(thumb)}" alt="${esc(album.title)}" loading="lazy">` : icon('folder')}${status(album.visibility || 'private')}</div><div class="album-body"><h3>${esc(album.title)}</h3><p>${esc(album.description || 'A collection of your media.')}</p><div class="album-footer"><span>${num(album.media_count ?? album.item_count ?? 0)} items</span><span>${date(album.updated_at || album.created_at)}</span></div></div></a>`; }
  function activityList(entries) { return entries?.length ? entries.slice(0, 8).map(entry => `<div class="activity-item"><span class="activity-marker">${icon('activity')}</span><div><div class="activity-title">${esc(entry.message || human(entry.action || entry.kind || 'Activity'))}</div><div class="activity-time">${esc(entry.username ? `${entry.username} · ` : '')}${esc(time(entry.created_at))}</div></div>${entry.status ? status(entry.status) : ''}</div>`).join('') : empty('A fresh start', 'Your latest changes and imports will appear here.', 'activity', '', true); }
  function needsFacebookFile(job) {
    if (!['failed', 'cancelled'].includes(job.status)) return false;
    return job.kind === 'facebook_archive' || (job.kind === 'facebook' &&
      (job.policy_blocked === true || /robots policy does not permit/i.test(job.error || '')));
  }

  function jobRecovery(job) {
    if (!['failed', 'cancelled'].includes(job.status) || job.can_import === false) return '';
    if (job.kind === 'import' && job.mode === 'crawl' && !isAdmin()) return '';
    const retry = btn('Retry', 'retry-job', 'refresh', 'btn-small', `data-id="${id(job.id)}"`);
    if (needsFacebookFile(job)) {
      const model = id(job.facebook?.model_id);
      if (!model || !canCreateModel()) return '';
      const archive = btn('Import saved file', 'facebook-bulk', 'file', 'btn-small btn-primary', `data-model="${model}"`);
      return job.kind === 'facebook' && job.can_retry_online === true ? archive + retry : archive;
    }
    if (job.kind === 'source_archive') return job.platform
      ? btn('Choose file again', 'source-archive', 'file', 'btn-small', `data-platform="${esc(job.platform)}"`)
      : linkbtn('Choose source', '#/integrations', 'file', 'btn-small');
    if (['facebook_direct', 'tiktok_album', 'removed_share'].includes(job.kind)) return '';
    if (job.kind === 'import' && job.mode === 'public_media') {
      return btn('Import archive', 'source-archive', 'file', 'btn-small',
        `data-platform="${esc(job.platform || 'web')}" data-model="${id(job.model_id) || ''}"`) + (job.reddit_bulk ? redditAction(job.model_id, 'btn-small') : retry);
    }
    return retry;
  }

  function jobResult(job) {
    const result = job.result;
    if (!result || !Object.keys(result).length || (needsFacebookFile(job) && !result.created)) return '';
    const text = typeof result === 'string' ? result : JSON.stringify(result, null, 2);
    return `<details class="job-message"><summary>View result</summary><pre class="code-box">${esc(text)}</pre></details>`;
  }

  const unlimitedCrawl = job => job.kind === 'import' && job.mode === 'crawl' && job.unlimited === true;
  function jobProgress(job) {
    if (!unlimitedCrawl(job)) {
      return job.progress != null && Number.isFinite(Number(job.progress))
        ? `<progress class="job-progress" value="${Math.max(0, Math.min(100, Number(job.progress)))}" max="100" aria-label="Job progress"></progress>` : '';
    }
    const result = job.result || {};
    const active = ['queued', 'running'].includes(job.status);
    const metrics = [
      ['Pages visited', result.pages_visited], [active ? 'Pages pending' : 'Pages left', result.pages_pending],
      ['Page errors', result.errors], ['Items saved', result.created],
      ['Items skipped', result.skipped], ['Items failed', result.failed]
    ];
    const counts = metrics.filter(([, value]) => Number.isSafeInteger(value) && value >= 0);
    const warnings = Array.isArray(result.warnings) ? result.warnings : [];
    return `<div class="crawl-progress">
      ${job.crawl_host ? `<strong>${esc(job.crawl_host)}</strong>` : ''}
      ${counts.length ? `<dl aria-label="Crawl progress">${counts.map(([label, value]) => `<div><dt>${label}</dt><dd>${num(value)}</dd></div>`).join('')}</dl>` : ''}
      ${active && job.cancel_requested ? '<p>Stopping crawl…</p>' : ''}
      ${warnings.length ? `<p class="crawl-warning">${esc(warnings[warnings.length - 1])}</p>` : ''}
    </div>`;
  }
  function jobCancel(job) {
    if (!['queued', 'running'].includes(job.status) || (unlimitedCrawl(job) && job.cancel_requested)) return '';
    if (job.kind === 'import' && job.mode === 'crawl' && !isAdmin()) return '';
    return btn('Cancel', 'cancel-job', 'stop', 'btn-small btn-ghost', `data-id="${id(job.id)}"`);
  }
  function jobName(job) {
    if (unlimitedCrawl(job)) return 'Unlimited crawl';
    if (job.reddit_bulk) return 'Reddit bulk download';
    if (job.kind === 'import' && job.mode === 'public_media') {
      return job.platform && job.platform !== 'web' ? sourceLabel(job.platform) + ' media' : 'Media from URL';
    }
    if (job.kind === 'source_archive') return sourceLabel(job.platform) + ' archive';
    if (job.kind === 'tiktok_album') return 'TikTok album import';
    if (job.kind === 'duckduckgo_images') return 'DuckDuckGo images';
    return human(job.kind);
  }
  function jobList(jobs, compact = false) {
    if (!jobs.length) return empty('No jobs yet', 'Import media or enhance an image to start your first job.', 'layers', linkbtn('Import media', '#/imports', 'download', 'btn-small'), compact);
    if (compact) return jobs.slice(0, 5).map(job => `<div class="mini-item"><span class="mini-avatar">${icon(job.kind?.includes('enhance') ? 'spark' : 'download')}</span><div class="mini-item-info"><div class="mini-item-title">${esc(jobName(job))}</div><div class="mini-item-subtitle">${esc(time(job.created_at))}</div></div>${status(job.status)}</div>`).join('');
    return `<div class="stack">${jobs.map(job => `<article class="job-card"><div class="job-heading"><span class="mini-avatar">${icon(String(job.kind || '').includes('enhance') ? 'spark' : 'download')}</span><div><h3>${esc(jobName(job))}</h3><span class="count-label">Job #${id(job.id)}</span></div><span class="topbar-spacer"></span>${status(job.status)}</div>${jobProgress(job)}${facebookJob(job)}${tiktokAlbumJob(job)}${duckduckgoJob(job)}${archiveJob(job)}${job.error ? `<p class="job-message accent">${esc(job.error)}</p>` : job.message ? `<p class="job-message">${esc(job.message)}</p>` : ''}${jobResult(job)}<div class="job-footer"><time>${esc(time(job.created_at))}</time><div class="button-row">${isAdmin() && job.kind === 'connector' && job.result?.platform === 'tiktok' ? tiktokData() : ''}${isAdmin() && job.shared_page_id ? linkbtn('Open share', '#/admin/shares?item=' + id(job.shared_page_id), 'link', 'btn-small') : ''}${jobRecovery(job)}${jobCancel(job)}</div></div></article>`).join('')}</div>`;
  }
  async function modelOptions(selected = '', emptyLabel = 'Unassigned', managedOnly = false) { const data = await api('/models?per_page=100'); state.models = items(data); const eligible = state.models.filter(editable); if (selected && !eligible.some(m => String(m.id) === String(selected))) { try { const model = object(await api(`/models/${id(selected)}`), 'model'); if (!managedOnly || editable(model)) { eligible.push(model); state.models.push(model); } } catch {} } return [['', emptyLabel], ...eligible.map(model => [model.id, model.name])]; }
  const sharedPage = window.MMSharedPages({
    $, $$, api, state, esc, qs, id, bytes, human, time, icon, status, badge, field, check, panel,
    btn, linkbtn, external, pageHeader, notice, empty, pagination, toast, submitForm, navigate,
    renderRoute, openDialog, dialogForm, closeDialog
  });
  async function renderRoute() {
    parseRoute(); closeMenu(); if ($('#dialog').open) closeDialog(); clearTimeout(state.jobTimer); clearTimeout(state.faceTimer); state.selection.clear();
    state.related = new Map(); state.reviewRows = [];
    const token = ++state.pageToken; renderChrome(); const main = $('#main'); main.innerHTML = '<div class="loading-state"><span class="spinner" aria-hidden="true"></span><p>Loading…</p></div>';
    const root = state.route.split('/')[0], detail = id(state.route.split('/')[1]);
    if (!state.user && !['models', 'media', 'albums', 'login', 'register', 'setup'].includes(root)) { navigate('login'); return; }
    if (root === 'admin' && !isAdmin()) { main.innerHTML = empty('Administrator access required', 'This area is available to workspace administrators.', 'shield', linkbtn('Back to overview', '#/dashboard')); return; }
    try {
      let html = '', mount;
      if (['login', 'register', 'setup'].includes(root)) html = authPage(root);
      else if (root === 'dashboard') html = await dashboardPage();
      else if (root === 'models') html = detail ? await modelPage(detail) : await modelsPage();
      else if (root === 'media') html = detail ? await mediaPage(detail) : await mediaLibraryPage();
      else if (root === 'albums') html = detail ? await albumPage(detail) : await albumsPage();
      else if (root === 'imports') html = await importPage();
      else if (root === 'integrations' && state.route.split('/')[1] === 'tiktok') html = await tiktokPage(id(state.route.split('/')[2]));
      else if (root === 'integrations') html = await integrationsPage();
      else if (root === 'jobs') html = await jobsPage();
      else if (root === 'review') html = await reviewPage();
      else if (root === 'favorites') html = await favoritesPage();
      else if (root === 'account') html = accountPage();
      else if (state.route === 'admin/shares') ({html, mount} = await sharedPage());
      else if (state.route === 'admin/eporner') ({html, mount} = await window.MMEporner({
        api, esc, id, icon, badge, check, panel, linkbtn, external, pageHeader, notice
      }));
      else if (root === 'admin') html = await adminPage(state.route.split('/')[1]);
      else html = empty('Page not found', 'Choose a section in the navigation to continue.', 'search', linkbtn('Open workspace', '#/dashboard'));
      if (token !== state.pageToken) return;
      main.innerHTML = html; if (mount) mount(); window.scrollTo({ top: 0, behavior: 'instant' });
      if (root === 'imports') initImportForm($('#import-form'));
      if (root === 'integrations' && $('#source-search')) {
        $('#source-search').addEventListener('input', event => filterSources(event.target));
      }
      if (root === 'jobs') state.jobTimer = setTimeout(refreshJobs, 7000);
      if (state.route === 'admin/settings') { attachRobotsSettings(); void updateFaceService(); }
    } catch (error) {
      if (token !== state.pageToken) return;
      main.innerHTML = empty(error.status === 404 ? 'We could not find that item' : error.status === 403 ? 'Access is restricted' : 'Could not load this page', error.message, 'alert', error.status === 401 ? linkbtn('Sign in', '#/login') : btn('Try again', 'reload', 'refresh'));
    }
  }
  async function dashboardPage() {
    const [dashboard, models] = await Promise.all([api('/dashboard'), api('/models?per_page=4')]);
    const metrics = [['Models', dashboard.models, 'users', 'Profiles in your workspace'], ['Media items', dashboard.media, 'image', `${bytes(dashboard.storage_bytes)} in managed storage`], ['Albums', dashboard.albums, 'folder', 'Curated collections'], ['Needs review', dashboard.unassigned, 'review', 'Unassigned media items']];
    return `${pageHeader('Overview', `Welcome back, ${state.user.display_name || state.user.username}. Here is your workspace at a glance.`, btn('Upload media', 'upload', 'upload', 'btn-primary'), 'Your workspace')}<section class="hero"><div class="hero-copy"><div class="eyebrow">One organized collection</div><h2>Your media, in order.</h2><p>Build model profiles, bring your media together, and keep every source connected. Everything starts private until you decide to publish.</p><div class="button-row">${(canCreateModel() ? btn('Create a model', 'new-model', 'plus', 'btn-primary') : btn('Upload media', 'upload', 'upload', 'btn-primary'))}${linkbtn('Connect your sources', '#/integrations', 'plug')}</div></div><div class="hero-art" aria-hidden="true"><span class="art-tile">${icon('image')}</span><span class="art-tile">${icon('users')}</span></div></section><div class="stats-grid">${metrics.map(([label, value, ico, caption]) => `<div class="stat-card"><div class="stat-top"><span class="stat-label">${label}</span><span class="stat-icon">${icon(ico)}</span></div><div class="stat-value">${num(value ?? 0)}</div><div class="stat-caption">${esc(caption)}</div></div>`).join('')}</div><div class="dashboard-grid"><div class="stack"><section class="panel"><div class="panel-header"><div><h2>Model profiles</h2><p>Your most recent additions</p></div><a class="text-button" href="#/models">View all ${icon('arrow', 'icon-sm')}</a></div>${items(models).length ? `<div class="mini-list">${items(models).map(model => `<a class="mini-item" href="#/models/${id(model.id)}"><span class="mini-avatar">${esc(initials(model.name))}</span><div class="mini-item-info"><div class="mini-item-title">${esc(model.name)}</div><div class="mini-item-subtitle">${num(model.media_count || 0)} media · ${esc(human(model.visibility || 'private'))}</div></div>${status(model.status || 'draft')}${icon('chevron', 'icon-sm')}</a>`).join('')}</div>` : empty('Create your first model', 'Add a bio, links, and media to give your collection a home.', 'users', (canCreateModel() ? btn('Create model', 'new-model', 'plus', 'btn-small') : linkbtn('Browse models', '#/models', 'users', 'btn-small')), true)}</section><section class="panel"><div class="panel-header"><div><h2>Recent jobs</h2><p>${num(dashboard.jobs_running || 0)} currently running</p></div><a class="text-button" href="#/jobs">View queue ${icon('arrow', 'icon-sm')}</a></div>${jobList(dashboard.recent_jobs || [], true)}</section></div><div class="stack">${panel('Recent activity', activityList(dashboard.activity || []))}${panel('Make it yours', `<div class="quick-links"><a class="quick-link" href="#/imports">${icon('download')}Import from a URL${icon('chevron')}</a><a class="quick-link" href="#/review">${icon('review')}Organize unassigned media${icon('chevron')}</a><a class="quick-link" href="#/albums">${icon('folder')}Build your next collection${icon('chevron')}</a></div>`)}</div></div>`;
  }
  async function modelsPage() {
    const query = Object.fromEntries(state.params); const result = await api(`/models?${qs({ ...query, per_page: 24 })}`);
    return `${pageHeader('Models', state.user ? 'Profiles, details, and media — together in one place.' : 'Explore profiles shared with the public.', canCreateModel() ? btn('New model', 'new-model', 'plus', 'btn-primary') : !state.user ? linkbtn('Sign in to manage', '#/login', 'user') : '', 'Your directory')}<form id="filter-form" class="toolbar" role="search"><div class="toolbar-search">${icon('search')}<label class="sr-only" for="models-query">Search models</label><input id="models-query" name="q" value="${esc(state.params.get('q'))}" placeholder="Search models…"></div><label class="sr-only" for="models-status">Status</label><select id="models-status" name="status"><option value="">All statuses</option>${['draft', 'published', 'unassigned'].map(v => `<option value="${v}" ${state.params.get('status') === v ? 'selected' : ''}>${human(v)}</option>`).join('')}</select><label class="sr-only" for="models-tag">Tag</label><input id="models-tag" name="tag" value="${esc(state.params.get('tag'))}" placeholder="Filter by tag" aria-label="Filter by tag"><button class="btn" type="submit">${icon('search')}Search</button>${state.params.toString() ? btn('Clear', 'clear-filters', 'close', 'btn-ghost') : ''}<span class="toolbar-end count-label">${num(result.total ?? items(result).length)} models</span></form>${items(result).length ? `<div class="card-grid">${items(result).map(modelCard).join('')}</div>${pagination(result)}` : empty('No models found', state.params.toString() ? 'Try a different search or clear your filters.' : state.user ? 'Create a model profile to start organizing bios, albums, and media.' : 'Public model profiles will appear here after they are published.', 'users', canCreateModel() ? btn('Create model', 'new-model', 'plus', 'btn-primary') : '')}`;
  }
  async function mediaLibraryPage() {
    const result = await api(`/media?${qs({ ...Object.fromEntries(state.params), per_page: 24 })}`);
    return `${pageHeader('Media library', 'Every image, video, and saved source in your collection.', state.user ? `${linkbtn('Import URLs', '#/imports', 'link')}${btn('Upload media', 'upload', 'upload', 'btn-primary')}` : '', 'Your collection')}<form id="filter-form" class="toolbar" role="search"><div class="toolbar-search">${icon('search')}<label class="sr-only" for="media-query">Search media</label><input id="media-query" name="q" value="${esc(state.params.get('q'))}" placeholder="Search media titles, tags…"></div><label class="sr-only" for="media-kind">Media type</label><select id="media-kind" name="kind"><option value="">All media</option>${['image', 'video', 'link'].map(v => `<option value="${v}" ${state.params.get('kind') === v ? 'selected' : ''}>${human(v)}s</option>`).join('')}</select><label class="sr-only" for="media-unassigned">Assignment</label><select id="media-unassigned" name="unassigned"><option value="">All assignments</option><option value="1" ${state.params.get('unassigned') === '1' ? 'selected' : ''}>Unassigned only</option></select><label class="sr-only" for="media-tag">Tag</label><input id="media-tag" name="tag" value="${esc(state.params.get('tag'))}" placeholder="Filter by tag">${state.params.get('model_id') ? `<input type="hidden" name="model_id" value="${id(state.params.get('model_id'))}">` : ''}${state.params.get('album_id') ? `<input type="hidden" name="album_id" value="${id(state.params.get('album_id'))}">` : ''}<button class="btn" type="submit">${icon('search')}Search</button>${state.params.toString() ? btn('Clear', 'clear-filters', 'close', 'btn-ghost') : ''}<span class="toolbar-end count-label">${num(result.total ?? items(result).length)} items</span></form>${items(result).length ? `<div class="media-grid">${items(result).map(m => mediaCard(m)).join('')}</div>${pagination(result)}` : empty('A little space for inspiration', state.params.toString() ? 'No media matches these filters. Try a different search.' : 'Upload your media or import an authorized source to get started.', 'image', state.user ? btn('Upload media', 'upload', 'upload', 'btn-primary') : '')}`;
  }
  async function albumsPage() {
    const result = await api(`/albums?${qs({ ...Object.fromEntries(state.params), per_page: 24 })}`);
    return `${pageHeader('Albums', 'Give your best collections a place of their own.', state.user ? btn('New album', 'new-album', 'plus', 'btn-primary') : '', 'Curate your collection')}<form id="filter-form" class="toolbar"><div class="toolbar-search">${icon('search')}<label class="sr-only" for="album-query">Search albums</label><input id="album-query" name="q" value="${esc(state.params.get('q'))}" placeholder="Search albums…"></div><button class="btn" type="submit">Search</button><span class="toolbar-end count-label">${num(result.total ?? items(result).length)} albums</span></form>${items(result).length ? `<div class="album-grid">${items(result).map(albumCard).join('')}</div>${pagination(result)}` : empty('Make your first collection', 'Organize media by model, photoshoot, theme, or any idea you choose.', 'folder', state.user ? btn('Create album', 'new-album', 'plus', 'btn-primary') : '')}`;
  }
  function reactionBar(type, target) {
    const stats = target.stats || {}, own = stats.mine || target.my_reaction || target.reaction || {};
    return `<div class="media-detail-actions">${btn(`${num(stats.likes || 0)}`, 'react', 'like', `reaction-btn${own.like === 1 ? ' active' : ''}`, `data-type="${type}" data-id="${id(target.id)}" data-field="like" data-value="${own.like === 1 ? 0 : 1}" aria-label="Like" aria-pressed="${own.like === 1}"`)}${btn(`${num(stats.dislikes || 0)}`, 'react', 'dislike', `reaction-btn${own.like === -1 ? ' active' : ''}`, `data-type="${type}" data-id="${id(target.id)}" data-field="like" data-value="${own.like === -1 ? 0 : -1}" aria-label="Dislike" aria-pressed="${own.like === -1}"`)}${btn(own.favorite ? 'Saved' : 'Save', 'react', 'heart', `reaction-btn${own.favorite ? ' active' : ''}`, `data-type="${type}" data-id="${id(target.id)}" data-field="favorite" data-value="${!own.favorite}" aria-pressed="${Boolean(own.favorite)}"`)}<div class="rating-control" aria-label="Rate from one to five stars">${[1, 2, 3, 4, 5].map(value => `<button type="button" class="star${value <= Number(own.rating || 0) ? ' active' : ''}" data-action="react" data-type="${type}" data-id="${id(target.id)}" data-field="rating" data-value="${value}" aria-label="Rate ${value} out of 5" title="Rate ${value} out of 5">${value <= Number(own.rating || 0) ? '★' : '☆'}</button>`).join('')}<span class="rating-summary">${stats.rating_count ? `${Number(stats.rating_avg || 0).toFixed(1)} (${num(stats.rating_count)})` : 'No ratings'}</span></div>${state.user ? btn('', 'report', 'flag', 'btn-ghost btn-icon', `data-type="${type}" data-id="${id(target.id)}" aria-label="Report this item"`) : ''}</div>`;
  }
  async function commentsHTML(type, targetId) {
    let result; try { result = await api(`/comments?${qs({ target_type: type, target_id: targetId })}`); } catch { return ''; }
    const comments = items(result).length ? items(result) : result.comments || [];
    const content = comments.length ? comments.map(comment => `<article class="comment"><span class="avatar">${esc(initials(comment.username || comment.author_name || 'User'))}</span><div class="comment-body"><div class="comment-head"><strong>${esc(comment.username || comment.author_name || 'User')}</strong><time>${esc(time(comment.created_at))}</time>${state.user && (isAdmin() || comment.author_id === state.user.id || comment.user_id === state.user.id || comment.can_edit) ? `<button type="button" class="text-button danger comment-delete" data-action="delete-comment" data-id="${id(comment.id)}" aria-label="Delete comment">${icon('trash', 'icon-sm')}</button>` : ''}</div><p>${esc(comment.body)}</p></div></article>`).join('') : '<p class="muted">No comments yet. Start the conversation.</p>';
    return panel('Comments', `${content}${state.user ? `<form class="comment-form" data-comment-type="${type}" data-comment-id="${targetId}"><div class="form-error" role="alert"></div><label class="sr-only" for="comment-body">Add a comment</label><textarea id="comment-body" name="body" placeholder="Add a thoughtful comment…" maxlength="2000" required></textarea><button type="submit" class="btn btn-primary btn-small">Post comment</button></form>` : `<p class="form-summary"><a href="#/login">Sign in</a> to comment or rate this item.</p>`}`);
  }
  function evidenceHTML(evidence, canEdit = false, current = null) {
    if (!evidence.length) return empty('No evidence yet', 'Add a source for a profile detail. Suggestions stay pending until reviewed.', 'file', '', true);
    return `<div class="stack-sm">${evidence.map(entry => {
      const name = current?.name || entry.model_name;
      const temporary = (current?.status || entry.model_status) === 'unassigned';
      const adopt = temporary && entry.field === 'name' && canCreateModel() && entry.can_adopt && safeURL(entry.source_url);
      const controls = canEdit && entry.status === 'pending' ? `<div class="button-row">
        ${adopt ? btn('Use this name', 'adopt-name', 'edit', 'btn-small btn-primary',
          `data-id="${id(entry.id)}" data-name="${esc(entry.value)}" data-model="${esc(name)}" data-source="${esc(entry.source_url)}"`)
          : btn('Approve', 'review-evidence', 'check', 'btn-small', `data-id="${id(entry.id)}" data-value="approved"`)}
        ${btn('Reject', 'review-evidence', 'close', 'btn-small btn-ghost', `data-id="${id(entry.id)}" data-value="rejected"`)}</div>` : '';
      return `<article class="evidence-card">
        ${!current && name ? `<a class="wrap" href="#/models/${id(entry.model_id)}">${esc(name)}</a>` : ''}
        <div class="evidence-header"><strong>${esc(human(entry.field))}</strong>${status(entry.status)}</div>
        <div class="evidence-value">${esc(entry.value)}</div>${external('View source', entry.source_url, 'text-button')}
        ${entry.note ? `<p class="muted wrap">${esc(entry.note)}</p>` : ''}
        <span class="evidence-meta">${esc(date(entry.created_at))}</span>${controls}</article>`;
    }).join('')}</div>`;
  }
  function faceConsent(model) {
    return Boolean(model?.biometric_consent && model.adult_confirmed && model.consent_status === 'granted'
      && model.consent_note?.trim() && ['draft', 'published'].includes(model.status));
  }
  function modelFaces(model, available) {
    const references = (model.reference_ids || []).map(id).filter(Boolean);
    const allowed = faceConsent(model);
    const enable = available && allowed;
    const instructions = !allowed ? 'Use Edit profile to record adult confirmation, granted consent and explicit permission for face comparison.'
      : !references.length ? 'Opt in each image during upload or in Edit details. Then enroll one clear image as a reference.'
      : 'The background service can compare other opted-in images with these references. Review scores before drawing conclusions.';
    return panel('Consented face matching', `
      <div class="stack-sm">
        <p class="muted">${instructions}</p>
        ${!available ? '<p class="muted">Set up the local face engine to enable checks.</p>' : ''}
        ${references.length ? `<div class="chips">References (${num(references.length)}/5)
          ${references.map(ref => `<a class="chip" href="#/media/${ref}">#${ref}</a>`).join('')}</div>
          <p class="field-help">To remove a reference, open it and clear face comparison in Edit details.</p>` : ''}
        <div class="button-row">
          ${btn('Enroll reference', 'face-enroll', 'scan', 'btn-small', `data-id="${id(model.id)}" ${!enable || references.length >= 5 ? 'disabled' : ''}`)}
          ${btn('Compare media', 'face-check', 'scan', 'btn-small', `data-id="${id(model.id)}" ${!enable || !references.length ? 'disabled' : ''}`)}
        </div>
        ${isAdmin() ? '<a class="text-button" href="#/admin/settings">Automatic face checks in Settings</a>' : ''}
      </div>`);
  }
  async function modelPage(modelId) {
    const model = object(await api(`/models/${modelId}`), 'model'); const canEdit = editable(model);
    const [mediaResult, albumsResult, evidenceResult, comments] = await Promise.all([api(`/media?model_id=${modelId}&per_page=12`), api(`/albums?model_id=${modelId}&per_page=6`), canEdit ? api(`/models/${modelId}/evidence`).catch(() => ({ items: [] })) : Promise.resolve({ items: [] }), commentsHTML('model', modelId)]);
    const avatar = localURL(model.avatar_url || (model.avatar_media_id ? `/api/v1/media/${id(model.avatar_media_id)}/thumbnail` : ''));
    const details = [['Height', model.height_cm ? `${model.height_cm} cm` : 'Not provided'], ['Weight', model.weight_kg ? `${model.weight_kg} kg` : 'Not provided'], ['Measurements', model.measurements || 'Not provided'], ['Appearance', model.appearance || 'Not provided'], ['Likes', model.likes || 'Not provided'], ['Dislikes', model.dislikes || 'Not provided']];
    const faceAvailable = state.session.face_engine_available || state.session.capabilities?.face_engine_available;
    return `<div class="button-row form-section"><a class="text-button" href="#/models">${icon('back', 'icon-sm')}Back to models</a>${isAdmin() ? linkbtn('Shared pages', '#/admin/shares?model_id=' + modelId, 'link', 'btn-small btn-ghost') : ''}</div><section class="profile-banner"><div class="profile-photo">${avatar ? `<img src="${esc(avatar)}" alt="${esc(model.name)}">` : esc(initials(model.name))}</div><div class="profile-info"><div class="eyebrow">Model profile</div><h1>${esc(model.name)}</h1><p class="muted">${num(model.media_count ?? mediaResult.total ?? 0)} media · Created ${esc(date(model.created_at))}</p><div class="chips">${status(model.status || 'draft')}${status(model.visibility || 'private')}${(model.tags || []).map(tag => `<a class="chip" href="#/models?tag=${encodeURIComponent(tag)}">${icon('tag', 'icon-sm')}${esc(tag)}</a>`).join('')}</div></div><div class="profile-actions">${canEdit ? `${btn('Edit profile', 'edit-model', 'edit', 'btn-primary', `data-id="${modelId}"`)}${btn('Upload media', 'upload', 'upload', '', `data-model="${modelId}"`)}${model.status === 'archived' || model.consent_status === 'revoked' ? '' : facebookAction(modelId) + tiktokAlbumAction(modelId) + duckduckgoAction(modelId) + redditAction(modelId)}` : state.user?.role === 'model' ? btn('Claim this profile', 'claim-model', 'shield', '', `data-id="${modelId}"`) : ''}</div></section>${reactionBar('model', model)}<div class="detail-layout"><div class="detail-main"><div class="section-header"><h2>Media</h2><a class="text-button" href="#/media?model_id=${modelId}">View all ${icon('arrow', 'icon-sm')}</a></div>${items(mediaResult).length ? `<div class="media-grid">${items(mediaResult).map(m => mediaCard(m)).join('')}</div>` : empty('This profile is ready for media', 'Upload or assign authorized media to this model.', 'image', canEdit ? btn('Upload media', 'upload', 'upload', 'btn-small', `data-model="${modelId}"`) : '')}<div class="section-header"><h2>Albums</h2>${canEdit ? btn('New album', 'new-album', 'plus', 'btn-small', `data-model="${modelId}"`) : ''}</div>${items(albumsResult).length ? `<div class="album-grid">${items(albumsResult).map(albumCard).join('')}</div>` : empty('No albums yet', 'Create a collection for this model’s media.', 'folder', '', true)}${comments ? `<div class="section-header"></div>${comments}` : ''}</div><aside class="detail-sidebar">${panel('About', `<p class="pre-wrap muted">${esc(model.bio || 'No bio has been added yet.')}</p>${(model.categories || []).length ? `<hr class="divider"><div class="chips">${model.categories.map(category => `<a class="chip" href="#/models?category=${encodeURIComponent(category)}">${esc(category)}</a>`).join('')}</div>` : ''}`)}${panel('Profile details', `<dl class="info-list">${details.map(([key, val]) => `<div class="info-row"><dt>${esc(key)}</dt><dd>${esc(val)}</dd></div>`).join('')}</dl><p class="form-summary">Profile details are supplied by contributors. Source evidence can be reviewed by the profile’s manager.</p>`)}${panel('Links', (model.links || []).length ? `<div class="stack-sm">${model.links.map(link => external(link.label || link.url, link.url, 'link-row')).join('')}</div>` : '<p class="muted">No links added yet.</p>')}${canEdit ? panel('Consent & publication', `<div class="stack-sm"><div class="setting-row"><span class="muted">Consent</span>${status(model.consent_status || 'unconfirmed')}</div><div class="setting-row"><span class="muted">Adult status recorded</span>${badge(model.adult_confirmed ? 'Confirmed' : 'Not confirmed', model.adult_confirmed ? 'green' : 'yellow')}</div>${model.consent_note ? `<p class="muted pre-wrap">${esc(model.consent_note)}</p>` : ''}<p class="field-help">Publishing requires documented consent and an adult subject confirmation.</p></div>`) : ''}${canEdit ? panel('Profile evidence', evidenceHTML(items(evidenceResult), true, model), btn('Add', 'add-evidence', 'plus', 'btn-small', `data-id="${modelId}"`)) : ''}${canEdit && ['draft', 'published'].includes(model.status) ? modelFaces(model, faceAvailable) : ''}${canEdit ? `<div class="button-row">${btn('Delete profile', 'delete-model', 'trash', 'btn-ghost btn-small', `data-id="${modelId}"`)}</div>` : ''}</aside></div>`;
  }
  function mediaFaceResult(media) {
    if (!media.biometric_consent || media.kind !== 'image') return '';
    const messages = {
      face_retry: 'A check failed. The service will retry automatically.',
      face_error: 'Check this image and the enrolled references. An administrator can retry failed images in Settings.',
      needs_review: 'No single face could be compared. Review the image manually.'
    };
    const summary = media.face_score == null
      ? messages[media.review_state] || 'This image has permission for local face comparisons.'
      : `Cosine similarity ${Number(media.face_score).toFixed(3)} · ${human(media.review_state)}. A score cannot establish identity.`;
    return panel('Face comparison', `<p class="muted">${esc(summary)}</p><p class="form-summary">Use Edit details to withdraw permission.</p>`);
  }
  async function mediaPage(mediaId) {
    const media = object(await api(`/media/${mediaId}`), 'media'); const canEdit = editable(media), file = localURL(media.file_url);
    const comments = await commentsHTML('media', mediaId);
    const visual = media.kind === 'video' && file ? `<video src="${esc(file)}" controls preload="metadata" playsinline aria-label="${esc(media.title)}"></video>` : media.kind === 'image' && file ? `<img src="${esc(file)}" alt="${esc(media.title || 'Media item')}">` : empty('Source link', 'This item references an external source. Open the original link to view it.', 'link', external('Open source', media.link_url || media.source_url, 'btn btn-primary'), true);
    return `${pageHeader(media.title || `Media ${mediaId}`, `${human(media.kind)} · Added ${date(media.created_at)}`, `${file ? `<a class="btn" href="${esc(file)}" target="_blank" rel="noopener">${icon('external')}Full size</a>` : ''}${canEdit ? btn('Edit details', 'edit-media', 'edit', 'btn-primary', `data-id="${mediaId}"`) : ''}`, 'Media details')}<div class="detail-layout"><div class="detail-main"><div class="media-full">${visual}</div>${reactionBar('media', media)}${media.description ? `<p class="pre-wrap muted form-section">${esc(media.description)}</p>` : ''}${comments}</div><aside class="detail-sidebar">${panel('Media details', `<dl class="info-list"><div class="info-row"><dt>Model</dt><dd>${media.model_id ? `<a href="#/models/${id(media.model_id)}">${esc(media.model_name || `Model ${media.model_id}`)}</a>` : 'Unassigned'}</dd></div><div class="info-row"><dt>Visibility</dt><dd>${status(media.visibility || 'private')}</dd></div><div class="info-row"><dt>Type</dt><dd>${esc(media.mime || human(media.kind))}</dd></div>${media.width && media.height ? `<div class="info-row"><dt>Dimensions</dt><dd>${num(media.width)} × ${num(media.height)}</dd></div>` : ''}<div class="info-row"><dt>Size</dt><dd>${bytes(media.size_bytes)}</dd></div><div class="info-row"><dt>Source</dt><dd>${esc(human(media.source_platform || 'Local upload'))}</dd></div><div class="info-row"><dt>Added</dt><dd>${esc(date(media.created_at))}</dd></div>${media.category ? `<div class="info-row"><dt>Category</dt><dd><a href="#/media?category=${encodeURIComponent(media.category)}">${esc(media.category)}</a></dd></div>` : ''}</dl>${media.source_url ? `<hr class="divider">${external('Open original source', media.source_url, 'text-button')}` : ''}${(media.tags || []).length ? `<hr class="divider"><div class="chips">${media.tags.map(tag => `<a href="#/media?tag=${encodeURIComponent(tag)}" class="chip">${esc(tag)}</a>`).join('')}</div>` : ''}`)}${canEdit && (media.name_hints || []).length ? panel('Name suggestions', `<p class="field-help form-section">Unverified source text. Review the original context before assigning a model.</p><div class="stack-sm">${media.name_hints.map(hint => `<div class="evidence-card"><strong>${esc(hint.name || hint.value || 'Source suggestion')}</strong><span class="field-help">${esc(!hint.scope ? 'Older import · check original context' : /^(authorized_api|public_api)\./.test(hint.method) ? 'Publisher account' : human(hint.method || 'source metadata'))}</span>${external('View source', hint.source_url || media.source_url, 'text-button')}</div>`).join('')}</div>`) : ''}${canEdit ? mediaFaceResult(media) : ''}${canEdit ? panel('Organize', `<div class="quick-links"><button type="button" class="quick-link" data-action="assign-media" data-id="${mediaId}">${icon('users')}Assign a model${icon('chevron')}</button><button type="button" class="quick-link" data-action="add-media-album" data-id="${mediaId}">${icon('folder')}Add to an album${icon('chevron')}</button>${media.kind === 'image' ? `<button type="button" class="quick-link" data-action="similar-media" data-id="${mediaId}">${icon('search')}Find visually similar images${icon('chevron')}</button><button type="button" class="quick-link" data-action="enhance-media" data-id="${mediaId}">${icon('spark')}Enhance image${icon('chevron')}</button>` : ''}</div>`) : ''}${canEdit ? `<div class="button-row">${btn('Delete media', 'delete-media', 'trash', 'btn-small btn-ghost', `data-id="${mediaId}"`)}</div>` : ''}</aside></div>`;
  }
  async function albumPage(albumId) {
    const result = await api(`/albums/${albumId}`); const album = object(result, 'album'), canEdit = editable(album); const media = result.media || album.media || [];
    const comments = await commentsHTML('album', albumId);
    return `${pageHeader(album.title, album.description || 'A curated media collection.', canEdit ? `${album.model_id && album.visibility === 'private' ? tiktokAlbumAction(album.model_id, albumId) : ''}${btn('Edit album', 'edit-album', 'edit', '', `data-id="${albumId}"`)}${btn('Add media', 'album-add-items', 'plus', 'btn-primary', `data-id="${albumId}"`)}` : '', 'Your collection')}<div class="button-row form-section">${status(album.visibility || 'private')}<span class="count-label">${num(media.length)} items</span>${album.model_id ? `<a class="text-button" href="#/models/${id(album.model_id)}">${icon('users', 'icon-sm')}${esc(album.model_name || 'View model')}</a>` : ''}</div>${reactionBar('album', album)}${media.length ? `<div class="media-grid">${media.map(item => `<div class="stack-sm">${mediaCard(item)}${canEdit ? btn('Remove from album', 'album-remove-item', 'close', 'btn-small btn-ghost', `data-id="${albumId}" data-media="${id(item.id)}"`) : ''}</div>`).join('')}</div>` : empty('Your collection starts here', 'Choose media from your library to add to this album.', 'folder', canEdit ? btn('Add media', 'album-add-items', 'plus', 'btn-primary', `data-id="${albumId}"`) : '')}${canEdit ? `<div class="section-header">${btn('Delete album', 'delete-album', 'trash', 'btn-small btn-ghost', `data-id="${albumId}"`)}</div>` : ''}${comments ? `<div class="section-header"></div>${comments}` : ''}`;
  }
  const facebookAction = (modelId = '', cls = '') => canCreateModel()
    ? btn('Facebook bulk download', 'facebook-bulk', 'download', cls, `data-model="${id(modelId) || ''}"`)
    : '';

  const redditAction = (modelId = '', cls = '') => canCreateModel()
    ? btn('Reddit bulk download', 'reddit-bulk', 'download', cls, `data-model="${id(modelId) || ''}"`) : '';

  const duckduckgoAction = (modelId, cls = '', attrs = '') => canCreateModel()
    ? btn('DuckDuckGo images', 'duckduckgo-images', 'search', cls, `data-model="${id(modelId)}" ${attrs}`)
    : '';

  function duckduckgoJob(job) {
    if (job.kind !== 'duckduckgo_images') return '';
    const details = job.duckduckgo || job, result = job.result || {}, mid = id(details.model_id);
    const saved = result.created ?? result.saved;
    const warnings = Array.isArray(result.warnings) ? [...new Set(result.warnings)] : [];
    const queries = Array.isArray(details.queries) ? details.queries : [];
    return `<div class="ddg-job">
      ${mid ? `<a href="#/models/${mid}">${esc(details.model_name || 'Model')} · #${mid}</a>` : ''}
      ${queries.length ? `<details><summary>${queries.length} search ${queries.length === 1 ? 'query' : 'queries'}</summary><ul class="ddg-query-list">${queries.map(query => `<li>${esc(query)}</li>`).join('')}</ul></details>` : ''}
      ${saved != null ? `<div class="chips">${badge(`${num(saved)} saved`, 'green')}${badge(`${num(result.skipped || 0)} skipped`)}${badge(`${num(result.failed || 0)} failed`, result.failed ? 'red' : '')}</div>` : ''}
      ${warnings.map(message => `<p>${esc(message)}</p>`).join('')}
      ${mid && job.can_import !== false ? `<div>${linkbtn('Review model images', '#/media?model_id=' + mid, 'image', 'btn-small')}</div>` : ''}
      ${job.can_import === false ? '<p>This model is no longer available for imports.</p>' : ''}
    </div>`;
  }

  async function duckduckgoDialog(modelId, editorForm = null) {
    if (!id(modelId) || !canCreateModel()) return;
    if (editorForm) {
      if (!editorForm.ddgCleanDraft?.()) {
        toast('Save profile changes before opening image search.', 'error');
        return;
      }
      closeDialog();
    } else if ($('#dialog').open) return;
    const pageToken = state.pageToken;
    const path = `/models/${id(modelId)}/duckduckgo`;
    const initial = await api(path);
    if (pageToken !== state.pageToken || $('#dialog').open) return;
    const config = initial.settings;
    openDialog('DuckDuckGo images', `<form id="ddg-form">
      <div class="form-error" role="alert"></div>
      <div id="ddg-fields" class="stack">
        <div class="ddg-destination"><span class="eyebrow">Save to model</span><strong>${esc(initial.model_name)}</strong><span class="field-help">Images are saved privately for review. Search results can include other people.</span></div>
        ${field('keywords', 'Keywords', config.keywords.join('\n'), { type: 'textarea', rows: 4,
          attrs: 'maxlength="807" spellcheck="false"', placeholder: 'portrait\nphotos',
          help: 'One phrase per line, up to 8 phrases of 100 characters. Each search includes the model’s saved name. Leave blank to search the name alone.' })}
        <div class="ddg-options">
          ${field('limit', 'Results to check', config.limit, { type: 'number', required: true, attrs: 'min="1" max="100" inputmode="numeric"', help: 'Total across all searches. Duplicates and unavailable files can reduce the number saved.' })}
          ${field('safesearch', 'SafeSearch', config.safesearch, { options: [['strict', 'Strict'], ['moderate', 'Moderate'], ['off', 'Off']] })}
        </div>
        <div class="ddg-preview"><h3>Search queries</h3><ul id="ddg-queries" class="ddg-query-list" aria-live="polite"></ul></div>
        <div id="ddg-active" role="status"></div>
        ${check('rights_confirmed', 'I have permission to download and store these images for this model.')}
        <p id="ddg-status" class="field-help" role="status"></p>
      </div>
      <div class="form-actions ddg-actions">
        <button type="button" class="btn btn-ghost" id="ddg-save">Save settings</button>
        <button type="submit" class="btn btn-primary" id="ddg-start">${icon('search')}Start scraping</button>
      </div>
    </form>`, null, false, 'Search and download images without an API key.');
    const form = $('#ddg-form'), keywords = form.elements.keywords, rights = form.elements.rights_confirmed;
    const start = $('#ddg-start'), saveButton = $('#ddg-save'), error = $('.form-error', form);
    const statusBox = $('#ddg-status'), activeBox = $('#ddg-active');
    let busy = false, activeJob = initial.active_job;
    const alive = () => form.isConnected && $('#dialog').open;
    function options() {
      const phrases = [...new Set(keywords.value.split(/\r?\n/).map(value => value.trim().replace(/\s+/g, ' ')).filter(Boolean))];
      keywords.setCustomValidity(phrases.length > 8 ? 'Use up to 8 keyword phrases.'
        : phrases.some(value => value.length > 100) ? 'Keep each phrase within 100 characters.' : '');
      return { keywords: phrases, limit: Number(form.elements.limit.value), safesearch: form.elements.safesearch.value };
    }
    function update() {
      const settings = options();
      const name = `"${String(initial.model_name).replaceAll('"', ' ').trim().replace(/\s+/g, ' ')}"`;
      const queries = (settings.keywords.length ? settings.keywords : ['']).map(phrase => `${name}${phrase ? ' ' + phrase : ''}`);
      $('#ddg-queries', form).innerHTML = queries.map(query => `<li>${esc(query)}</li>`).join('');
      start.disabled = busy || Boolean(activeJob) || !rights.checked;
      saveButton.disabled = busy;
      form.setAttribute('aria-busy', String(busy));
      activeBox.innerHTML = activeJob ? `<p>A search is already ${esc(activeJob.status || 'queued')} for this model.</p>${activeJob.can_view === false ? '<p>Reopen this dialog after it finishes to start another search.</p>' : linkbtn('Open job queue', '#/jobs', 'clock', 'btn-small')}` : '';
    }
    async function persist(queue) {
      if (busy || !alive()) return;
      const settings = options();
      if (!form.reportValidity()) return;
      if (queue && (!rights.checked || activeJob)) return;
      error.textContent = '';
      statusBox.textContent = queue ? 'Queuing image search…' : 'Saving search settings…';
      busy = true;
      update();
      const controls = [keywords, form.elements.limit, form.elements.safesearch, rights];
      controls.forEach(control => { control.disabled = true; });
      try {
        const result = await api(queue ? path + '/scrape' : path, {
          method: queue ? 'POST' : 'PUT', body: queue ? { ...settings, rights_confirmed: true } : settings
        });
        if (!alive()) return;
        if (queue) {
          closeDialog();
          toast(`DuckDuckGo search queued for ${initial.model_name}.`);
          navigate('jobs');
        } else {
          keywords.value = result.settings.keywords.join('\n');
          form.elements.limit.value = result.settings.limit;
          form.elements.safesearch.value = result.settings.safesearch;
          activeJob = result.active_job || null;
          statusBox.textContent = 'Search settings saved for this model.';
        }
      } catch (err) {
        if (!alive()) return;
        error.textContent = err.message;
        statusBox.textContent = '';
        if (queue && (err.status === 409 || err.transport)) {
          try { activeJob = (await api(path)).active_job; } catch {}
        }
        if (alive()) error.scrollIntoView({ block: 'nearest' });
      } finally {
        busy = false;
        if (alive()) {
          controls.forEach(control => { control.disabled = false; });
          update();
        }
      }
    }
    form.addEventListener('input', event => {
      if (event.target !== rights) rights.checked = false;
      statusBox.textContent = '';
      update();
    });
    form.addEventListener('change', update);
    form.addEventListener('submit', event => { event.preventDefault(); void persist(true); });
    saveButton.addEventListener('click', () => { void persist(false); });
    update();
  }

  function facebookJob(job) {
    const fb = job.facebook;
    if (!fb) return '';
    const model = id(fb.model_id), result = job.result || {};
    const source = job.kind === 'facebook' ? external(fb.source, fb.source, 'fb-source') : esc(fb.source);
    const hasItems = result.created || result.skipped || result.failed;
    const counts = result.created == null || (!hasItems && needsFacebookFile(job)) ? '' : `<div class="chips">
      ${badge(`${num(result.created)} saved`, 'green')}${badge(`${num(result.skipped)} skipped`)}
      ${badge(`${num(result.failed)} failed`, result.failed ? 'red' : '')}
      ${result.pages ? badge(`${num(result.pages)} ${result.pages === 1 ? 'page' : 'pages'}`) : ''}
    </div>`;
    const warnings = Array.isArray(result.warnings) ? [...new Set(result.warnings)] : [];
    const interrupted = ['failed', 'cancelled'].includes(job.status);
    const stats = result.archive_stats;
    const details = stats ? [
      [stats.embedded, stats.embedded === 1 ? 'embedded item' : 'embedded items'], [stats.filtered, 'filtered out'],
      [stats.unsupported, 'with unsupported encoding'], [stats.invalid, 'unreadable'],
      [stats.candidates, 'sent for validation']
    ].filter(([count], index) => Number.isInteger(count) && (count > 0 || index === 0))
      .map(([count, label]) => `${num(count)} ${label}`).join(' · ') : '';
    return `<div class="fb-job">
      ${model ? `<a href="#/models/${model}">${esc(fb.model_name || 'Model')} · #${model}</a>` : ''}
      <div>${source}</div>
      ${details ? `<div class="fb-archive-stats">${esc(details)}</div>` : ''}${counts}
      ${job.can_import !== false && result.created > 0 && ['succeeded', 'failed', 'cancelled'].includes(job.status) ? `<div><a download href="/api/v1/jobs/${id(job.id)}/facebook.zip" class="btn btn-small">${icon('download')}Download ZIP</a></div>` : ''}
      ${warnings.map(message => `<p>${esc(job.can_import !== false && message === 'Skipped a resource without Chrome base64 encoding.'
        ? 'The earlier importer skipped a different encoding. Try the original saved page again.' : message)}</p>`).join('')}
      ${interrupted && job.can_import === false ? '<p>This destination is no longer available for imports.</p>' : ''}
      ${interrupted && job.can_import !== false && job.kind === 'facebook_direct' ? '<p>Submit fresh direct links in Facebook bulk download to retry.</p>' : ''}
    </div>`;
  }

  async function facebookDialog(modelId) {
    const pageToken = state.pageToken;
    const [targets, requested] = await Promise.all([
      api('/review/targets'),
      modelId ? api(`/models/${modelId}`).then(data => object(data, 'model')).catch(() => null) : null
    ]);
    if (pageToken !== state.pageToken || $('#dialog').open) return;
    if (!targets.items.length) {
      openDialog('Facebook bulk download', empty('Choose a model first',
        'Create a model or get access to an active profile before importing media.', 'users',
        btn('Create a model', 'new-model', 'plus', 'btn-primary'), true));
      return;
    }
    const initial = requested && editable(requested) && requested.status !== 'archived' && requested.consent_status !== 'revoked'
      ? requested : null;
    const choices = rows => rows.map(model => [model.id, `${model.name} · #${model.id}`]);
    const recent = targets.items.slice();
    if (initial && !recent.some(m => m.id === initial.id)) recent.unshift(initial);
    const content = `<div id="fb-fields">
      <div class="fb-mode" role="radiogroup" aria-label="Source type">
        <label><input type="radio" name="mode" value="archive" checked><span>${icon('file')} Saved file</span></label>
        <label><input type="radio" name="mode" value="direct"><span>${icon('link')} Direct links</span></label>
        <label><input type="radio" name="mode" value="public"><span>${icon('globe')} Public sources</span></label>
      </div>
      <div class="fb-target">
        ${field('query', 'Find a model', '', { type: 'search', placeholder: 'Filter by name', attrs: 'maxlength="120" autocomplete="off"' })}
        ${field('model_id', 'Assign batch to', initial?.id || '', { options: [['', 'Choose a model'], ...choices(recent)], required: true })}
        <p id="fb-hits" role="status">${targets.more ? 'Search by name to see more models.' : ''}</p>
      </div>
      <div id="fb-direct" hidden>
        ${field('links', 'Direct media links', '', { type: 'textarea', required: true, rows: 3,
          attrs: 'maxlength="409700" autocomplete="off" spellcheck="false" autocapitalize="none"',
          placeholder: 'https://…fbcdn.net/…',
          help: 'Paste up to 100 HTTPS links to photos or videos on fbcdn.net or fbsbx.com, one per line. Leave out account credentials.' })}
        <p class="fb-help">The worker uses these private links for this job only. Links can expire. Submit fresh ones if a download fails.</p>
      </div>
      <div id="fb-public" hidden>
        ${field('sources', 'Facebook users or links', '', { type: 'textarea', required: true, rows: 3,
          attrs: 'maxlength="41000" autocomplete="off" spellcheck="false" autocapitalize="none"',
          placeholder: '@username\nhttps://www.facebook.com/username/photos',
          help: 'One per line, up to 20. Enter a username, ID or HTTPS link to a profile, album, post, photo or video.' })}
        <div id="fb-links"></div>
        <p class="fb-help">Facebook can block automated scans even when a profile opens in your browser. If blocked, choose Saved file and import an authorized media ZIP.</p>
      </div>
      <div id="fb-archive">
        <div class="field">
          <label for="fb-file">Saved Facebook page or media ZIP · up to 64 MiB</label>
          <input type="file" id="fb-file" name="file" accept=".mhtml,.mht,.zip,multipart/related,application/x-mimearchive,application/zip" required>
          <span class="field-help">Choose a ZIP containing only this model’s media or a saved Facebook page (.mhtml or .mht). Exclude sensitive or unrelated files.</span>
        </div>
        <p class="fb-help">A saved page must contain the actual photos or videos. Links alone cannot be imported here. For large exports, unpack the ZIP and use Upload media on the model’s profile.</p>
      </div>
      <div class="fb-limits">
        ${field('kind', 'Media type', 'both', { options: [['both', 'Photos and videos'], ['image', 'Photos only'], ['video', 'Videos only']] })}
        ${field('limit', 'Items per source', 25, { type: 'number', required: true, attrs: 'min="1" max="100" inputmode="numeric"' })}
        ${field('max_pages', 'Pages per source', 8, { type: 'number', required: true, attrs: 'min="1" max="15" inputmode="numeric"' })}
      </div>
      <div class="fb-confirm">
        <p id="fb-summary" role="status"></p>
        ${check('rights_confirmed', 'I have permission to import and store this media for the selected model.', false, true)}
      </div>
    </div>`;
    openDialog('Facebook bulk download', dialogForm(content, 'Queue import'), submit, false,
      'No API key needed. Imported media stays private.');
    const form = $('#dialog-form'), fields = $('#fb-fields');
    const { query, model_id: picker, sources, links: directLinks, mode, file, limit, max_pages: pages, rights_confirmed: rights } = form.elements;
    const hits = $('#fb-hits'), links = $('#fb-links'), summary = $('#fb-summary');
    const active = () => form.isConnected && $('#dialog').open;
    const lines = (input = sources) => input.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    const more = 'Showing 50 matches. Narrow your search to see more.';
    let timer, revision = 0, linkRevision = 0;
    function updateSummary() {
      const direct = mode.value === 'direct';
      const n = mode.value === 'archive' ? file.files.length : lines(direct ? directLinks : sources).length;
      const target = picker.value ? picker.selectedOptions[0].text : 'choose a model';
      const maximum = direct ? Math.min(n, Number(limit.value)) : n * Number(limit.value);
      const count = n > (direct ? 100 : 20) ? (direct ? 'Maximum 100 links' : 'Maximum 20 sources')
        : !n ? 'Add a source' : !limit.validity.valid ? 'Choose a limit from 1 to 100'
        : `Up to ${num(maximum)} ${maximum === 1 ? 'item' : 'items'}`;
      summary.textContent = `${count} · ${target}`;
    }
    async function offerLinks(preloaded) {
      const current = ++linkRevision;
      rights.checked = false;
      updateSummary();
      links.replaceChildren();
      const mid = id(picker.value);
      if (!mid) return;
      const model = preloaded || await api(`/models/${mid}`).then(data => object(data, 'model')).catch(() => null);
      if (!active() || linkRevision !== current || id(picker.value) !== mid || !model || !editable(model)) return;
      for (const link of model.links || []) {
        const safe = safeURL(link.url);
        if (!safe) continue;
        const url = new URL(safe);
        if (url.protocol !== 'https:' || url.port || !/^(?:(?:www|m|mobile|web)\.)?facebook\.com$/.test(url.hostname)) continue;
        if ([...url.searchParams.keys()].some(k => /token|password|secret|api.?key/i.test(k))) continue;
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.fbLink = '';
        button.className = 'text-button';
        button.textContent = 'Add saved link · ' + url.pathname + url.search;
        button.addEventListener('click', () => {
          if (!lines().includes(safe)) sources.value = [sources.value.trim(), safe].filter(Boolean).join('\n');
          rights.checked = false;
          updateSummary();
          sources.focus();
        });
        links.append(button);
      }
    }
    query.addEventListener('keydown', event => { if (event.key === 'Enter') event.preventDefault(); });
    query.addEventListener('input', () => {
      const requestId = ++revision;
      clearTimeout(timer);
      picker.replaceChildren(new Option('Choose a model', ''));
      offerLinks();
      hits.textContent = 'Searching…';
      timer = setTimeout(async () => {
        if (!active()) return;
        try {
          const data = query.value.trim() ? await api(`/review/targets?${qs({q: query.value.trim()})}`) : targets;
          if (!active() || requestId !== revision) return;
          choices(data.items).forEach(([value, label]) => picker.add(new Option(label, value)));
          hits.textContent = data.more ? more : data.items.length ? '' : 'No matching models you manage.';
        } catch (error) { if (active() && requestId === revision) hits.textContent = error.message; }
      }, 180);
    });
    picker.addEventListener('change', () => offerLinks());
    fields.addEventListener('input', updateSummary);
    const defaultRights = rights.nextElementSibling.textContent;
    const perSourceLabel = limit.previousElementSibling.textContent;
    const limits = {archive: '25', public: '25', direct: '100'};
    let previousMode = mode.value;
    function switchMode() {
      const archive = mode.value === 'archive', isPublic = mode.value === 'public';
      limits[previousMode] = limit.value;
      previousMode = mode.value;
      limit.value = limits[mode.value];
      limit.previousElementSibling.textContent = isPublic ? perSourceLabel : 'Item limit';
      rights.nextElementSibling.textContent = isPublic
        ? 'I have express permission from Facebook to scan these sources and permission to store this media for the selected model.'
        : defaultRights;
      $('#fb-public', form).hidden = sources.disabled = !isPublic;
      pages.disabled = pages.closest('.field').hidden = !isPublic;
      $('#fb-direct', form).hidden = directLinks.disabled = mode.value !== 'direct';
      $('#fb-archive', form).hidden = file.disabled = !archive;
      $('button[type=submit]', form).textContent = archive ? 'Queue import' : 'Queue download';
      rights.checked = false;
      $('.form-error', form).textContent = '';
      updateSummary();
    }
    for (const control of mode) control.addEventListener('change', switchMode);
    switchMode();
    offerLinks(initial);

    async function submit(data) {
      const archive = data.get('mode') === 'archive', direct = data.get('mode') === 'direct';
      const params = {model_id: id(data.get('model_id')), kind: data.get('kind'), limit: Number(data.get('limit'))};
      if (!params.model_id || !data.has('rights_confirmed')) throw new Error('Choose a model and confirm permission.');
      let body;
      if (archive) {
        const upload = data.get('file');
        if (!upload?.size || !/\.(mhtml|mht|zip)$/i.test(upload.name)) throw new Error('Choose a saved MHTML, MHT or ZIP file.');
        if (upload.size > 64 * 1024 * 1024) throw new Error('The saved file exceeds 64 MiB. Unpack large ZIPs and use Upload media.');
        body = new FormData();
        for (const [key, value] of Object.entries(params)) body.set(key, value);
        body.set('file', upload);
        body.set('rights_confirmed', '1');
      } else if (direct) {
        const urls = lines(directLinks);
        if (!urls.length || urls.length > 100) throw new Error('Enter between 1 and 100 direct media links.');
        body = {...params, links: urls, rights_confirmed: true};
        if (new TextEncoder().encode(JSON.stringify(body)).length > 256 * 1024)
          throw new Error('These links exceed the request size limit. Split them into smaller batches.');
      } else {
        const inputs = lines();
        if (!inputs.length || inputs.length > 20) throw new Error('Enter between 1 and 20 Facebook sources.');
        body = {...params, sources: inputs, max_pages: Number(data.get('max_pages')), rights_confirmed: true};
      }
      fields.inert = true;
      try {
        const result = await api('/imports/facebook' + (archive ? '/archive' : direct ? '/direct' : ''), {method: 'POST', body});
        if (active()) {
          closeDialog();
          navigate('jobs');
        }
        toast(`${result.jobs.length} Facebook ${result.jobs.length === 1 ? 'job' : 'jobs'} queued.`);
      } finally {
        fields.inert = false;
      }
    }
  }

  async function importPage() {
    const selected = state.params.get('platform');
    const [options, providers] = await Promise.all([
      modelOptions(state.params.get('model_id'), 'Unassigned', true),
      selected && !sourceNames.has(selected) ? api('/integrations') : null
    ]);
    for (const source of items(providers)) sourceNames.set(source.id, source.name);
    const platform = sourceNames.has(selected) ? selected : '';
    const modes = [['public_media', 'Download media'], ['bookmark', 'Save source links only'], ['metadata', 'Single page metadata']];
    if (isAdmin()) modes.push(['crawl', 'Crawl the same website']);
    const fromSearch = platform.endsWith('_images');
    const source = platform ? sourceLabel(platform) : 'Detect from URL';
    return `${pageHeader('Bring your sources together', 'Import public media or save private links. No API key needed.',
      linkbtn('View integrations', '#/integrations', 'plug'), 'Import media')}
      <div class="columns-2">
        <section class="panel">
          <div class="panel-header"><div><h2>Import from URLs</h2><p>New content stays private.</p></div>${icon('link')}</div>
          <div class="panel-body">
            <form id="import-form">
              <div class="form-error" role="alert"></div>
              <div class="form-grid">
                ${field('mode', 'Import mode', state.params.get('mode') || 'public_media', {options: modes})}
                ${field('model_id', 'Assign to model', state.params.get('model_id') || '', {options})}
                <div class="full source-tag">
                  <input type="hidden" name="platform" value="${esc(platform)}">
                  ${icon('globe', 'icon-sm')} ${esc(source)}
                </div>
                ${field('urls', 'Source URLs', state.params.get('url') || '', {type: 'textarea', full: true,
                  required: true, rows: 4, placeholder: 'https://example.com/gallery',
                  attrs: 'maxlength="41000" autocapitalize="none" spellcheck="false" autocomplete="off" inputmode="url"',
                  help: 'Up to 20 public URLs, one per line. Leave out passwords and private access links.'})}
                <p class="full import-tip" role="status" id="import-tip"></p>
                ${field('kind', 'Media type', 'all', {options: [['all', 'Photos and videos'], ['image', 'Photos only'], ['video', 'Videos only']]})}
                ${field('limit', 'Files per URL', 10, {type: 'number', required: true, attrs: 'min="1" max="50" inputmode="numeric"', help: '1–50 files, up to 20 MiB each and 256 MiB total per URL.'})}
                ${isAdmin() ? `<div class="full crawl-options" hidden>
                  ${check('unlimited', 'Unlimited crawl')}
                  ${field('max_pages', 'Maximum pages', 10, {type: 'number', required: true, attrs: 'min="1" max="25" inputmode="numeric"'})}
                </div>` : ''}
                <div class="full">${check('download', 'Download discovered media into managed storage')}</div>
                <div class="full">${check('rights_confirmed', 'I have permission to import and store this content.', false, true)}</div>
              </div>
              <div class="form-actions"><button type="submit" class="btn btn-primary">${icon('download')}Queue import</button></div>
            </form>
          </div>
        </section>
        <div class="stack">
          ${panel('Upload from your device', `<p class="muted">If the site blocks downloads or loads media only after sign-in, use files you have permission to store. A ZIP or saved MHTML page must include the media itself.</p>
            <div class="button-row form-summary">
              ${btn('Choose files', 'upload', 'upload', 'btn-primary', `data-platform="${esc(platform)}"`)}
              ${btn('Import archive', 'source-archive', 'file', '', `data-platform="${esc(platform || 'web')}"`)}
            </div>`)}
          ${panel('How imports work', `<div class="stack">
            <div class="auth-feature">${icon('download')}<div><strong>Download media</strong><span>Use a direct photo or video URL, or a page with media in its public HTML. The importer follows site rules and skips scripts.</span></div></div>
            <div class="auth-feature">${icon('link')}<div><strong>Save a link</strong><span>Keep the URL as a bookmark without contacting the site.</span></div></div>
            <div class="auth-feature">${icon('lock')}<div><strong>Review before sharing</strong><span>Check the files in Job queue. Unassigned media appears in Review inbox.</span></div></div>
            ${canCreateModel() && (!platform || platform === 'facebook') ? `<div>${facebookAction(state.params.get('model_id'))}</div>` : ''}
            ${fromSearch ? `<div>${external('Search images', imageSearchHomes[platform], 'btn')}</div>` : ''}
          </div>`)}
        </div>
      </div>`;
  }

  function initImportForm(form) {
    const {mode, download, max_pages, unlimited, platform, kind, limit, rights_confirmed} = form.elements;
    const tips = {
      public_media: platform.value.endsWith('_images')
        ? 'Open a search result and paste the original page or image URL. Search results pages are unsupported.'
        : 'Paste a public page or direct media link. Downloads use no account or cookies.',
      bookmark: 'Saves the URLs only. The worker will not visit these sites.',
      metadata: 'Read a public website page. For social media files, choose Download media.',
      crawl: 'Follow links on the same website. Use a regular website URL. Social platforms have separate import options.'
    };
    const toggle = (field, show) => {
      if (!field) return;
      field.disabled = !show;
      field.closest('.field, .full').hidden = !show;
    };
    function update() {
      const media = mode.value === 'public_media';
      const webTool = mode.value === 'metadata' || mode.value === 'crawl';
      toggle(platform, !webTool);
      toggle(kind, media);
      toggle(limit, media);
      toggle(download, webTool);
      const crawl = mode.value === 'crawl' && isAdmin();
      if (unlimited && !crawl) unlimited.checked = false;
      toggle(unlimited, crawl);
      toggle(max_pages, crawl && !unlimited?.checked);
      if (!webTool) download.checked = false;
      $('#import-tip', form).textContent = crawl && unlimited?.checked
        ? 'Follow links on the same website until there are no new pages or you select Cancel in Job queue. No page, item or time limit. Use a regular website URL. Downloads are optional.'
        : tips[mode.value];
      rights_confirmed.checked = false;
    }
    mode.addEventListener('change', update);
    unlimited?.addEventListener('change', update);
    form.addEventListener('input', event => {
      if (event.target !== rights_confirmed) rights_confirmed.checked = false;
    });
    update();
  }


  const tiktokAccounts = '/integrations/tiktok/accounts';
  const tiktokImport = () => btn('Import from TikTok', 'collect', 'download', 'btn-primary', 'data-provider="tiktok" data-name="TikTok"');
  const tiktokData = () => linkbtn('TikTok data', '#/integrations/tiktok', 'database', 'btn-small');
  const tiktokName = account => account.display_name || (account.username ? '@' + account.username : 'Account #' + id(account.id));
  const tiktokScopes = scopes => (scopes || []).map(scope => `<code>${esc(scope)}</code>`).join(' ');
  function tiktokLink(label, value) {
    const safe = safeURL(value);
    if (!safe) return '';
    const u = new URL(safe);
    if (u.protocol !== 'https:' || u.port || !(u.hostname === 'tiktok.com' || u.hostname.endsWith('.tiktok.com'))) return '';
    return external(label, u.origin + u.pathname, 'text-button');
  }
  // Large API counters arrive as decimal strings to preserve every digit.
  const tiktokCount = value => typeof value === 'string' && /^[0-9]{1,19}$/.test(value) ? BigInt(value).toLocaleString() : num(value);
  function tiktokMetrics(entries) {
    // Omit missing fields, preserving a measured zero.
    const known = entries.filter(([, value]) => value != null);
    return known.length ? `<dl class="tt-metrics">${known.map(([label, value]) => `<div><dt>${label}</dt><dd>${tiktokCount(value)}</dd></div>`).join('')}</dl>` : '';
  }
  function tiktokAccount(account, detail = false) {
    const accountId = id(account.id), name = tiktokName(account);
    const videoAccess = account.scopes?.includes('video.list');
    const info = [account.display_name && account.username ? '@' + account.username : '',
      'Updated ' + new Date(account.updated_at * 1000).toLocaleString()].filter(Boolean);
    const metrics = tiktokMetrics([['Followers', account.follower_count], ['Following', account.following_count],
      ['Total likes', account.likes_count], ['Public videos', account.video_count]]);
    return `<article class="panel tt-account">
      <div class="panel-body stack">
        <div class="tt-heading">
          <span class="mini-avatar">${esc(initials(name))}</span>
          <div class="tt-title">
            <div class="button-row"><h2>${esc(name)}</h2>${account.is_verified ? badge('Verified on TikTok', 'blue') : ''}</div>
            <p>${esc(info.join(' · '))}</p>
          </div>
          ${tiktokLink('View profile', account.profile_deep_link)}
        </div>
        ${account.bio_description ? `<p class="tt-bio">${esc(account.bio_description)}</p>` : ''}
        ${metrics}
        <div class="tt-footer">
          <div class="button-row">
            ${badge(videoAccess ? num(account.stored_videos) + (account.stored_videos === 1 ? ' saved video' : ' saved videos') : 'Profile only', 'violet')}
            ${account.has_more ? badge('More on TikTok', 'yellow') : ''}
            ${detail && account.stored_videos ? tiktokAlbumAction(0, 0, accountId) : ''}
            ${!detail ? linkbtn('View details', '#/integrations/tiktok/' + accountId, 'chevron', 'btn-small') : ''}
          </div>
          ${btn('Clear data', 'clear-tiktok', 'trash', 'text-button danger', `data-id="${accountId}" data-name="${esc(name)}"`)}
        </div>
        ${detail ? `<p class="tt-scopes">Scopes at last import ${tiktokScopes(account.scopes)}</p>` : ''}
      </div>
    </article>`;
  }
  function tiktokVideo(video) {
    const title = video.title || video.video_description || 'Untitled video';
    const details = [video.create_time ? date(video.create_time) : '', video.duration != null ? num(video.duration) + ' s' : '',
      video.width && video.height ? num(video.width) + ' × ' + num(video.height) : '', video.is_aigc ? 'AI-generated' : ''].filter(Boolean);
    return `<article class="tt-video">
      <div class="tt-title">
        <h3>${esc(title)}</h3>
        ${video.video_description && video.video_description !== title ? `<p>${esc(video.video_description)}</p>` : ''}
        <p>${esc(details.join(' · '))}</p>
        <div class="button-row"><span>ID ${esc(video.id)}</span>${tiktokLink('Open video', video.share_url)}</div>
      </div>
      ${tiktokMetrics([['Views', video.view_count], ['Likes', video.like_count], ['Comments', video.comment_count], ['Shares', video.share_count]])}
    </article>`;
  }
  async function tiktokPage(accountId) {
    if (!isAdmin()) return empty('Administrator access required', 'Only administrators can inspect saved TikTok data.', 'shield', linkbtn('Back to integrations', '#/integrations'));
    const query = qs({ page: id(state.params.get('page')) || 1, per_page: 20 });
    const data = await api(`${tiktokAccounts}${accountId ? '/' + accountId + '/videos' : ''}?${query}`);
    if (accountId) {
      const videos = data.total ? panel('Saved videos', items(data).map(tiktokVideo).join('') ||
        linkbtn('First page', '#/integrations/tiktok/' + accountId), '', 'From the latest import, newest first.') :
        empty('No saved videos', data.account.scopes?.includes('video.list') ? 'TikTok returned no video records in this import.' : 'This import only included profile data.', 'video', '', true);
      return `<div class="tt-page">${pageHeader('TikTok account', 'Only administrators can see this data.', linkbtn('All accounts', '#/integrations/tiktok', 'back'), 'TikTok data')}
        <div class="stack">${tiktokAccount(data.account, true)}${videos}</div>${pagination(data)}</div>`;
    }
    const setup = !data.api_enabled
      ? panel('Add TikTok posts', `<div class="stack-sm"><p>Import public links or your own files directly into a private album.</p>
          <div class="button-row">${tiktokAlbumAction()}</div></div>`)
      : data.configured
      ? `<div class="tt-connection"><div class="button-row">${icon('lock')}${badge('Token configured', 'green')}<span>${data.source === 'file' ? 'Private file' : 'Server environment'}</span></div><div class="tt-scopes">Configured scopes ${tiktokScopes(data.scopes)}</div></div>`
      : panel('Optional account connection', `<div class="stack-sm">${data.config_error ? notice(data.config_error, 'warning') : ''}
          <p>To add posts from public links or your own files, choose Import TikTok posts. No token is needed.</p>
          <div class="button-row">${tiktokAlbumAction()}</div>
          <p>For authorized account data, run this command in your project folder. Enter the authorized account’s access token at the hidden prompt.</p>
          <pre class="code-box">.venv/bin/python -m modelmanager tiktok configure</pre>
          <p>The default scopes are <code>user.info.basic</code> and <code>video.list</code>. Reload this page after setup.</p>
          <details><summary>Change the requested scopes</summary>
            <p>Append <code>--scopes</code> and the permissions granted to your app, separated by commas. Use <code>--scopes user.info.basic</code> for the profile alone. Add <code>user.info.profile</code> for the username and bio or <code>user.info.stats</code> for account totals.</p>
          </details>
          <div class="button-row">${btn('Reload', 'reload', 'refresh', 'btn-small')}${external('Display API guide', 'https://developers.tiktok.com/doc/display-api-get-started', 'text-button')}</div></div>`);
    const accounts = data.total ? (items(data).map(account => tiktokAccount(account)).join('') ||
      empty('No accounts on this page', 'Return to the first page to see saved accounts.', 'database', linkbtn('All accounts', '#/integrations/tiktok'), true)) :
      empty('No saved accounts', data.configured ? 'Choose Import from TikTok to save the authorized account’s profile here.' : 'Saved account details appear here. Imported files are in Media library.', 'database', '', true);
    return `<div class="tt-page">
      ${pageHeader('TikTok data', data.api_enabled ? 'Each account import replaces the saved profile and video list for that account.' : 'Review previously saved profiles and video lists.', linkbtn('Integrations', '#/integrations', 'back') + (data.configured ? tiktokImport() : ''), 'Administrators only')}
      <div class="stack">${setup}${accounts}</div>${pagination(data)}
    </div>`;
  }
  function clearTikTok(accountId, name) {
    openDialog('Clear TikTok data?', dialogForm(
      notice(`This permanently removes the saved profile and video records for ${name} from this database. You’ll need to queue pending TikTok imports again for all accounts. Your access token, imported library items and backups remain. TikTok itself is unchanged.`, 'warning'),
      'Clear data', true), async () => {
      await api(tiktokAccounts + '/' + accountId, { method: 'DELETE', body: { confirm: true } });
      closeDialog();
      toast('Local TikTok data cleared.');
      navigate('integrations/tiktok');
    });
  }
  async function collectTikTok() {
    const token = state.pageToken;
    const settings = await api(tiktokAccounts + '?per_page=1');
    if (token !== state.pageToken) return;
    if (!settings.configured) { navigate('integrations/tiktok'); return; }
    const videos = settings.scopes.includes('video.list');
    const options = videos ? await modelOptions() : [];
    if (token !== state.pageToken) return;
    const choices = videos ? `
      ${field('limit', 'Maximum recent videos', 20, { type: 'number', attrs: 'min="1" max="100"', required: true, help: 'Choose 1 to 100 videos.' })}
      ${field('library', 'Media library', 'none', { options: [['none', 'Metadata only'], ['links', 'Also save links'], ['covers', 'Save links and cover images']] })}
      <div class="full" id="tt-assignment" hidden>${field('model_id', 'Assign new library items to a model', '', { options })}</div>` :
      '<p class="full muted">Profile only. Video imports require the video.list scope.</p>';
    const content = `${notice('The server token selects the account. This import replaces its saved profile and video list. Existing media library items stay in place.')}
      <div class="form-grid">${choices}
        <div class="full">${check('rights_confirmed', 'I have permission to import and store the selected account data.', false, true)}</div>
      </div>`;
    openDialog('Import from TikTok', dialogForm(content, 'Queue import'), async data => {
      const library = videos && ['links', 'covers'].includes(data.get('library'));
      const body = { account: 'me', rights_confirmed: data.has('rights_confirmed'),
        limit: videos ? Number(data.get('limit')) : 20, metadata_only: !library,
        download: library && data.get('library') === 'covers',
        model_id: library ? nullableNumber(data.get('model_id')) : null };
      await api('/integrations/tiktok/collect', { method: 'POST', body });
      closeDialog();
      toast('TikTok import queued. Open TikTok data when the job finishes.');
      navigate('jobs');
    });
    if (videos) {
      const library = $('#dialog-form [name=library]');
      library.addEventListener('change', () => { $('#tt-assignment').hidden = library.value === 'none'; });
    }
  }
  const tiktokAlbumAction = (model = 0, album = 0, account = 0, cls = '') => canCreateModel()
    ? btn('Import TikTok posts', 'tiktok-album', 'video', account ? 'btn-small' : cls,
      `data-model="${id(model)}" data-album="${id(album)}" data-account="${id(account)}"`)
    : '';

  function tiktokAlbumJob(job) {
    if (job.kind !== 'tiktok_album') return '';
    const result = job.result || {}, album = id(result.album_id);
    const counts = [
      ['posts', result.posts === 1 ? 'post' : 'posts', 'violet'],
      ['added', 'added to album', 'green'], ['created', 'new in library'],
      ['skipped', 'skipped'], ['failed', 'failed', result.failed ? 'red' : '']
    ].filter(([key]) => result[key] != null);
    const warnings = Array.isArray(result.warnings) ? [...new Set(result.warnings)] : [];
    if (!album && !counts.length && !warnings.length) return '';
    return `<div class="tt-album-job">
      <div class="chips">${counts.map(([key, label, color]) => badge(`${num(result[key])} ${label}`, color)).join('')}
        ${result.has_more ? badge('More posts available', 'yellow') : ''}</div>
      ${warnings.map(message => `<p>${esc(message)}</p>`).join('')}
      ${album ? `<div>${linkbtn('Open album', '#/albums/' + album, 'folder', 'btn-small')}</div>` : ''}
    </div>`;
  }

  async function tiktokAlbumDialog(modelId, albumId, accountId) {
    const page = state.pageToken;
    const accountVideos = account => api(`${tiktokAccounts}/${account}/videos?per_page=100`);
    const albumsFor = (model, pageNumber = 1) => api(`/albums?model_id=${model}&per_page=100&page=${pageNumber}`);
    const [targets, initial, albums, config, saved] = await Promise.all([
      !modelId ? api('/review/targets') : null,
      modelId ? api(`/models/${modelId}`).then(data => object(data, 'model')) : null,
      modelId ? albumsFor(modelId) : null,
      isAdmin() ? api(tiktokAccounts + '?per_page=100').catch(error => {
        if (accountId || error.status === 401 || error.status === 403) throw error;
        // Account sync is optional. An unavailable snapshot cannot block local posts.
        return null;
      }) : null,
      isAdmin() && accountId ? accountVideos(accountId) : null
    ]);
    if (page !== state.pageToken || $('#dialog').open) return;
    if (initial && (!editable(initial) || initial.status === 'archived' || initial.consent_status === 'revoked'))
      throw new Error('Choose an active model you manage.');
    if (!initial && !items(targets).length) {
      openDialog('Import TikTok posts', empty('Choose a model first',
        'Create a model or request access to an active profile before importing posts.', 'users',
        btn('Create a model', 'new-model', 'plus', 'btn-primary'), true));
      return;
    }

    const accounts = items(config).filter(account => account.stored_videos > 0);
    if (saved?.total && !accounts.some(account => account.id === accountId)) accounts.unshift(saved.account);
    if (accountId && !saved?.total) throw new Error('No saved posts remain on this account. Reload TikTok data.');
    const sources = [['profile', 'Public TikTok profile'], ['links', 'Paste post links'], ['archive', 'Upload a media ZIP']];
    if (config?.configured && config.scopes?.includes('video.list')) sources.push(['live', 'Connected account']);
    if (accounts.length) sources.push(['saved', 'Saved post links']);
    const profiles = new Set((initial?.links || []).map(link =>
      /^https:\/\/(?:(?:www|m)\.)?tiktok\.com\/(@[a-z0-9._]{1,30})\/?(?:[?#].*)?$/i.exec(link.url)?.[1]).filter(Boolean));
    const modelChoices = rows => rows.map(model => [model.id, `${model.name} · #${model.id}`]);
    const choices = initial ? [] : [['', 'Choose a model'], ...modelChoices(targets.items)];
    const options = accounts.map(account => [account.id, `${tiktokName(account)} · #${account.id}`]);
    const content = `<div id="tt-album-fields">
      <div class="tt-album-grid">
        ${field('mode', 'Import from', accountId ? 'saved' : 'profile', {options: sources})}
        ${field('limit', 'Max posts', 100, {type: 'number', required: true, attrs: 'min="1" max="100" inputmode="numeric"'})}
      </div>
      <div data-source="profile archive">
        ${field('profile', 'TikTok username or profile URL', profiles.size === 1 ? [...profiles][0] : '',
          {required: true, placeholder: '@creator', attrs: 'autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="2048"'})}
      </div>
      <p class="field-help" data-source="profile">Saves links visible on the public page. If TikTok hides posts, paste links or upload a ZIP.</p>
      <div data-source="links">
        ${field('links', 'Post links from one profile', '', {required: true, type: 'textarea', rows: 3,
          attrs: 'maxlength="204900" autocapitalize="none" autocomplete="off" spellcheck="false"',
          placeholder: 'https://www.tiktok.com/@creator/video/7123456789012345678',
          help: 'Paste up to 100 full video or photo links, one per line.'})}
      </div>
      <div class="field" data-source="archive">
        <label for="tt-album-file">Media ZIP · up to 64 MiB</label>
        <input id="tt-album-file" type="file" name="file" accept=".zip,application/zip" required>
        <span class="field-help">Use a 15–20 digit post ID for each filename, such as 7123456789012345678.mp4 or 7123456789012345678_1.jpg.</span>
      </div>
      <div class="stack-sm" data-source="live">
        <p class="field-help">Saves recent post links from the account connected to this server. The saved profile and video list stay unchanged.</p>
      </div>
      <div data-source="profile links live">
        ${check('download', 'Try to save public videos and photos')}
        <p class="field-help" data-source="profile links">Post links stay in the album if public files are unavailable.</p>
      </div>
      <div class="stack-sm" data-source="saved">
        ${field('account_id', 'Saved account', accountId || accounts[0]?.id, {options, required: true})}
        <div id="tt-album-posts"></div>
      </div>
      <div class="tt-album-target">
        ${targets?.more ? field('query', 'Find a model', '', {type: 'search', placeholder: 'Filter by name',
          attrs: 'autocomplete="off" maxlength="120"', help: 'Showing up to 50 matches.'}) : ''}
        ${initial ? `<div class="tt-album-model">${icon('user', 'icon-sm')}<strong>${esc(initial.name)}</strong>${badge('Model #' + modelId)}
          <input type="hidden" name="model_id" value="${modelId}"></div>` :
          field('model_id', 'Model', '', {options: choices, required: true})}
        ${field('album_id', 'Private album', '', {options: [['', 'New or matching album']]})}
        ${field('album_title', 'Album name', 'TikTok posts', {required: true, attrs: 'maxlength="180"'})}
        <p class="field-help" id="tt-album-note" role="status"></p>
        <p class="field-help" id="tt-album-match">A matching name reuses your private album on this model.</p>
      </div>
      ${check('rights_confirmed', 'I have permission to import and store these posts for this model.', false, true)}
    </div>`;
    openDialog('Import TikTok posts', dialogForm(content, 'Queue import'), submit, false,
      'Import up to 100 posts into a private album.');
    const form = $('#dialog-form'), fields = $('#tt-album-fields');
    const {mode, model_id: model, album_id: album, album_title: title, account_id: account,
      limit, query, rights_confirmed: rights} = form.elements;
    const posts = $('#tt-album-posts', fields), note = $('#tt-album-note', fields);
    const active = () => form.isConnected && $('#dialog').open;
    let albumRevision = 0, postRevision = 0, searchRevision = 0, timer;
    const newOption = () => new Option('New or matching album', '');
    function showTitle() {
      $('#tt-album-match', fields).hidden = title.closest('.field').hidden = title.disabled = Boolean(album.value);
    }

    async function loadAlbums(firstPage, selected = 0) {
      const revision = ++albumRevision, mid = id(model.value);
      rights.checked = false;
      album.replaceChildren(newOption());
      album.disabled = true;
      note.textContent = '';
      showTitle();
      if (!mid) return;
      try {
        note.textContent = 'Loading albums…';
        const choices = new Map();
        let data = firstPage || await albumsFor(mid);
        while (active() && revision === albumRevision) {
          for (const item of items(data)) {
            if (item.visibility === 'private' && item.model_id === mid && editable(item))
              choices.set(item.id, `${item.title} · ${num(item.media_count)} items · #${item.id}`);
          }
          if (data.page * data.per_page >= data.total || !items(data).length) break;
          data = await albumsFor(mid, data.page + 1);
        }
        if (!active() || revision !== albumRevision) return;
        if (selected && !choices.has(selected)) throw new Error('Album unavailable. Reopen the model and select a private album.');
        for (const [key, label] of choices) album.add(new Option(label, key));
        album.value = selected ? String(selected) : '';
        album.disabled = false;
        note.textContent = '';
        showTitle();
      } catch (error) {
        if (active() && revision === albumRevision) note.textContent = error.message;
      }
    }

    function showCount() {
      const counter = $('#tt-selected', posts);
      if (counter) counter.textContent = `${$$('input:checked', posts).length} of ${$$('input', posts).length} selected`;
    }
    async function showPosts() {
      const revision = ++postRevision, aid = id(account.value);
      if (posts.dataset.loaded === String(aid)) return;
      delete posts.dataset.loaded;
      posts.textContent = 'Loading saved posts…';
      try {
        const data = saved && aid === accountId ? saved : await accountVideos(aid);
        if (!active() || revision !== postRevision) return;
        rights.checked = false;
        const videos = items(data).filter(video => video.share_url);
        const omitted = items(data).length - videos.length;
        if (!videos.length) {
          posts.textContent = 'No usable post links. Choose another source or refresh the saved account.';
          return;
        }
        posts.dataset.loaded = String(aid);
        posts.innerHTML = `<div class="button-row"><strong id="tt-selected" role="status"></strong>
          <button type="button" class="text-button" data-select="all">Select all</button>
          <button type="button" class="text-button" data-select="none">Clear selection</button></div>
          <div class="tt-post-list" role="group" aria-label="Saved post links">${videos.map(video => `
            <label class="check-field"><input type="checkbox" name="video_ids" value="${esc(video.id)}" checked>
              <span><strong>${esc((video.title || video.video_description || 'TikTok post').slice(0, 160))}</strong>
              <span>${video.create_time ? date(video.create_time) + ' · ' : ''}${esc(video.id)}</span></span>
            </label>`).join('')}</div>
          ${omitted ? `<p>${num(omitted)} unavailable without share links.</p>` : ''}`;
        showCount();
      } catch (error) {
        if (active() && revision === postRevision) posts.textContent = error.message;
      }
    }
    function showSource() {
      for (const group of $$('[data-source]', fields)) {
        group.hidden = !group.dataset.source.split(' ').includes(mode.value);
        for (const input of $$('input,textarea,select', group)) input.disabled = group.hidden;
      }
      form.elements.download.checked = false;
      form.elements.download.nextElementSibling.textContent = mode.value === 'live'
        ? 'Also save cover images when available' : 'Try to save public videos and photos';
      limit.closest('.field').hidden = limit.disabled = mode.value === 'saved';
      if (mode.value === 'saved') showPosts();
      else ++postRevision;
      $('.form-error', form).textContent = '';
    }
    if (query) {
      query.addEventListener('keydown', event => { if (event.key === 'Enter') event.preventDefault(); });
      query.addEventListener('input', () => {
        const revision = ++searchRevision;
        clearTimeout(timer);
        model.replaceChildren(new Option('Searching…', ''));
        loadAlbums();
        timer = setTimeout(async () => {
          if (!active()) return;
          try {
            const data = query.value.trim() ? await api(`/review/targets?${qs({q: query.value.trim()})}`) : targets;
            if (!active() || revision !== searchRevision) return;
            model.replaceChildren(new Option(data.items.length ? 'Choose a model' : 'No matches', ''));
            for (const [key, label] of modelChoices(data.items)) model.add(new Option(label, key));
          } catch (error) {
            if (active() && revision === searchRevision) model.replaceChildren(new Option(error.message, ''));
          }
        }, 180);
      });
    }
    posts.addEventListener('click', event => {
      const button = event.target.closest('[data-select]');
      if (!button) return;
      for (const box of $$('input', posts)) box.checked = button.dataset.select === 'all';
      rights.checked = false;
      showCount();
    });
    posts.addEventListener('change', showCount);
    fields.addEventListener('input', event => { if (event.target !== rights) rights.checked = false; });
    mode.addEventListener('change', showSource);
    account.addEventListener('change', showPosts);
    album.addEventListener('change', showTitle);
    model.addEventListener('change', () => loadAlbums());
    showSource();
    loadAlbums(albums, albumId);

    async function submit(data) {
      const mid = id(data.get('model_id')), aid = id(data.get('album_id'));
      if (!mid || album.disabled) throw new Error('Select a model and wait for its albums to load.');
      if (!data.has('rights_confirmed')) throw new Error('Confirm permission to import these posts.');
      const source = data.get('mode');
      const params = {mode: source, model_id: mid, limit: Number(data.get('limit')),
        rights_confirmed: true, ...(aid ? {album_id: aid} : {album_title: data.get('album_title').trim()})};
      if (!aid && !params.album_title) throw new Error('Enter an album name.');
      if (['profile', 'archive'].includes(source)) params.profile = data.get('profile').trim();
      if (['profile', 'links', 'live'].includes(source)) params.download = data.has('download');
      if (source === 'links') {
        params.links = data.get('links').split(/\r?\n/).map(link => link.trim()).filter(Boolean);
        if (!params.links.length || params.links.length > 100) throw new Error('Paste 1 to 100 post links.');
      } else if (source === 'saved') {
        params.account_id = id(data.get('account_id'));
        params.video_ids = data.getAll('video_ids');
        params.limit = params.video_ids.length;
        if (!params.limit) throw new Error('Select at least one saved post.');
      }
      let body = params;
      if (source === 'archive') {
        const file = data.get('file');
        if (!file?.size || !/\.zip$/i.test(file.name)) throw new Error('Choose a media ZIP file.');
        if (file.size > 64 * 1024 * 1024) throw new Error('Choose a smaller media ZIP, up to 64 MiB.');
        body = new FormData();
        for (const [key, value] of Object.entries(params)) body.set(key, value);
        body.set('rights_confirmed', '1');
        body.set('file', file);
      }
      fields.inert = true;
      try {
        const result = await api('/imports/tiktok', {method: 'POST', body});
        if (active()) {
          closeDialog();
          navigate('jobs');
        }
        toast(`TikTok import queued as job #${id(result.job.id)}.`);
      } finally {
        fields.inert = false;
      }
    }
  }

  // Source cards always lead with imports that require no provider credentials.
  const imageSearchHomes = {
    google_images: 'https://images.google.com/',
    duckduckgo_images: 'https://duckduckgo.com/?ia=images&iax=images',
    yandex_images: 'https://yandex.com/images/'
  };
  const sourceNames = new Map();
  const sourceLabel = key => sourceNames.get(key) || ({bigo: 'Bigo Live', pof: 'Plenty of Fish',
    sexcom: 'sex.com', xhamster: 'xHamster', tiktok: 'TikTok', onlyfans: 'OnlyFans',
    freeones: 'FreeOnes', duckduckgo_images: 'DuckDuckGo Images'}[key] || human(key));

  function sourceActions(source) {
    const key = source.id;
    const actions = Array.isArray(source.keyless_actions) ? source.keyless_actions : ['upload', 'bookmark'];
    const buttons = [];
    for (const mode of new Set(actions)) {
      const cls = 'btn-small' + (buttons.length ? '' : ' source-primary');
      let action = '';
      switch (mode) {
        case 'public_media':
          action = linkbtn('Import URLs', '#/imports?' + qs({mode: 'public_media', platform: key}), 'download', cls);
          break;
        case 'upload':
          action = btn('Upload media', 'upload', 'upload', cls, `data-platform="${esc(key)}"`);
          break;
        case 'archive':
          action = btn('Import archive', 'source-archive', 'file', cls, `data-platform="${esc(key)}"`);
          break;
        case 'bookmark':
          action = linkbtn('Save a link', '#/imports?' + qs({mode: 'bookmark', platform: key}), 'link', cls);
          break;
        case 'website':
          action = linkbtn('Page metadata', '#/imports?mode=metadata', 'globe', cls);
          break;
        case 'eporner_models':
          if (isAdmin()) action = linkbtn('Import models', '#/admin/eporner', 'users', cls);
          break;
        case 'reddit_bulk':
          action = redditAction('', cls);
          break;
        case 'facebook_bulk':
          action = facebookAction('', cls);
          break;
        case 'tiktok_album':
          action = tiktokAlbumAction(0, 0, 0, cls);
          break;
        case 'profile':
          if (canCreateModel()) action = btn('Look up profile', 'source-profile', 'user', cls, `data-platform="${esc(key)}"`);
          break;
        case 'search':
          if (imageSearchHomes[key]) action = external('Search images', imageSearchHomes[key], 'btn ' + cls);
          break;
      }
      if (action) buttons.push(action);
    }
    if (key === 'tiktok' && isAdmin()) buttons.push(tiktokData());
    return buttons.join('');
  }

  function optionalConnection(source) {
    const fields = source.credential_fields || source.fields || [];
    if (!isAdmin() || !fields.length || (source.api_status || source.status) === 'retired') return '';
    const provider = source.id, label = provider === 'facebook' ? 'Facebook Page API' : source.name;
    const collect = source.configured ? btn('Import via API', 'collect', 'download', 'btn-small',
      `data-provider="${esc(provider)}" data-name="${esc(label)}"`) : '';
    return `<div class="source-optional">
      <div class="button-row"><strong>${esc(label)}</strong>${collect}</div>
      <details><summary>Connection setup</summary>
        <p>${esc(source.api_description || source.description)}</p>
        <p>Configure only if you need account access. In the project folder, run</p>
        <pre class="code-box">bash mm.sh configure ${esc(provider === 'google_images' ? 'google' : provider)}</pre>
        ${provider !== 'tiktok' ? `<p>Settings</p><pre class="code-box">${esc(fields.join('\n'))}</pre>` : ''}
        ${external('Provider documentation', source.docs_url, 'text-button')}
      </details>
    </div>`;
  }

  function sourceCard(source) {
    const key = source.id;
    const names = [source.name, key.replaceAll('_', ' '), key === 'pof' ? 'POF' : ''];
    const allowed = canCreateModel() || !['facebook', 'tiktok', 'freeones', 'onlyfans', 'babepedia'].includes(key);
    const description = allowed && source.keyless_description ? source.keyless_description :
      'Import public media URLs, use local files or save a link.';
    return `<article class="integration-card" data-source="${esc(key)}" data-match="${esc(names.join(' ').toLowerCase())}">
      <div class="integration-head">
        <span aria-hidden="true" class="integration-logo">${esc(initials(source.name))}</span>
        <h2>${esc(source.name)}</h2>
      </div>
      <p>${esc(description)}</p>
      <div class="source-actions">${sourceActions(source)}</div>
    </article>`;
  }

  async function integrationsPage() {
    const catalog = await api('/integrations');
    const sources = items(catalog);
    for (const source of sources) sourceNames.set(source.id, source.name);
    const advanced = isAdmin() && catalog.api_enabled ? sources.map(optionalConnection).join('') : '';
    const featured = ['reddit', 'facebook', 'tiktok', 'web'];
    const rank = key => featured.includes(key) ? featured.indexOf(key) : featured.length;
    sources.sort((a, b) => rank(a.id) - rank(b.id));
    return `<div class="sources-page">
      ${pageHeader('Your integrations', 'Import public URLs, use files from your device or save private links. No API key needed.',
        linkbtn('Import URLs', '#/imports', 'link', 'btn-primary'), 'Import media')}
      ${sources.length ? `<div class="toolbar source-tools">
        <div class="toolbar-search">${icon('search')}
          <label for="source-search" class="sr-only">Find a source</label>
          <input id="source-search" type="search" placeholder="Find a source…" maxlength="80" autocomplete="off" spellcheck="false">
        </div>
        <span id="source-count" class="count-label" role="status">${num(sources.length)} sources</span>
      </div>
      <div class="integration-grid">${sources.map(sourceCard).join('')}</div>
      <div id="source-empty" hidden>${empty('No matching sources', 'Try another platform name.', 'search',
        btn('Clear search', 'clear-source-search', 'close', 'btn-small'), true)}</div>` :
      empty('No integrations available', 'Refresh to reload your sources.', 'plug', btn('Refresh', 'reload', 'refresh'))}
      ${advanced ? `<details id="advanced-connections" class="panel">
        <summary>Advanced account connections</summary>
        <div class="panel-body"><p>These optional API tools use the accounts configured on this server.</p>${advanced}</div>
      </details>` : ''}
    </div>`;
  }

  function filterSources(input) {
    const query = input.value.toLowerCase().trim().replace(/[^a-z0-9]/g, '');
    let count = 0;
    for (const card of $$('.integration-card[data-match]')) {
      card.hidden = !card.dataset.match.replace(/[^a-z0-9]/g, '').includes(query);
      if (!card.hidden) count++;
    }
    $('#source-count').textContent = num(count) + (count === 1 ? ' source' : ' sources');
    $('#source-empty').hidden = count !== 0;
  }

  async function redditDialog(modelId = '') {
    const page = state.pageToken;
    const options = await modelOptions(modelId, 'Unassigned', true);
    if (page !== state.pageToken || $('#dialog').open) return;
    const content = `<div class="form-grid" id="reddit-fields">
      <div class="field full"><label for="reddit-sources">Subreddits or user profiles</label>
        <textarea id="reddit-sources" name="sources" rows="5" maxlength="20480" required placeholder="r/example&#10;u/example&#10;https://www.reddit.com/user/example/"></textarea>
        <span class="field-help">One source per line, up to 10. Newest public posts only, no API credentials. Only directly exposed Reddit photos and videos.</span></div>
      ${field('model_id', 'Assign to model', modelId, {options, full: true, help: 'Leave unassigned unless you have documented permission to associate this media with the model.'})}
      ${field('kind', 'Media type', 'all', {options: [['all', 'Photos and videos'], ['image', 'Photos'], ['video', 'Videos']]})}
      ${field('limit', 'Max files per source', 50, {type: 'number', required: true, attrs: 'min="1" max="100"'})}
      ${field('max_pages', 'Max listing pages per source', 3, {type: 'number', required: true, attrs: 'min="1" max="10"'})}
      <div class="full"><p class="field-help">Reddit requires written authorization for automated scraping. This importer respects robots rules even when the general override is enabled. Access restrictions stop the job. Without authorization, use Import archive on the Reddit integration card.</p>
        ${check('reddit_agreement', 'I have prior written authorization from Reddit for this automated access.', false, true)}
        ${check('rights_confirmed', 'I have permission to store these files and associate them with any selected model.', false, true)}</div>
    </div>`;
    openDialog('Reddit bulk download', dialogForm(content, 'Queue import'), async (data, form) => {
      const sources = String(data.get('sources') || '').split(/\r?\n/).map(s => s.trim()).filter(Boolean);
      if (!sources.length || sources.length > 10) throw new Error('Enter 1–10 Reddit sources.');
      if (!data.has('reddit_agreement') || !data.has('rights_confirmed')) throw new Error('Confirm authorization and media rights first.');
      const fields = $('#reddit-fields', form);
      fields.inert = true;
      try {
        const result = await api('/imports/reddit', {method: 'POST', body: {sources,
          model_id: data.get('model_id') || null, kind: data.get('kind'), limit: Number(data.get('limit')),
          max_pages: Number(data.get('max_pages')), reddit_agreement: true, rights_confirmed: true}});
        if (form.isConnected && $('#dialog').open) { closeDialog(); navigate('jobs'); }
        toast(`${result.jobs.length} Reddit job(s) queued.`);
      } finally { fields.inert = false; }
    }, false, 'New media stays private.');
    const form = $('#dialog-form');
    form.addEventListener('change', event => {
      if (!['reddit_agreement', 'rights_confirmed'].includes(event.target.name)) {
        form.elements.reddit_agreement.checked = false;
        form.elements.rights_confirmed.checked = false;
      }
    });
  }

  async function sourceArchiveDialog(platform, modelId = '') {
    const page = state.pageToken;
    const selectedModel = $('#import-form [name=model_id]')?.value ?? modelId;
    const options = await modelOptions(selectedModel, 'Unassigned', true);
    if (page !== state.pageToken || $('#dialog').open) return;
    const label = sourceLabel(platform);
    const content = `<div class="form-grid" id="source-archive-fields">
      <div class="field full">
        <label for="source-archive-file">Media ZIP or saved page · up to 64 MiB</label>
        <input type="file" id="source-archive-file" name="file" required accept=".zip,.mht,.mhtml,application/zip,multipart/related">
        <span class="field-help">Choose a ZIP containing only photos and videos or a saved MHTML page with embedded media. Leave out private messages and unrelated files.</span>
      </div>
      ${field('model_id', 'Assign to model', selectedModel, {options, full: true, help: 'Leave unassigned to organize later in Review inbox.'})}
      ${field('kind', 'Media type', 'both', {options: [['both', 'Photos and videos'], ['image', 'Photos'], ['video', 'Videos']]})}
      ${field('limit', 'Maximum items', 100, {type: 'number', required: true, attrs: 'min="1" max="100" inputmode="numeric"'})}
      <div class="full">${check('rights_confirmed', 'I have permission to import and store this media.', false, true)}</div>
    </div>`;
    openDialog('Import archive', dialogForm(content, 'Queue import'), async (data, form) => {
      const file = data.get('file');
      if (!file?.size || !/\.(zip|mht|mhtml)$/i.test(file.name)) throw new Error('Choose a nonempty .zip, .mht or .mhtml file.');
      if (file.size > 64 * 1024 * 1024) throw new Error('Choose a file up to 64 MiB or split it into smaller ZIPs.');
      if (!data.has('rights_confirmed')) throw new Error('Please confirm permission first.');
      data.set('platform', platform);
      data.set('rights_confirmed', '1');
      if (!data.get('model_id')) data.delete('model_id');
      const fields = $('#source-archive-fields', form);
      fields.inert = true;
      try {
        await api('/imports/archive', {method: 'POST', body: data});
        if (form.isConnected && $('#dialog').open) {
          closeDialog();
          navigate('jobs');
        }
        toast(`${label} archive queued.`);
      } finally { fields.inert = false; }
    }, false, label + ' · New media stays private.');
    const form = $('#dialog-form');
    form.addEventListener('change', event => {
      if (event.target !== form.elements.rights_confirmed) form.elements.rights_confirmed.checked = false;
    });
  }

  function archiveJob(job) {
    if (job.kind !== 'source_archive' && !(job.kind === 'import' && job.mode === 'public_media')) return '';
    const result = job.result || {};
    const counts = [['created', 'saved', 'green'], ['skipped', 'skipped'], ['failed', 'failed', 'red']]
      .filter(([key]) => result[key] != null && (job.kind === 'source_archive' || result[key] > 0));
    const warnings = Array.isArray(result.warnings) ? [...new Set(result.warnings)] : [];
    const first = id(result.media_ids?.[0]);
    return `<div class="archive-result">
      ${job.reddit_source ? `<p>${esc(job.reddit_source)}</p>` : ''}
      ${counts.length ? `<div class="chips">${counts.map(([key, label, color]) =>
        badge(num(result[key]) + ' ' + label, result[key] ? color : '')).join('')}</div>` : ''}
      ${warnings.map(message => `<p>${esc(message)}</p>`).join('')}
      ${first ? `<div>${linkbtn('Open first item', '#/media/' + first, 'image', 'btn-small')}</div>` : ''}
    </div>`;
  }


  async function jobsPage() {
    const data = await api(`/jobs?${qs({ ...Object.fromEntries(state.params), per_page: 30 })}`);
    return `${pageHeader('Job queue', 'Track imports, processing, and queued work. Updates automatically.', btn('Refresh', 'refresh-jobs', 'refresh'), 'Background work')}<div id="jobs-container">${jobList(items(data))}${pagination(data)}</div><p class="form-summary">Jobs need a running worker. Start one using the command in your installation guide.</p>`;
  }
  async function refreshJobs() { if (state.route !== 'jobs' || document.hidden) { if (state.route === 'jobs') state.jobTimer = setTimeout(refreshJobs, 7000); return; } try { const data = await api(`/jobs?${qs({ ...Object.fromEntries(state.params), per_page: 30 })}`); if (state.route === 'jobs' && $('#jobs-container')) $('#jobs-container').innerHTML = jobList(items(data)) + pagination(data); } catch (error) { toast(error.message, 'error'); } if (state.route === 'jobs') state.jobTimer = setTimeout(refreshJobs, 7000); }
  const reviewSections = {
    media: 'Unassigned', temporary: 'Temporary profiles', evidence: 'Evidence',
    claims: 'Claims', comparisons: 'Comparisons'
  };

  function hintMarkup(hint) {
    const context = hint.category === 'context' ? 'Account' : hint.category === 'legacy' ? 'Older import' : 'Suggested';
    return `<div class="hint-line"><span>${context}</span> <strong>${esc(hint.name)}</strong>
      ${external('Source', hint.source_url, 'text-button')}</div>`;
  }

  function reviewRow(item, groupSize) {
    const mid = id(item.id), src = localURL(item.thumbnail_url);
    const hints = item.name_hints || [];
    const preview = src ? `<img src="${esc(src)}" alt="" loading="lazy">` : icon(item.kind === 'video' ? 'video' : item.kind === 'link' ? 'link' : 'image');
    return `<article class="review-row">
      ${canCreateModel() ? `<label class="review-check"><input type="checkbox" data-review-id="${mid}">
        <span class="sr-only">Select ${esc(item.title)}</span></label>` : ''}
      <a class="review-art" href="#/media/${mid}" aria-label="Open media ${mid}">${preview}</a>
      <div class="review-info"><a class="review-title" href="#/media/${mid}">${esc(item.title)}</a>
        <div class="review-byline">${esc(human(item.source_platform))} · ${esc(human(item.kind))} · ${esc(human(item.visibility))}
          ${item.source_url ? external('Original', item.source_url, 'text-button') : ''}</div>
        ${hints.slice(0, 2).map(hintMarkup).join('')}
        ${hints.length > 2 ? `<details><summary>${hints.length - 2} more</summary>${hints.slice(2).map(hintMarkup).join('')}</details>` : ''}
        ${canCreateModel() && groupSize > 1 ? btn(`Select ${groupSize} with this name and source`, 'select-related', 'layers', 'btn-small', `data-id="${mid}"`) : ''}
      </div>
    </article>`;
  }

  function reviewMedia(result) {
    const rows = result.items;
    const groups = new Map();
    const keys = new Map();
    for (const row of rows) {
      const hints = row.name_hints.filter(h => h.category === 'subject');
      if (hints.length !== 1) continue;
      // A generic platform homepage (e.g. Telegram's private-chat fallback)
      // is not a common source document, even if two labels happen to match.
      const source = safeURL(hints[0].source_url);
      if (!source) continue;
      const address = new URL(source);
      if (address.pathname === '/' && !address.search) continue;
      const key = JSON.stringify([row.owner_id, hints[0].source_url, hints[0].name.normalize('NFC').toLowerCase()]);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(row.id);
      keys.set(row.id, key);
    }
    state.reviewRows = rows;
    state.related = new Map([...keys].map(([mid, key]) => [mid, groups.get(key)]));
    const q = state.params.get('q') || '';
    return `<form id="filter-form" class="toolbar review-search" role="search">
        <div class="toolbar-search">${icon('search')}<label class="sr-only" for="review-q">Search unassigned media</label>
          <input id="review-q" name="q" value="${esc(q)}" placeholder="Search title, platform or source URL" maxlength="160"></div>
        <button type="submit" class="btn">Search</button>${q ? btn('Clear', 'clear-filters', 'close', 'btn-ghost') : ''}
      </form>
      ${!rows.length ? empty(q ? 'No matching items' : 'All caught up', q ? 'Try another title or source.' : 'Unassigned uploads and imports will appear here.', 'check', '', true) : `
      ${canCreateModel() ? `<div class="review-actions">
        <label class="review-check"><input type="checkbox" id="review-all">This page</label>
        <span id="review-count" role="status">0 selected</span>
        ${btn('Organize', 'organize', 'folder', 'btn-primary btn-small', 'disabled')}
      </div>` : ''}
      <div class="review-grid ${canCreateModel() ? '' : 'read-only'}">${rows.map(row => reviewRow(row, state.related.get(row.id)?.length || 0)).join('')}</div>`}`;
  }

  function reviewSelection() {
    const selected = $$('[data-review-id]:checked').map(input => id(input.dataset.reviewId));
    const all = $('#review-all');
    if (all) {
      all.checked = selected.length === state.reviewRows.length;
      all.indeterminate = selected.length > 0 && !all.checked;
      $('#review-count').textContent = `${selected.length} selected`;
      $('[data-action="organize"]').disabled = !selected.length;
      $$('.review-row').forEach(row => row.classList.toggle('picked', $('[data-review-id]', row).checked));
    }
    return selected;
  }

  function organizeReview() {
    const ids = reviewSelection();
    if (!ids.length) return;
    const selected = state.reviewRows.filter(row => ids.includes(row.id));
    const withHints = selected.some(row => row.name_hints.some(h => h.category === 'subject'));
    const publicCount = selected.filter(row => row.visibility === 'public').length;
    const summary = `<details class="review-summary"><summary>Review ${ids.length} selected ${ids.length === 1 ? 'item' : 'items'}</summary>
      <ul>${selected.map(row => `<li>${esc(row.title)}</li>`).join('')}</ul></details>`;
    const content = `<div class="stack">${summary}
      ${publicCount ? notice(`${publicCount} public item(s) will become private.`, 'warning') : ''}
      ${field('destination', 'Destination', 'temporary', {options: [['temporary', 'New temporary profile'], ['existing', 'Existing profile']]})}
      <div id="new-profile-help" class="muted">The new private profile gets a numbered label. You can review its name later.</div>
      <div id="review-existing" hidden>
        ${field('query', 'Find a profile', '', {type: 'search', attrs: 'maxlength="120" autocomplete="off"', placeholder: 'Search managed profiles'})}
        ${field('model_id', 'Choose a profile', '', {options: [['', 'Select a profile']]})}
        <p class="muted" id="review-hits" role="status"></p>
      </div>
      ${field('album_title', 'New private album (optional)', '', {attrs:'maxlength="180"', placeholder: 'Album title'})}
      ${withHints ? check('save_hints', 'Save sourced names as pending evidence for this profile.', true) : ''}
      ${check('confirmed', 'I reviewed these items and authorize the profile owner to manage them. The items will be private.', false, true)}
    </div>`;
    openDialog('Organize selection', dialogForm(content, 'Save assignment'), async data => {
      const temporary = data.get('destination') === 'temporary';
      const result = await api('/review/assign', {method:'POST', body:{
        media_ids: ids, temporary, model_id: temporary ? null : nullableNumber(data.get('model_id')),
        album_title: data.get('album_title'), save_hints: data.has('save_hints'), confirmed: data.has('confirmed')
      }});
      closeDialog();
      toast(`${result.assigned} assigned to ${result.name}. ${result.evidence_added} new name suggestions.`);
      navigate(`models/${id(result.model_id)}`);
    });
    const form = $('#dialog-form'), dest = form.elements.destination, query = form.elements.query;
    const picker = form.elements.model_id, hits = $('#review-hits');
    let seq = 0, timer;
    function updateOptions() {
      const stamp = ++seq;
      clearTimeout(timer);
      picker.replaceChildren(new Option('Select a profile', ''));
      hits.textContent = 'Looking up profiles…';
      timer = setTimeout(async () => {
        if (!form.isConnected || !$('#dialog').open) return;
        try {
          const data = await api(`/review/targets?${qs({q: query.value})}`);
          if (seq !== stamp || !form.isConnected) return;
          data.items.forEach(m => picker.add(new Option(`${m.name} · #${m.id} · ${human(m.status)} · Owner #${m.owner_id}`, m.id)));
          hits.textContent = data.more ? 'Showing 50 results. Refine your search to see more.' : data.items.length ? '' : 'No matching profiles you manage.';
        } catch (error) { if (seq === stamp) hits.textContent = error.message; }
      }, 180);
    }
    dest.addEventListener('change', () => {
      const existing = dest.value === 'existing';
      $('#new-profile-help').hidden = existing;
      $('#review-existing').hidden = !existing;
      picker.required = existing;
      if (existing) updateOptions();
    });
    query.addEventListener('input', updateOptions);
  }

  function adoptName(button) {
    const name = button.dataset.name, model = button.dataset.model;
    const content = `<div class="stack"><p class="wrap">Change <strong>${esc(model)}</strong> to <strong>${esc(name)}</strong> and move this temporary profile to private drafts.</p>
      ${external('Review the original source', button.dataset.source, 'text-button')}
      ${check('confirmed', 'I checked the source and verified this profile name.', false, true)}</div>`;
    openDialog('Confirm profile name', dialogForm(content, 'Save as draft'), async data => {
      const result = await api('/review/adopt-name', {method: 'POST', body: {evidence_id: id(button.dataset.id), confirmed: data.has('confirmed')}});
      closeDialog();
      toast('Name approved. Profile saved as a private draft.');
      navigate(`models/${id(result.model_id)}`);
    });
  }

  async function reviewPage() {
    const section = state.params.get('section') || 'media';
    const pageToken = state.pageToken;
    const result = await api(`/review/inbox?${qs({section, page: state.params.get('page'), q: state.params.get('q')})}`);
    if (state.pageToken !== pageToken) return '';
    const tabs = Object.entries(reviewSections).map(([key, label]) =>
      `<a class="tab ${section === key ? 'active' : ''}" ${section === key ? 'aria-current="page"' : ''} href="#/review?section=${key}">
        ${esc(label)} <span class="review-badge">${num(result.counts[key])}</span></a>`).join('');
    const rows = result.items;
    const descriptions = {
      media: canCreateModel() ? 'Choose a profile and optionally create a private album. Check suggested names against their sources.' : 'Review your uploads and their sources. Model accounts and administrators can organize profiles.',
      temporary: 'Open a numbered profile to review name evidence, edit its bio or organize more media.',
      evidence: 'Review the source before approving a detail. Use a verified name to move a temporary profile to drafts.',
      claims: 'Review requests to manage a profile.',
      comparisons: 'Local comparisons with enrolled references for the same consenting model. Scores do not establish identity.'
    };
    let body;
    if (section === 'media') body = reviewMedia(result);
    else if (!rows.length) body = empty(`No ${reviewSections[section].toLowerCase()} to review`, descriptions[section], 'check', '', true);
    else if (section === 'temporary') body = `<div class="card-grid">${rows.map(modelCard).join('')}</div>`;
    else if (section === 'evidence') body = evidenceHTML(rows, true);
    else if (section === 'claims') body = `<div class="stack">${rows.map(claimCard).join('')}</div>`;
    else body = `<div class="stack">${rows.map(m => `<article class="evidence-card">
      <div class="evidence-header"><a href="#/models/${id(m.model_id)}">${esc(m.model_name)}</a>${status(m.status)}</div>
      <a class="wrap" href="#/media/${id(m.media_id)}">${esc(m.title)}</a>
      <p class="muted">${m.score == null ? 'No single face could be compared.' : `Cosine similarity ${Number(m.score).toFixed(3)}`}</p>
    </article>`).join('')}</div>`;
    return `${pageHeader('Review inbox', descriptions[section], btn('', 'reload', 'refresh', 'btn-icon', 'aria-label="Refresh inbox"'))}
      <nav class="tabs review-tabs" aria-label="Inbox sections">${tabs}</nav>${body}${pagination(result)}`;
  }
  function claimCard(claim) { return `<article class="evidence-card"><div class="evidence-header"><strong>${esc(claim.model_name || `Model #${claim.model_id}`)}</strong>${status(claim.status || 'pending')}</div><p class="muted">Requested by ${esc(claim.username || claim.claimant_name || `user #${claim.user_id || claim.claimant_id}`)}</p><p class="pre-wrap">${esc(claim.evidence || claim.evidence_text)}</p>${isAdmin() && (claim.status || 'pending') === 'pending' ? `<div class="button-row">${btn('Approve ownership', 'review-claim', 'check', 'btn-small', `data-id="${id(claim.id)}" data-value="approved"`)}${btn('Reject', 'review-claim', 'close', 'btn-small btn-ghost', `data-id="${id(claim.id)}" data-value="rejected"`)}</div>` : ''}</article>`; }
  async function favoritesPage() {
    const result = await api('/favorites'); const list = items(result).length ? items(result) : result.favorites || [];
    return `${pageHeader('Your favorites', 'The profiles and media you want to come back to.', '', 'Saved for later')}${list.length ? `<div class="card-grid">${list.map(entry => { const target = entry.target || entry.item || entry; const type = entry.target_type || entry.type || 'media'; const targetId = entry.target_id || target.id; if (type === 'model' && target.name) return modelCard({ ...target, id: targetId }); if (type === 'album' && target.title) return albumCard({ ...target, id: targetId }); if (type === 'media' && target.kind) return mediaCard({ ...target, id: targetId }); return `<a class="panel" href="#/${({ model: 'models', media: 'media', album: 'albums' })[type] || 'media'}/${id(targetId)}"><div class="panel-body"><div class="empty-icon">${icon(type === 'model' ? 'users' : type === 'album' ? 'folder' : 'image')}</div><h3>${esc(target.name || target.title || entry.title || `${human(type)} #${targetId}`)}</h3><p class="muted">${esc(human(type))}</p></div></a>`; }).join('')}</div>` : empty('Keep the good ones close', 'Tap Save on a model, media item, or album to add it here.', 'heart', linkbtn('Explore models', '#/models', 'users'))}`;
  }
  function authPage(mode) {
    if (state.user) return empty('You are signed in', `Continue to your workspace as ${state.user.username}.`, 'check', linkbtn('Open overview', '#/dashboard', 'arrow', 'btn-primary'));
    if (mode === 'register' && !state.session.registration_open) return empty('Registration is currently closed', 'Ask your workspace administrator to enable registration, or sign in with an existing account.', 'lock', linkbtn('Sign in', '#/login', 'user'));
    if (mode === 'setup' && !state.session.setup_required) return empty('This workspace is already set up', 'Sign in with your administrator account to manage the workspace.', 'check', linkbtn('Sign in', '#/login'));
    const setup = mode === 'setup', register = mode === 'register';
    const title = setup ? 'Create your workspace' : register ? 'Create an account' : 'Welcome back';
    return `<div class="auth-wrap"><section class="auth-aside"><div class="eyebrow">A place for every profile</div><h1>Meet your new media workspace.</h1><p>Models, media, albums, and sources. Connected in a workspace that puts you in control.</p><div class="auth-features"><div class="auth-feature">${icon('users')}<div><strong>Profiles with a complete picture</strong><span>Bios, links, media, and documented details.</span></div></div><div class="auth-feature">${icon('layers')}<div><strong>A collection that makes sense</strong><span>Organize, import, and review in one place.</span></div></div><div class="auth-feature">${icon('shield')}<div><strong>Built around your permissions</strong><span>Private content and clear ownership.</span></div></div></div></section><section class="auth-card"><h2>${title}</h2><p>${setup ? 'Set up the administrator account for this installation.' : register ? 'Choose your account type and make yourself at home.' : 'Sign in to organize your collection.'}</p><form id="auth-form" data-mode="${mode}"><div class="form-error" role="alert"></div>${setup ? field('token', 'Setup token', '', { required: true, type: 'password', attrs: 'autocomplete="off"', help: 'Copy the one-time token shown by the initialization command on your server.' }) : ''}${field('username', 'Username', '', { required: true, attrs: 'autocomplete="username" minlength="3" maxlength="32" pattern="[A-Za-z0-9_.-]{3,32}"', placeholder: 'Your username' })}${register || setup ? field('email', 'Email address', '', { type: 'email', attrs: 'autocomplete="email" maxlength="254"', placeholder: 'you@example.com' }) : ''}${field('password', 'Password', '', { required: true, type: 'password', attrs: `autocomplete="${register || setup ? 'new-password' : 'current-password'}" ${register || setup ? 'minlength="12"' : ''} maxlength="256"`, help: register || setup ? 'Use at least 12 characters.' : '' })}${register || setup ? field('confirm_password', 'Confirm password', '', { required: true, type: 'password', attrs: 'autocomplete="new-password" minlength="12" maxlength="256"' }) : ''}${register ? field('role', 'Account type', 'user', { options: [['user', 'User — browse and curate'], ['model', 'Model — manage your own profile']], help: 'Administrator access is assigned by an existing administrator.' }) : ''}<button type="submit" class="btn btn-primary btn-wide">${setup ? 'Create administrator account' : register ? 'Create account' : 'Sign in'}${icon('arrow')}</button></form><div class="auth-bottom">${setup ? 'Your setup token is required to protect this first account.' : register ? 'Already have an account?<a href="#/login">Sign in</a>' : state.session.setup_required ? 'New installation?<a href="#/setup">Set up administrator</a>' : state.session.registration_open ? 'New to this workspace?<a href="#/register">Create an account</a>' : 'Need an account? Contact your workspace administrator.'}</div></section></div>`;
  }
  function accountPage() {
    return `${pageHeader('Your account', 'Manage your profile, password, and saved data.', btn('Sign out', 'logout', 'logout'), 'Personal settings')}<div class="columns-2"><div class="stack">${panel('Profile', `<form id="account-form"><div class="form-error" role="alert"></div><div class="form-grid">${field('username', 'Username', state.user.username, { attrs: 'readonly', help: 'Your username identifies this account.' })}${field('role', 'Role', human(state.user.role), { attrs: 'readonly' })}${field('display_name', 'Display name', state.user.display_name || '', { full: true, attrs: 'maxlength="100"' })}${field('email', 'Email address', state.user.email || '', { type: 'email', full: true, attrs: 'maxlength="254" autocomplete="email"' })}${field('current_password', 'Current password', '', { type: 'password', full: true, attrs: 'autocomplete="current-password" maxlength="256"', help: 'Required only when changing your email address.' })}</div>${actionsFooter}</form>`)}${panel('Your data', '<p class="muted">Download an export of the data associated with your account. Media file contents are managed separately from this JSON export.</p><div class="button-row form-summary">' + btn('Export my account', 'export-account', 'download') + '</div>')}</div><div class="stack">${panel('Change password', `<form id="password-form"><div class="form-error" role="alert"></div><div class="stack">${field('current_password', 'Current password', '', { type: 'password', required: true, attrs: 'autocomplete="current-password" maxlength="256"' })}${field('new_password', 'New password', '', { type: 'password', required: true, attrs: 'minlength="12" maxlength="256" autocomplete="new-password"', help: 'Use at least 12 characters.' })}${field('confirm_password', 'Confirm new password', '', { type: 'password', required: true, attrs: 'minlength="12" maxlength="256" autocomplete="new-password"' })}</div>${actionsFooter}</form>`)}${panel('Appearance', `<div class="setting-row"><div><h3>Light or dark</h3><p>This preference is saved on this device.</p></div>${btn('Switch theme', 'toggle-mode', 'sun', 'btn-small')}</div>`)}<section class="panel danger-zone"><div class="panel-header"><h2>Delete your account</h2></div><div class="panel-body"><p class="muted">Deleting your account removes access and associated account data. Review your export before continuing.</p><div class="button-row form-summary">${btn('Delete my account', 'delete-account', 'trash', 'btn-danger btn-small')}</div></div></section></div></div>`;
  }
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && $('#face-service')) void updateFaceService();
  });
  function robotsSettingsPanel(config) {
    return panel('Web crawling', `
      <form id="robots-settings-form">
        <div class="form-error" role="alert"></div>
        <div class="setting-row">
          <div>
            <h3><label for="ignore-robots">Ignore robots</label></h3>
            <p id="robots-help">Skip robots.txt and the noimageindex rule across all imports, lookups, downloads and the legacy crawler. Access checks and rate limits still apply.</p>
          </div>
          <label class="toggle"><input type="checkbox" role="switch" id="ignore-robots" name="ignore_robots" ${config.ignore_robots === true ? 'checked' : ''} aria-describedby="robots-help robots-status"><span></span></label>
        </div>
        <p class="form-summary">This affects every user’s new requests and jobs. Work already running can finish with the previous setting.</p>
        <p class="form-summary" id="robots-status" role="status" aria-live="polite"></p>
        <div class="form-actions"><button type="submit" class="btn btn-primary" disabled>Save crawl settings</button></div>
      </form>`);
  }
  function attachRobotsSettings() {
    const form = $('#robots-settings-form');
    if (!form || !isAdmin()) return;
    const toggle = form.elements.ignore_robots, save = $('button[type="submit"]', form);
    const statusBox = $('#robots-status', form);
    let saved = toggle.checked;
    function update() {
      save.disabled = toggle.checked === saved;
      statusBox.textContent = saved === null ? 'Save unconfirmed. Try again or reload settings to check.'
        : toggle.checked !== saved ? 'Unsaved change.'
        : saved ? 'Robots rules are ignored.' : 'Robots rules are followed.';
    }
    toggle.addEventListener('change', () => {
      $('.form-error', form).textContent = '';
      update();
    });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!isAdmin() || toggle.disabled || save.disabled) return;
      toggle.disabled = true;
      statusBox.textContent = 'Saving crawl settings…';
      // A dropped response may follow a successful commit. Keep the draft available for retry.
      saved = null;
      await submitForm(form, async () => {
        const result = await api('/admin/settings', { method: 'PATCH', body: { ignore_robots: toggle.checked } });
        if (!form.isConnected) return;
        const confirmed = (result.settings || result).ignore_robots;
        if (typeof confirmed !== 'boolean') throw new Error('The server did not confirm the crawl setting.');
        saved = toggle.checked = state.settings.ignore_robots = confirmed;
        toast('Crawl settings saved.');
      });
      toggle.disabled = false;
      update();
    });
    update();
  }
  function faceServicePanel() {
    return panel('Automatic face checks', `
      <div id="face-service" class="stack-sm">
        <div id="face-status" class="stack-sm">Checking service…</div>
        <div class="button-row">
          ${btn('Pause checks', 'face-toggle', '', 'btn-small', 'hidden')}
          ${btn('Retry failed', 'face-retry', 'refresh', 'btn-small', 'hidden')}
          ${linkbtn('View comparisons', '#/review?section=comparisons', 'review', 'btn-small btn-ghost')}
        </div>
        <details>
          <summary>Which images are checked?</summary>
          <p>In Edit profile, record the adult model’s consent to local face comparison.
          Opt in each image during upload or in Edit details. On the profile, choose
          Enroll reference and select an image with one clear face.</p>
          <p>The service checks other opted-in images against that model’s references.
          Scores are for review. The service never names or assigns people.</p>
        </details>
      </div>`, btn('', 'face-refresh', 'refresh', 'btn-small btn-icon', 'aria-label="Refresh face service"'));
  }
  async function updateFaceService(change) {
    const service = $('#face-service');
    if (!service || !isAdmin() || service.getAttribute('aria-busy') === 'true') return;
    clearTimeout(state.faceTimer);
    const statusBox = $('#face-status', service);
    const toggle = $('[data-action=face-toggle]', service);
    const retry = $('[data-action=face-retry]', service);
    const buttons = [toggle, retry, $('[data-action=face-refresh]')];
    service.setAttribute('aria-busy', 'true');
    buttons.forEach(button => { button.disabled = true; });
    try {
      const info = await api('/face-daemon', change ? { method: 'POST', body: change } : { cache: 'no-store' });
      if (!service.isConnected) return;
      const metrics = [['eligible', 'Eligible'], ['pending', 'Pending'], ['compared', 'Similar'], ['review', 'Needs review'], ['failed', 'Failed']];
      const labels = {idle: 'Running · idle', checking: 'Checking', starting: 'Starting', error: 'Error', stopped: 'Stopped', paused: 'Paused', resuming: 'Resuming'};
      const phase = info.running ? (info.paused ? 'paused' : info.state === 'paused' ? 'resuming' : info.state) : (info.state === 'error' ? 'error' : 'stopped');
      const color = {idle: 'green', checking: 'blue', starting: 'blue', error: 'red', paused: 'yellow'}[phase];
      statusBox.innerHTML = `
        <div class="face-state">${badge(labels[phase] || 'Unknown', color)}
          <span>${info.heartbeat ? 'Last signal ' + esc(time(info.heartbeat)) : 'No signal yet'}</span>
        </div>
        <dl class="face-counts">${metrics.map(([key, label]) =>
          `<div><dt>${label}</dt><dd>${num(info[key])}</dd></div>`).join('')}</dl>
        ${info.last_error ? notice(info.last_error, 'error') : ''}
        ${!info.available ? '<p>Run <code>bash mm.sh menu</code> and choose Face comparison to set up the local engine. Restart the web server afterward.</p>' : ''}
        ${!info.running ? '<p>Start the service from the project folder.</p><code class="face-command">bash mm.sh faces start</code>' : ''}
        ${info.paused ? '<p>Automatic checks are paused. Manual comparisons remain available.</p>' :
          info.running ? `<p>Checks for new images every ${num(info.interval)} seconds while idle.</p>` : ''}`;
      toggle.hidden = !info.running && !info.paused;
      toggle.dataset.paused = String(info.paused);
      toggle.textContent = info.paused ? (info.running ? 'Resume checks' : 'Resume on start') : 'Pause checks';
      retry.hidden = !info.failed;
      if (change) toast(change.retry_failed ? 'Failed images marked for another check.' :
        info.paused ? 'Automatic checks paused.' : info.running ? 'Automatic checks resumed.' : 'Checks will resume on start.');
      if (info.running) state.faceTimer = setTimeout(() => {
        if (service.isConnected && !document.hidden) void updateFaceService();
      }, 20000);
    } catch (error) {
      if (!service.isConnected) return;
      statusBox.innerHTML = notice(`${error.message} Refresh to check the current service status.`, 'error');
      toggle.hidden = retry.hidden = true;
    } finally {
      service.setAttribute('aria-busy', 'false');
      buttons.forEach(button => { button.disabled = false; });
    }
  }
  function adminTabs(active) { return `<nav class="tabs" aria-label="Administration sections">${[['shares', 'Shared URLs', 'link'], ['users', 'People & roles', 'users'], ['reports', 'Moderation', 'flag'], ['audit', 'Activity log', 'activity'], ['settings', 'Settings', 'settings']].map(([route, title, ico]) => `<a class="tab ${active === route ? 'active' : ''}" href="#/admin/${route}">${icon(ico)}${title}</a>`).join('')}</nav>`; }
  async function adminPage(section) {
    if (section === 'users') {
      const result = await api(`/admin/users?${qs({ ...Object.fromEntries(state.params), per_page: 50 })}`);
      return `${pageHeader('People & roles', 'Manage account access and model permissions.', '', 'Administration')}${adminTabs(section)}<section class="panel"><div class="table-wrap"><table><thead><tr><th>Account</th><th>Role</th><th>Status</th><th>Joined</th><th>Actions</th></tr></thead><tbody>${items(result).map(user => `<tr><td><div class="table-user"><span class="avatar">${esc(initials(user.display_name || user.username))}</span><div><strong>${esc(user.username)}</strong>${user.email ? `<div class="subtext">${esc(user.email)}</div>` : ''}</div></div></td><td>${badge(human(user.role), user.role === 'administrator' ? 'violet' : '')}</td><td>${status(user.status || 'active')}</td><td>${date(user.created_at)}</td><td>${btn('Manage', 'edit-user', 'settings', 'btn-small', `data-id="${id(user.id)}" data-name="${esc(user.username)}" data-role="${esc(user.role)}" data-status="${esc(user.status || 'active')}"`)}</td></tr>`).join('')}</tbody></table></div></section>${pagination(result)}<p class="form-summary">Administrators can manage all profiles. Model accounts can manage profiles assigned to them. Users can browse, curate, and interact with content they can access.</p>`;
    }
    if (section === 'reports') {
      const [result, claims] = await Promise.all([api('/admin/reports?per_page=50'), api('/admin/claims').catch(() => ({ items: [] }))]);
      return `${pageHeader('Moderation', 'Review content reports and profile ownership requests.', btn('Refresh', 'reload', 'refresh'), 'Administration')}${adminTabs(section)}<div class="section-header"><h2>Content reports</h2><span class="count-label">${num(result.total ?? items(result).length)} reports</span></div>${items(result).length ? `<div class="stack">${items(result).map(report => `<article class="evidence-card"><div class="evidence-header"><strong>${esc(human(report.target_type))} #${id(report.target_id)}</strong>${status(report.status || 'open')}</div><p class="pre-wrap">${esc(report.reason)}</p>${report.details ? `<p class="pre-wrap muted">${esc(report.details)}</p>` : ''}<div class="evidence-meta">Reported ${esc(time(report.created_at))}</div><div class="button-row">${linkbtn('View content', `#/${({ model: 'models', media: 'media', album: 'albums' })[report.target_type] || 'media'}/${id(report.target_id)}`, 'external', 'btn-small')}${['open', 'reviewing'].includes(report.status || 'open') ? `${btn('Resolve', 'resolve-report', 'check', 'btn-small', `data-id="${id(report.id)}" data-value="resolved"`)}${btn('Dismiss', 'resolve-report', 'close', 'btn-small btn-ghost', `data-id="${id(report.id)}" data-value="dismissed"`)}` : ''}</div>${report.note || report.resolution ? `<p class="muted pre-wrap">${esc(report.note || report.resolution)}</p>` : ''}</article>`).join('')}</div>` : empty('No content reports', 'Reports from your community will appear here.', 'shield', '', true)}<div class="section-header"><h2>Profile ownership claims</h2></div>${items(claims).length ? `<div class="stack">${items(claims).map(claimCard).join('')}</div>` : empty('No ownership requests', 'Model account claims appear here for your review.', 'users', '', true)}`;
    }
    if (section === 'audit') {
      const result = await api(`/admin/audit?${qs({ page: state.params.get('page') || 1, per_page: 50 })}`);
      return `${pageHeader('Activity log', 'An attributed history of changes across your workspace.', btn('Refresh', 'reload', 'refresh'), 'Administration')}${adminTabs(section)}${items(result).length ? `<section class="panel"><div class="table-wrap"><table><thead><tr><th>When</th><th>Account</th><th>Action</th><th>Target</th><th>Details</th></tr></thead><tbody>${items(result).map(entry => `<tr><td>${esc(time(entry.created_at))}</td><td>${esc(entry.username || (entry.actor_id ? `User #${entry.actor_id}` : 'System'))}</td><td>${esc(entry.action)}</td><td>${esc(entry.target_type || '')}${entry.target_id ? ` #${id(entry.target_id)}` : ''}</td><td class="wrap">${esc(entry.details && typeof entry.details === 'object' ? JSON.stringify(entry.details) : entry.details || entry.note || '')}</td></tr>`).join('')}</tbody></table></div></section>${pagination(result)}` : empty('No activity recorded yet', 'Account changes, edits, imports, and review actions appear here.', 'activity')}`;
    }
    if (section === 'settings') {
      const [settings, health] = await Promise.all([api('/admin/settings'), api('/admin/health').catch(error => ({ status: error.message }))]);
      state.settings = settings.settings || settings; const config = state.settings;
      const healthRows = [['Application', health.status || health.application || 'Available'], ['Database', health.database || health.database_backend || 'Connected'], ['Worker', health.worker || health.worker_status || (health.worker_alive != null ? (health.worker_alive ? 'Running' : 'Not running') : 'See worker log')], ['Version', health.version || state.session.version || '1.0.0']];
      return `${pageHeader('Workspace settings', 'Tune the workspace to your team and your collection.', '', 'Administration')}${adminTabs(section)}<div class="columns-2"><div class="stack">${panel('General', `<form id="settings-form"><div class="form-error" role="alert"></div><div class="stack">${field('site_name', 'Workspace name', config.site_name || 'Model Manager', { attrs: 'maxlength="80"', required: true })}${field('theme', 'Accent theme', config.theme || 'violet', { options: [['violet', 'Violet'], ['ocean', 'Ocean'], ['rose', 'Rose']] })}<div class="setting-row"><div><h3>Open registration</h3><p>Allow visitors to create user and model accounts. Administrator roles must be assigned separately.</p></div><label class="toggle"><input type="checkbox" name="registration_open" ${config.registration_open ? 'checked' : ''} aria-label="Allow new account registration"><span></span></label></div></div>${actionsFooter}</form>`)}${robotsSettingsPanel(config)}${panel('Data & backups', '<p class="muted">Use the included backup and restore commands to protect the database and managed media together. Keep credentials and backups outside the public web directory.</p><p class="form-summary">Database configuration and provider credentials are managed on the server.</p>')}</div><div class="stack">${panel('System health', `<div class="health-grid">${healthRows.map(([key, value]) => `<div class="health-card"><h3>${key}</h3><p>${esc(typeof value === 'object' ? JSON.stringify(value) : value)}</p></div>`).join('')}</div>`, btn('', 'reload', 'refresh', 'btn-small btn-icon', 'aria-label="Refresh health"'))}${faceServicePanel()}${panel('Legacy ImageSpider', `<p class="muted">${state.session.legacy_available ? 'The original indexing, search, and processing tools are available to administrators.' : 'Legacy tools are unavailable in this configuration.'}</p>${state.session.legacy_available ? '<div class="button-row form-summary"><a class="btn btn-small" href="/legacy">Open legacy tools</a></div>' : ''}`)}</div></div>`;
    }
    return empty('Choose an administration area', 'Use the tabs to manage people, moderation, activity, and settings.', 'settings', linkbtn('Open settings', '#/admin/settings'));
  }
  async function editModel(modelId = 0, preferredSite = '') {
    const model = modelId ? object(await api(`/models/${modelId}`), 'model') : {};
    const imageSearch = modelId && model.status !== 'archived' && model.consent_status !== 'revoked' && canCreateModel()
      ? `<div class="form-section ddg-editor"><h3>Find model images</h3><p class="field-help" id="ddg-editor-help">Save profile changes before opening image search.</p>${duckduckgoAction(modelId, 'btn-small', 'data-editor="true"')}</div>` : '';
    const content = `<div class="form-section"><h3>The essentials</h3><div class="form-grid">${field('name', 'Display name', model.name || '', { full: true, required: true, attrs: 'maxlength="120"', help: 'Use a documented public name or an internal working label.' })}<section id="profile-lookup" class="full" aria-label="Look up profile details" hidden></section>${field('bio', 'Bio', model.bio || '', { type: 'textarea', full: true, rows: 4, attrs: 'maxlength="10000"' })}${field('tags', 'Tags', csv(model.tags), { placeholder: 'portrait, fashion, studio', help: 'Separate tags with commas.' })}${field('categories', 'Categories', csv(model.categories), { placeholder: 'Editorial, Lifestyle', help: 'Separate categories with commas.' })}</div></div><div class="form-section"><h3>Profile details</h3><div class="form-grid">${field('height_cm', 'Height (cm)', model.height_cm ?? '', { type: 'number', attrs: 'min="50" max="300" step="0.1"' })}${field('weight_kg', 'Weight (kg)', model.weight_kg ?? '', { type: 'number', attrs: 'min="20" max="300" step="0.1"' })}${field('measurements', 'Measurements', model.measurements || '', { attrs: 'maxlength="120"', help: 'Record the source-provided value and units.' })}${field('appearance', 'Appearance', model.appearance || '', { attrs: 'maxlength="500"' })}${field('likes', 'Likes', model.likes || '', { type: 'textarea', rows: 2, attrs: 'maxlength="2000"' })}${field('dislikes', 'Dislikes', model.dislikes || '', { type: 'textarea', rows: 2, attrs: 'maxlength="2000"' })}${field('links', 'Profile links', (model.links || []).map(link => `${link.label || 'Website'} | ${link.url}`).join('\n'), { type: 'textarea', full: true, rows: 3, placeholder: 'Website | https://example.com\nInstagram | https://instagram.com/profile', help: 'One link per line: label | https://address' })}${field('avatar_media_id', 'Profile photo media ID', model.avatar_media_id || '', { type: 'number', attrs: 'min="1"', help: 'Use an image assigned to this model. The ID appears on its media page.' })}${isAdmin() ? field('owner_id', 'Owner account ID', model.owner_id || state.user.id, { type: 'number', attrs: 'min="1"', help: 'Administrators can assign management to a model account.' }) : ''}</div></div><div class="form-section"><h3>Consent & publication</h3><div class="form-grid">${field('status', 'Profile status', model.status || 'draft', { options: ['draft', 'published', 'unassigned'] })}${field('visibility', 'Visibility', model.visibility || 'private', { options: ['private', 'public'] })}${field('consent_status', 'Consent status', model.consent_status || 'unconfirmed', { options: [['unconfirmed', 'Not yet confirmed'], ['granted', 'Consent granted'], ['revoked', 'Consent revoked']], full: true })}${field('consent_note', 'Consent record', model.consent_note || '', { type: 'textarea', full: true, rows: 3, attrs: 'maxlength="2000"', help: 'Record the permission basis and where supporting documentation is held.' })}<div class="full">${check('adult_confirmed', 'I have documented confirmation that this model is an adult.', model.adult_confirmed)}</div><div class="full">${check('biometric_consent', 'The model has explicitly consented to enrollment and local face comparisons, including automatic checks of opted-in images.', model.biometric_consent)}</div></div></div>`;
    openDialog(modelId ? 'Edit model profile' : 'Create a model profile', dialogForm(content + imageSearch, modelId ? 'Save profile' : 'Create model'), async data => {
      const links = String(data.get('links') || '').split('\n').map(line => line.trim()).filter(Boolean).map(line => { const [label, ...rest] = line.split('|'); const url = safeURL(rest.length ? rest.join('|').trim() : label.trim()); if (!url) throw new Error(`Enter a valid HTTPS or HTTP URL for: ${label}`); return { label: rest.length ? label.trim() : 'Website', url }; });
      const payload = { name: data.get('name'), bio: data.get('bio'), tags: csvArray(data.get('tags')), categories: csvArray(data.get('categories')), height_cm: nullableNumber(data.get('height_cm')), weight_kg: nullableNumber(data.get('weight_kg')), measurements: data.get('measurements'), appearance: data.get('appearance'), likes: data.get('likes'), dislikes: data.get('dislikes'), links, avatar_media_id: nullableNumber(data.get('avatar_media_id')), status: data.get('status'), visibility: data.get('visibility'), consent_status: data.get('consent_status'), consent_note: data.get('consent_note'), adult_confirmed: data.has('adult_confirmed'), biometric_consent: data.has('biometric_consent') };
      if (isAdmin() && data.get('owner_id')) payload.owner_id = Number(data.get('owner_id'));
      payload.profile_sources = selectedSources();
      const result = await api(modelId ? `/models/${modelId}` : '/models', { method: modelId ? 'PATCH' : 'POST', body: payload }); closeDialog(); toast(modelId ? 'Model profile updated.' : 'Model profile created.'); navigate(`models/${id(object(result, 'model').id || modelId)}`);
    }, true);
    const selectedSources = window.attachProfileLookup($('#dialog-form'), {api, esc, external, icon, preferredSite});
    if (imageSearch) {
      const form = $('#dialog-form'), initial = JSON.stringify([...new FormData(form)]);
      form.ddgCleanDraft = () => JSON.stringify([...new FormData(form)]) === initial && !selectedSources().length;
      const updateSearch = () => {
        const clean = form.ddgCleanDraft();
        $('[data-action="duckduckgo-images"]', form).disabled = !clean;
        $('#ddg-editor-help', form).textContent = clean
          ? 'Configure keywords and start an image search using this model’s saved name.'
          : 'Save these profile changes first. Then open DuckDuckGo images from the model profile.';
      };
      form.addEventListener('input', updateSearch);
      form.addEventListener('change', updateSearch);
      updateSearch();
    }
  }
  async function uploadDialog(modelId = '', platform = '') {
    const options = await modelOptions(modelId, 'Unassigned', true);
    const canPickFolder = 'webkitdirectory' in document.createElement('input');
    const hint = 'Choose or drop images and videos.' + (canPickFolder ? ' Folders include subfolders.' : '');
    const picker = `
      <fieldset id="upload-fields">
        <div class="upload-zone" id="upload-zone">
          <div class="upload-buttons">
            <button type="button" class="btn" id="choose-files" autofocus>${icon('upload')}Choose files</button>
            <input hidden type="file" name="files" id="upload-files" accept="image/jpeg,image/png,image/webp,image/gif,image/avif,image/bmp,image/tiff,video/mp4,video/webm,video/quicktime,.m4v" multiple>
            ${canPickFolder ? `<button type="button" class="btn" id="choose-folder">${icon('folder')}Choose folder</button>
              <input hidden type="file" id="upload-folder" webkitdirectory multiple>` : ''}
          </div>
          <span id="upload-hint">${hint}</span>
        </div>
        <div id="selected-files" class="selected-files" hidden>
          <div class="upload-tools">
            <label class="check-field"><input type="checkbox" id="upload-all" aria-controls="upload-list"><strong>Select all</strong></label>
            <button type="button" class="text-button" id="upload-clear">Clear selection</button>
          </div>
          <div id="upload-count" role="status" aria-atomic="true"></div>
          <div id="upload-list" role="group" aria-label="Files to upload"></div>
          <div id="upload-pages" hidden>
            <button type="button" class="btn btn-small" id="upload-prev">Previous</button>
            <span id="upload-range"></span>
            <button type="button" class="btn btn-small" id="upload-next">Next</button>
          </div>
        </div>
        <div class="form-grid form-summary">
          ${field('title', 'Title', '', { full: true, attrs: 'maxlength="255"', placeholder: 'Use filename' })}
          ${field('model_id', 'Model', modelId, { full: true, options })}
          <div class="full">${check('skip_existing', 'Skip matching files already saved for this model or destination.')}</div>
          <div class="full">${check('rights_confirmed', 'I have permission to upload and store these files.', false, true)}</div>
          <div id="upload-consent" class="full" hidden>
            ${check('biometric_consent', 'The selected model explicitly consented to local face comparison for every selected image, including automatic checks.')}
          </div>
        </div>
      </fieldset>
      <div id="upload-status" role="status"></div>
      <button type="button" class="text-button" id="upload-pause" hidden>Pause upload</button>
      <div id="upload-results" hidden>
        <details><summary></summary><ol></ol></details>
        <button type="button" class="text-button" id="upload-report">Download file report (.txt)</button>
      </div>`;
    openDialog('Upload media', dialogForm(picker, 'Upload media'), upload, false,
      platform ? sourceLabel(platform) + ' · New media stays private.' : '');
    const form = $('#dialog-form'), fields = $('#upload-fields', form);
    const selection = $('#selected-files', form), list = $('#upload-list', form);
    const all = $('#upload-all', form), clear = $('#upload-clear', form);
    const submit = $('button[type="submit"]', form), progress = $('#upload-status', form);
    const title = form.elements.title, permission = form.elements.rights_confirmed;
    const results = $('#upload-results', form), pauseButton = $('#upload-pause', form);
    const viewMedia = document.createElement('button');
    viewMedia.type = 'button';
    viewMedia.className = 'btn btn-primary';
    viewMedia.textContent = 'View media';
    viewMedia.id = 'upload-view';
    viewMedia.hidden = true;
    submit.after(viewMedia);
    let saved = 0, existing = 0, skipped = 0, notes = [];
    let pausing = false, running = false, lastTarget = '';
    pauseButton.addEventListener('click', () => {
      pausing = true;
      pauseButton.disabled = true;
      progress.textContent = 'Pausing after the current request…';
    });
    function finish() {
      closeDialog();
      navigate('media', lastTarget ? { model_id: lastTarget } : {});
    }
    viewMedia.addEventListener('click', finish);

    // Keep the dialog small on phones. The complete report is generated on
    // the device only on request, with file paths rendered as plain text.
    function renderReport() {
      results.hidden = !notes.length;
      $('summary', results).textContent = notes.length > 50
        ? `First 50 of ${num(notes.length)} file details` : `File details (${num(notes.length)})`;
      // Put files that need attention ahead of matches from a previous run.
      notes.sort((a, b) => Number(b.startsWith('Skipped')) - Number(a.startsWith('Skipped')));
      const items = notes.slice(0, 50).map(note => {
        const li = document.createElement('li');
        li.textContent = note;
        return li;
      });
      $('ol', results).replaceChildren(...items);
    }
    function totals() {
      return `${num(saved)} uploaded · ${num(existing)} already saved · ${num(skipped)} skipped`;
    }
    $('#upload-report', form).addEventListener('click', () => {
      const url = URL.createObjectURL(new Blob([totals(), '\n\n', notes.join('\n')], { type: 'text/plain;charset=utf-8' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'model-manager-upload.txt';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    });
    const consent = form.elements.biometric_consent;
    const profiles = state.models.filter(faceConsent);
    form.elements.model_id.addEventListener('change', () => { consent.checked = false; syncSelection(); });
    title.addEventListener('input', () => {
      const entry = entries.find(item => item.checked);
      if (entry) entry.title = title.value;
    });
    const pageSize = 100;
    let entries = [], start = 0;

    function syncSelection() {
      const selected = entries.filter(entry => entry.checked);
      const count = selected.length;
      const canOptIn = count > 0 && profiles.some(model => model.id === id(form.elements.model_id.value))
        && selected.every(({file}) => file.type ? file.type.startsWith('image/') : /\.(jpe?g|png|webp|gif|avif|bmp|tiff?)$/i.test(file.name));
      $('#upload-consent', form).hidden = consent.disabled = !canOptIn;
      if (!canOptIn) consent.checked = false;
      all.checked = count > 0 && count === entries.length;
      all.indeterminate = count > 0 && count < entries.length;
      clear.disabled = submit.disabled = !count;
      submit.dataset.noSelection = String(!count);
      viewMedia.hidden = count > 0 || !notes.length;
      submit.hidden = !viewMedia.hidden;
      title.disabled = count !== 1;
      title.closest('.field').hidden = title.disabled;
      title.value = count === 1 ? selected[0].title || '' : '';
      $('#upload-count', form).textContent = `${num(count)} of ${num(entries.length)} selected · ${bytes(selected.reduce((size, entry) => size + entry.file.size, 0))}`;
    }

    // Bound the number of controls even when a phone folder contains thousands of files.
    function showPage(offset) {
      start = offset;
      const end = Math.min(entries.length, start + pageSize);
      selection.hidden = !entries.length;
      list.innerHTML = entries.slice(start, end).map(({ file, checked }, index) => `
        <label class="check-field upload-item">
          <input type="checkbox" data-index="${start + index}" ${checked ? 'checked' : ''}>
          <bdi>${esc(file.webkitRelativePath || file.name)}</bdi><small>${bytes(file.size)}</small>
        </label>`).join('');
      list.scrollTop = 0;
      $('#upload-pages', form).hidden = entries.length <= pageSize;
      $('#upload-prev', form).disabled = !start;
      $('#upload-next', form).disabled = end === entries.length;
      $('#upload-range', form).textContent = `${num(start + 1)}–${num(end)}`;
      syncSelection();
    }

    function setAll(checked) {
      consent.checked = false;
      entries.forEach(entry => { entry.checked = checked; });
      $$('input', list).forEach(input => { input.checked = checked; });
      syncSelection();
    }
    all.addEventListener('change', () => setAll(all.checked));
    clear.addEventListener('click', () => setAll(false));
    list.addEventListener('change', event => {
      consent.checked = false;
      entries[event.target.dataset.index].checked = event.target.checked;
      syncSelection();
    });
    $('#upload-prev', form).addEventListener('click', () => showPage(start - pageSize));
    $('#upload-next', form).addEventListener('click', () => showPage(start + pageSize));

    function choose(input, folder) {
      if (fields.disabled) return;
      const files = Array.from(input.files);
      const media = folder ? files.filter(file => /\.(jpe?g|png|webp|gif|avif|bmp|tiff?|mp4|m4v|mov|webm)$/i.test(file.name)) : files;
      entries = media.map(file => ({ file, checked: true }));
      form.elements.skip_existing.checked = folder || entries.length > 1;
      saved = existing = skipped = 0;
      notes = [];
      renderReport();
      $('details', results).open = false;
      submit.hidden = false;
      viewMedia.hidden = true;
      consent.checked = permission.checked = false;
      $('.form-error', form).textContent = '';
      $('#upload-hint', form).textContent = entries.length
        ? 'Choosing again replaces this list.' + (folder ? ' Subfolders included.' : '')
        : hint;
      const excluded = files.length - media.length;
      progress.textContent = excluded ? `Skipped ${num(excluded)} unsupported file${excluded === 1 ? '' : 's'} in this folder.` : '';
      showPage(0);
    }
    const files = $('#upload-files', form), folder = $('#upload-folder', form);
    // Leave the native selection intact throughout a batch. Clear the picker
    // only when reopening it, so selecting the same files fires change.
    const pick = input => { input.value = ''; input.click(); };
    $('#choose-files', form).addEventListener('click', () => pick(files));
    files.addEventListener('change', () => choose(files, false));
    if (folder) {
      $('#choose-folder', form).addEventListener('click', () => pick(folder));
      folder.addEventListener('change', () => choose(folder, true));
    }
    syncSelection();

    // Keep the same ID across retries, including when the original POST committed
    // but the browser never received the response. A fresh selection gets new IDs.
    const active = () => form.isConnected && $('#dialog').open;
    async function timedRequest(path, options, timeout) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeout);
      try {
        return await api(path, { ...options, signal: controller.signal });
      } finally {
        clearTimeout(timer);
      }
    }

    function retryDelay(value) {
      const raw = String(value ?? '').trim();
      if (!raw) return 0;
      const seconds = /^\d+$/.test(raw) ? Number(raw)
        : Math.ceil((Date.parse(raw) - Date.now()) / 1000);
      return Number.isFinite(seconds) && seconds >= 0 && seconds <= 3600
        ? Math.max(1, seconds) : 0;
    }

    async function waitForLimit(seconds, file) {
      const until = Date.now() + seconds * 1000;
      while (active() && !pausing) {
        const left = Math.ceil((until - Date.now()) / 1000);
        if (left <= 0) return true;
        const clock = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
        progress.textContent = `Upload limit reached. Resuming in ${clock} · ${file.name}`;
        await new Promise(resolve => setTimeout(resolve, Math.min(1000, until - Date.now())));
      }
      return false;
    }

    async function sendFile(entry, target, name, optedIn, skipExisting) {
      const { file } = entry;
      if (!file.size) throw Object.assign(new Error('This file is empty.'), { status: 422 });
      if (file.size > 64 * 1024 * 1024) {
        throw Object.assign(new Error('File exceeds the 64 MiB upload limit.'), { status: 413 });
      }
      // Many web downloads have an image suffix but contain an error page.
      // Only skip clear signatures. A tiny valid image still reaches the decoder.
      let prefix = '';
      try { prefix = (await file.slice(0, 512).text()).trimStart(); }
      catch { /* A failed peek may still work with a file-backed form post. */ }
      if (/^(?:<!doctype\s+html\b|<(?:html|head|body)\b)/i.test(prefix)) {
        throw Object.assign(new Error('HTML page. Download the original image file.'), { status: 415 });
      }
      if (/^(?:\{\s*"[^"]+"\s*:|access denied\b|forbidden\b|404 not found\b)/i.test(prefix)) {
        throw Object.assign(new Error('Text response. Download the original media file.'), { status: 415 });
      }
      if (!active() || pausing) return null;
      entry.uploadId ||= Array.from(crypto.getRandomValues(new Uint8Array(16)),
        value => value.toString(16).padStart(2, '0')).join('');
      let waited = false;
      const post = async source => {
        const body = new FormData();
        body.append('file', source, file.name);
        if (platform) body.append('source_platform', platform);
        body.append('title', name);
        body.append('rights_confirmed', '1');
        if (optedIn) body.append('biometric_consent', '1');
        if (target) body.append('model_id', target);
        if (skipExisting) body.append('skip_existing', '1');
        while (active() && !pausing) {
          try {
            const result = await timedRequest('/media/upload', {
              method: 'POST', body, headers: { 'X-Upload-ID': entry.uploadId }
            }, 180000);
            if (!Number.isSafeInteger(result?.id) || result.id < 1) {
              throw new Error('The server did not confirm the upload. Check your media library.');
            }
            return result;
          } catch (error) {
            // No blind polling. Retry the same request once after a known reset.
            const delay = error.status === 429 && retryDelay(error.retryAfter);
            if (waited || !delay) throw error;
            waited = true;
            if (!await waitForLimit(delay, file)) return null;
            progress.textContent = `Resuming · ${file.name}`;
          }
        }
        return null;
      };

      try {
        return await post(file);
      } catch (error) {
        if (!error.transport || !active()) throw error;
      }

      // A rejected fetch also occurs when a browser can no longer read a
      // selected file. Test the same origin before diagnosing a server outage.
      progress.textContent = 'Checking the connection to Model Manager…';
      let health;
      try {
        health = await timedRequest('/health', { cache: 'no-store' }, 5000);
      } catch (error) {
        if (error.status) throw new Error(`Health check failed (HTTP ${error.status}). Check the server in Termux.`);
        throw new Error(`No reply from ${location.host}. Check Termux and restart Model Manager on the same port if it stopped.`);
      }
      if (health?.status !== 'ok' || health.upload_retries !== true) {
        throw new Error('This server cannot confirm a safe retry. Check your media library before resending.');
      }
      if (!active() || pausing) return;

      // Rebuild small files in memory once to avoid reusing a failing picker
      // handle. Keep large transfers file-backed to limit phone memory use.
      let source = file;
      try {
        if (file.size <= 8 * 1024 * 1024) {
          source = new Blob([await file.arrayBuffer()], { type: file.type });
          if (source.size !== file.size) throw new Error();
        } else {
          await file.slice(0, 1).arrayBuffer();
        }
      } catch {
        throw new Error('Model Manager is online. The browser cannot read this file. Check your media library, then choose the missing files again from local storage.');
      }
      if (!active()) return;
      progress.textContent = `Retrying once · ${file.name}`;
      try {
        return await post(source);
      } catch (error) {
        if (!error.transport) throw error;
        throw new Error('The server answered the health check, but the transfer failed twice. Check Termux and try this file alone.');
      }
    }

    async function upload(data) {
      if (running) return;
      const batch = entries.filter(entry => entry.checked);
      if (!batch.length) throw new Error('Select at least one file.');
      if (!data.has('rights_confirmed')) throw new Error('Confirm permission before uploading.');
      lastTarget = data.get('model_id');
      let pause = '', retry = '';
      pausing = false;
      running = fields.disabled = true;
      pauseButton.disabled = false;
      results.hidden = true;
      pauseButton.hidden = false;
      try {
        for (const [index, entry] of batch.entries()) {
          if (!active()) return;
          if (pausing) break;
          const file = entry.file;
          const path = (file.webkitRelativePath || file.name).replace(/[\r\n\t]/g, ' ');
          progress.textContent = `Uploading ${index + 1} of ${batch.length} · ${file.name}`;
          try {
            const result = await sendFile(entry, lastTarget, batch.length === 1 && data.get('title') || file.name,
              data.has('biometric_consent'), data.has('skip_existing'));
            if (!active()) return;
            if (!result) break;
            if (result.already_saved) {
              existing++;
              notes.push(`Already saved (#${result.id}) · ${path}`);
            } else saved++;
            entry.done = true;
          } catch (error) {
            // Removed entries never get selected again by "Select all". A
            // network, account or server problem preserves the pending queue.
            if ([413, 415, 422].includes(error.status)) {
              skipped++;
              entry.done = true;
              notes.push(`Skipped · ${path} — ${error.message}`);
            } else if ([400, 409].includes(error.status)) {
              retry ||= `${path}: ${error.message}`;
            } else {
              pause = `Upload paused. ${path}: ${error.message}`;
              break;
            }
          }
        }
      } finally {
        running = fields.disabled = false;
        pauseButton.hidden = true;
      }
      if (!active()) return;
      entries = entries.filter(entry => !entry.done);
      const pending = entries.filter(entry => entry.checked).length;
      if (pending || notes.length) {
        showPage(0);
        renderReport();
        progress.textContent = totals() + (pending
          ? `. ${num(pending)} still selected. Tap Upload media to resume.`
          : '.');
        if (pending) {
          if (pause || retry) throw new Error([pause, retry].filter(Boolean).join('\n'));
          return;
        }
        // A completed batch with rejected files gets a visible report instead
        // of an enabled retry button with no files behind it.
        if (!entries.length) {
          fields.hidden = true;
          $('.form-actions [data-action="close-dialog"]', form).textContent = 'Close';
        }
        progress.scrollIntoView({ block: 'nearest' });
        return;
      }
      toast(`${saved} ${saved === 1 ? 'file' : 'files'} uploaded.`);
      finish();
    }
  }
  function photoSourcesSection(media) {
    if (media.kind !== 'image') return '';
    return `<section id="photo-source-panel" class="photo-source-panel" aria-labelledby="photo-source-heading">
      <div class="photo-source-heading"><h3 id="photo-source-heading">Image sources &amp; copies</h3><p>Exact copies in your collection and details from the saved source page.</p></div>
      <div class="button-row photo-source-actions"><button type="button" class="btn" id="photo-source-find">${icon('search')}<span>Find image sources</span></button><button type="button" class="btn" id="photo-source-refresh" hidden>${icon('refresh')}<span>Load source page info</span></button></div>
      <p class="photo-source-hint">Loading page info reads the saved source URL. The image is not uploaded.</p>
      <p id="photo-source-status" class="photo-source-status" role="status" aria-live="polite" aria-atomic="true"></p>
      <p id="photo-source-error" class="photo-source-error" role="alert" hidden></p>
      <div id="photo-source-results" class="photo-source-results" aria-busy="false"></div>
    </section>`;
  }
  function photoSourceRow(media, sourceInfo, selected = false) {
    const thumbnail = localURL(media.thumbnail_url);
    const preview = thumbnail ? `<img src="${esc(thumbnail)}" alt="${esc(media.title || 'Photo preview')}" loading="lazy">` : `<span class="photo-source-placeholder">${icon('image')}<span>No preview</span></span>`;
    const mediaId = id(media.id), title = media.title || `Photo ${mediaId || ''}`;
    const term = (label, value) => `<div><dt>${esc(label)}</dt><dd>${value || '—'}</dd></div>`;
    const textTerm = (label, value) => term(label, esc(value));
    const linkTerm = (label, value) => term(label, external(value, value));
    const dimensions = Number(media.width) > 0 && Number(media.height) > 0 ? `${num(media.width)} × ${num(media.height)} px` : '';
    const thumbnailHTML = mediaId ? `<a class="photo-source-preview" href="/#/media/${mediaId}" target="_blank" rel="noopener noreferrer" aria-label="${esc(`Open ${title} in a new tab`)}">${preview}</a>` : `<div class="photo-source-preview">${preview}</div>`;
    let pageDetails = '';
    if (selected && sourceInfo) {
      pageDetails = `<div class="photo-source-page"><h5>Saved source page details</h5><dl class="photo-source-info">
        ${textTerm('Page title', sourceInfo.title)}${textTerm('Publisher', sourceInfo.publisher)}${textTerm('Description', sourceInfo.description)}${textTerm('Page published', sourceInfo.publication_date)}
        ${linkTerm('Canonical page', sourceInfo.canonical_url)}${sourceInfo.final_url && sourceInfo.final_url !== media.source_url ? linkTerm('Final source URL', sourceInfo.final_url) : ''}${sourceInfo.license_url ? linkTerm('Page license link', sourceInfo.license_url) : ''}
        ${textTerm('Content type', sourceInfo.content_type)}${textTerm('Page checked', time(sourceInfo.fetched_at))}
      </dl>${sourceInfo.note ? `<p class="photo-source-hint">${esc(sourceInfo.note)}</p>` : ''}</div>`;
    } else if (selected) {
      pageDetails = '<p class="photo-source-hint">No source page details have been loaded.</p>';
    }
    return `<article class="photo-source-row${selected ? ' photo-source-selected' : ''}" data-source-media="${mediaId}">
      ${thumbnailHTML}<div class="photo-source-details"><h4>${esc(title)}</h4><p class="photo-source-type">${selected ? 'Selected photo' : 'Exact file copy in your collection'}</p>
      <dl class="photo-source-info">${linkTerm('Saved source URL', media.source_url)}${textTerm('Source', media.source_platform ? human(media.source_platform) : '')}${textTerm('Dimensions', dimensions)}${textTerm('File type', media.mime)}${textTerm('File size', media.size_bytes == null ? '' : bytes(media.size_bytes))}${textTerm('Added', date(media.created_at))}</dl>${pageDetails}</div>
    </article>`;
  }
  function attachPhotoSources(media, form) {
    const panel = $('#photo-source-panel', form);
    if (!panel) return;
    const dialog = $('#dialog'), find = $('#photo-source-find', panel), refresh = $('#photo-source-refresh', panel);
    const status = $('#photo-source-status', panel), errorBox = $('#photo-source-error', panel), results = $('#photo-source-results', panel);
    const controller = new AbortController();
    let busy = false, current = null;
    const alive = () => panel.isConnected && $('#photo-source-panel') === panel && dialog.open;
    dialog.addEventListener('close', () => controller.abort(), { once: true });
    const render = data => {
      current = data;
      const copies = Array.isArray(data.items) ? data.items.filter(item => item.exact_copy === true) : [];
      results.innerHTML = `${data.notice ? `<p class="photo-source-notice">${esc(data.notice)}</p>` : ''}${photoSourceRow(data.query || media, data.source_info, true)}<h4 class="photo-source-copies-heading">Exact copies in your collection <span>(${data.truncated ? 'first ' : ''}${num(copies.length)})</span></h4>${data.truncated ? `<p class="photo-source-limit photo-source-hint">Only the first ${num(copies.length)} exact copies are shown. More matching items are in your collection.</p>` : ''}${copies.length ? `<div class="photo-source-copies">${copies.map(item => photoSourceRow(item)).join('')}</div>` : '<p class="photo-source-empty">No other exact copies were found in the indexed media you can access.</p>'}`;
      refresh.hidden = !data.can_refresh;
      $('span', find).textContent = 'Check again';
      $('span', refresh).textContent = data.source_info ? 'Refresh source page info' : 'Load source page info';
      return copies.length;
    };
    const lookup = async (fetchPage = false) => {
      if (busy || !alive() || (fetchPage && !current?.can_refresh)) return;
      busy = true; find.disabled = refresh.disabled = true;
      results.setAttribute('aria-busy', 'true');
      errorBox.hidden = true; errorBox.textContent = '';
      status.textContent = fetchPage ? 'Loading saved source page details…' : 'Checking your collection for exact copies…';
      try {
        const data = await api(`/media/${id(media.id)}/source-lookup${fetchPage ? '/refresh' : ''}`, fetchPage ? { method: 'POST', body: {}, signal: controller.signal } : { signal: controller.signal });
        if (!alive()) return;
        const count = render(data);
        status.textContent = `${fetchPage ? 'Source page details loaded. ' : ''}${data.truncated ? `Showing the first ${num(count)} exact copies.` : count === 1 ? '1 exact copy found.' : `${num(count)} exact copies found.`}`;
      } catch (error) {
        if (!alive()) return;
        status.textContent = '';
        errorBox.textContent = `${fetchPage ? 'Could not load the source page' : 'Could not check image sources'}: ${error.message}`;
        errorBox.hidden = false;
        $('span', fetchPage ? refresh : find).textContent = fetchPage ? 'Retry source page info' : 'Retry image sources';
      } finally {
        busy = false;
        if (alive()) { find.disabled = refresh.disabled = false; results.setAttribute('aria-busy', 'false'); }
      }
    };
    find.addEventListener('click', () => lookup());
    refresh.addEventListener('click', () => lookup(true));
  }
  async function editMedia(mediaId) {
    const media = object(await api(`/media/${mediaId}`), 'media'); const options = await modelOptions(media.model_id);
    openDialog('Edit media details', dialogForm(`<div class="form-grid">${field('title', 'Title', media.title || '', { full: true, required: true, attrs: 'maxlength="255"' })}${field('description', 'Description', media.description || '', { type: 'textarea', full: true, attrs: 'maxlength="5000"' })}${field('model_id', 'Model', media.model_id || '', { options })}${field('visibility', 'Visibility', media.visibility || 'private', { options: ['private', 'public'] })}${field('tags', 'Tags', csv(media.tags), { help: 'Separate tags with commas.' })}${field('category', 'Category', media.category || '', { attrs: 'maxlength="100"' })}<div class="full" id="edit-consent">${check('biometric_consent', 'The selected model explicitly consented to local face comparison for this image, including automatic checks.', media.biometric_consent)}</div></div><p class="form-summary">Public media and face comparison remain subject to the model’s recorded permissions.</p>${photoSourcesSection(media)}`), async data => { await api(`/media/${mediaId}`, { method: 'PATCH', body: { title: data.get('title'), description: data.get('description'), model_id: nullableNumber(data.get('model_id')), visibility: data.get('visibility'), tags: csvArray(data.get('tags')), category: data.get('category'), biometric_consent: data.has('biometric_consent') } }); closeDialog(); toast('Media details updated.'); renderRoute(); }, media.kind === 'image');
    const form = $('#dialog-form'), optIn = form.elements.biometric_consent, models = state.models;
    const refreshConsent = () => {
      const model = models.find(item => item.id === id(form.elements.model_id.value));
      optIn.disabled = $('#edit-consent', form).hidden = !optIn.checked &&
        !(media.kind === 'image' && media.rights_confirmed && media.file_url && faceConsent(model));
    };
    form.elements.model_id.addEventListener('change', () => { optIn.checked = false; refreshConsent(); });
    refreshConsent();
    attachPhotoSources(media, form);
  }
  async function assignMedia(mediaId) {
    const media = object(await api(`/media/${mediaId}`), 'media'); const options = await modelOptions(media.model_id);
    openDialog('Assign a model', dialogForm(`${field('model_id', 'Model profile', media.model_id || '', { options, help: 'Choose a model you manage, or leave this media unassigned.' })}<p class="form-summary">Assign only when you have source evidence and permission. Visual resemblance alone does not establish identity.</p>`, 'Save assignment'), async data => { await api(`/media/${mediaId}`, { method: 'PATCH', body: { model_id: nullableNumber(data.get('model_id')) } }); closeDialog(); toast('Model assignment updated.'); renderRoute(); });
  }
  async function editAlbum(albumId = 0, modelId = '') {
    const album = albumId ? object(await api(`/albums/${albumId}`), 'album') : {}; const options = await modelOptions(album.model_id || modelId, 'No model');
    openDialog(albumId ? 'Edit album' : 'Create an album', dialogForm(`<div class="form-grid">${field('title', 'Album title', album.title || '', { full: true, required: true, attrs: 'maxlength="200"' })}${field('description', 'Description', album.description || '', { type: 'textarea', full: true, attrs: 'maxlength="5000"' })}${field('model_id', 'Model', album.model_id || modelId, { options })}${field('visibility', 'Visibility', album.visibility || 'private', { options: ['private', 'public'] })}</div><p class="form-summary">Making an album public does not override individual media permissions.</p>`, albumId ? 'Save album' : 'Create album'), async data => { const result = await api(albumId ? `/albums/${albumId}` : '/albums', { method: albumId ? 'PATCH' : 'POST', body: { title: data.get('title'), description: data.get('description'), model_id: nullableNumber(data.get('model_id')), visibility: data.get('visibility') } }); closeDialog(); toast(albumId ? 'Album updated.' : 'Album created.'); navigate(`albums/${id(object(result, 'album').id || albumId)}`); });
  }
  async function addAlbumItems(albumId) {
    const [albumData, mediaData] = await Promise.all([api(`/albums/${albumId}`), api('/media?per_page=100')]);
    const existing = new Set((albumData.media || []).map(item => item.id)); const available = items(mediaData).filter(item => editable(item) && !existing.has(item.id)); state.selection.clear();
    openDialog('Add media to album', dialogForm(`${available.length ? `<div class="media-grid dialog-media-grid">${available.map(item => mediaCard(item, true)).join('')}</div><p class="form-summary">Showing up to 100 accessible recent items. Select the media to add.</p>` : empty('No media available', 'Upload media first, or all accessible media is already in this album.', 'image', '', true)}<p id="selection-count" class="form-summary">0 selected</p>`, 'Add selected media'), async () => { if (!state.selection.size) throw new Error('Select at least one media item.'); await api(`/albums/${albumId}/items`, { method: 'POST', body: { media_ids: [...state.selection] } }); closeDialog(); toast('Media added to album.'); renderRoute(); }, true);
  }
  async function addMediaAlbum(mediaId) {
    const result = await api('/albums?per_page=100'); const albums = items(result).filter(editable);
    if (!albums.length) { openDialog('Create an album first', `${empty('No albums available', 'Create an album, then add this media to it.', 'folder', '', true)}<div class="form-actions">${btn('Close', 'close-dialog')}${btn('Create album', 'new-album', 'plus', 'btn-primary')}</div>`); return; }
    openDialog('Add to an album', dialogForm(field('album_id', 'Album', albums[0].id, { options: albums.map(album => [album.id, album.title]), required: true }), 'Add media'), async data => { await api(`/albums/${id(data.get('album_id'))}/items`, { method: 'POST', body: { media_ids: [mediaId] } }); closeDialog(); toast('Media added to album.'); });
  }
  async function addEvidence(modelId) {
    openDialog('Add profile evidence', dialogForm(`<div class="form-grid">${field('field', 'Profile field', 'name', { options: ['name', 'bio', 'height_cm', 'weight_kg', 'measurements', 'appearance', 'likes', 'dislikes', 'links'], full: true })}${field('value', 'Reported value', '', { type: 'textarea', full: true, required: true, attrs: 'maxlength="2000"' })}${field('source_url', 'Source URL', '', { type: 'url', full: true, placeholder: 'https://example.com/profile', attrs: 'maxlength="2048"' })}${field('note', 'Review note', '', { type: 'textarea', full: true, rows: 2, attrs: 'maxlength="2000"' })}</div><p class="form-summary">Evidence starts pending. Approving a source does not infer or verify an identity from an image.</p>`, 'Add evidence'), async data => { await api(`/models/${modelId}/evidence`, { method: 'POST', body: Object.fromEntries(data) }); closeDialog(); toast('Evidence added for review.'); renderRoute(); });
  }
  function claimModel(modelId) {
    openDialog('Claim this profile', dialogForm(`${field('evidence', 'Ownership evidence', '', { required: true, type: 'textarea', rows: 5, attrs: 'minlength="20" maxlength="4000"', help: 'Explain how an administrator can verify that you own or are authorized to manage this profile. Do not include passwords or identity-document numbers.' })}<p class="form-summary">An administrator must approve this request before management access changes.</p>`, 'Submit claim'), async data => { await api(`/models/${modelId}/claims`, { method: 'POST', body: { evidence: data.get('evidence') } }); closeDialog(); toast('Your claim has been submitted for review.'); });
  }
  function confirmDelete(type, targetId) {
    const wording = { model: 'Delete this model profile? Media is managed separately. This action cannot be undone from the interface.', media: 'Delete this media item from the managed library? This action cannot be undone from the interface.', album: 'Delete this album? The media files themselves are kept in your library.' };
    const route = { model: 'models', media: 'media', album: 'albums' }[type];
    openDialog(`Delete ${type}`, dialogForm(notice(wording[type], 'warning'), `Delete ${type}`, true), async () => { await api(`/${route}/${targetId}`, { method: 'DELETE', body: {} }); closeDialog(); toast(`${human(type)} deleted.`); navigate(route); });
  }
  function reportItem(type, targetId) {
    openDialog('Report this content', dialogForm(`${field('reason', 'What should we review?', '', { required: true, type: 'textarea', rows: 4, attrs: 'minlength="5" maxlength="2000"', help: 'Describe the concern so an administrator can review it.' })}`, 'Submit report'), async data => { await api('/reports', { method: 'POST', body: { target_type: type, target_id: targetId, reason: data.get('reason') } }); closeDialog(); toast('Report submitted. Thank you for helping keep the workspace respectful.'); });
  }
  async function collectDialog(provider, name) {
    const options = await modelOptions();
    openDialog(`Import from ${name}`, dialogForm(`<div class="form-grid">${field('account', 'Account or source identifier', '', { full: true, required: true, attrs: 'maxlength="500"', help: 'Use the account identifier required by this provider’s API documentation.' })}${field('limit', 'Maximum items', 20, { type: 'number', attrs: 'min="1" max="100"', required: true })}${field('model_id', 'Assign to model', '', { options })}<div class="full">${check('rights_confirmed', 'I have permission to import this account’s media.', false, true)}</div></div><p class="form-summary">The server uses its configured API credentials. No browser passwords or session cookies are collected.</p>`, 'Queue import'), async data => { await api(`/integrations/${encodeURIComponent(provider)}/collect`, { method: 'POST', body: { account: data.get('account'), limit: Number(data.get('limit')), model_id: nullableNumber(data.get('model_id')), rights_confirmed: data.has('rights_confirmed') } }); closeDialog(); toast('Provider import queued.'); navigate('jobs'); });
  }
  async function faceDialog(modelId, enroll) {
    // Keep reference images out of their own comparisons. Fetch only one small page at a time.
    const list = page => api(`/media?model_id=${modelId}&biometric_consent=1&reference=0&kind=image&per_page=24&page=${page}`);
    const result = await list(1);
    state.selection.clear();
    if (!items(result).length) {
      openDialog('Add consented media first', empty('No other opted-in images',
        'Use Upload media or open an assigned image and choose Edit details to record permission. Existing references are excluded.',
        'scan', btn('Close', 'close-dialog'), true));
      return;
    }
    const body = `
      ${notice(enroll ? 'Choose one image with a single clear face. Automatic checks use this reference only for opted-in images of the same model.'
        : 'Select up to 50 images. This runs a manual check independently of the background service.')}
      <div class="stack-sm">
        <div id="face-picks"></div>
        <div class="button-row" id="face-pages" hidden>
          <button type="button" class="btn btn-small" id="face-prev">Previous</button>
          <span class="muted" id="face-range"></span>
          <button type="button" class="btn btn-small" id="face-next">Next</button>
        </div>
        ${enroll ? field('consent_note', 'Explicit enrollment consent', '', { type: 'textarea', rows: 3, required: true,
          attrs: 'minlength="20" maxlength="2000"', help: 'Document the model’s permission for local face comparison.' })
          : '<p id="selection-count" class="form-summary">0 selected</p>'}
      </div>`;
    openDialog(enroll ? 'Enroll a consented reference' : 'Compare consented media',
      dialogForm(body, enroll ? 'Enroll reference' : 'Queue comparison'), async data => {
        if (enroll && !id(data.get('media_id'))) throw new Error('Choose a reference image.');
        if (!enroll && (!state.selection.size || state.selection.size > 50)) throw new Error('Choose 1–50 images.');
        const payload = enroll ? { media_id: id(data.get('media_id')), consent_note: data.get('consent_note') } : { media_ids: [...state.selection] };
        await api(`/models/${modelId}/${enroll ? 'face-enroll' : 'face-check'}`, { method: 'POST', body: payload });
        closeDialog();
        toast(enroll ? 'Reference enrolled.' : 'Comparison queued.');
        if (!enroll) navigate('jobs'); else renderRoute();
      }, !enroll);
    const form = $('#dialog-form');
    const prev = $('#face-prev', form), next = $('#face-next', form), submit = $('button[type=submit]', form);
    let page = 1;
    function display(data) {
      const media = items(data);
      page = data.page;
      const pages = Math.ceil(data.total / data.per_page);
      $('#face-pages', form).hidden = pages < 2;
      prev.disabled = page <= 1;
      next.disabled = page >= pages;
      $('#face-range', form).textContent = `Page ${num(page)} of ${num(pages)}`;
      const picks = $('#face-picks', form);
      if (!media.length) { picks.textContent = 'No more eligible images on this page.'; return; }
      if (enroll) {
        picks.innerHTML = `${field('media_id', 'Reference image', media[0].id, {
          options: media.map(item => [item.id, `#${id(item.id)} · ${item.title || 'Image'}`]), required: true })}
          <img id="face-preview" alt="Selected reference image">`;
        const picker = form.elements.media_id;
        const preview = () => { $('#face-preview', picks).src = `/api/v1/media/${id(picker.value)}/thumbnail`; };
        picker.addEventListener('change', preview);
        preview();
      } else {
        picks.innerHTML = `<div class="media-grid dialog-media-grid">${media.map(item => mediaCard(item, true)).join('')}</div>`;
      }
    }
    async function changePage(target) {
      const wasFirst = prev.disabled, wasLast = next.disabled;
      prev.disabled = next.disabled = submit.disabled = true;
      try {
        const data = await list(target);
        if (form.isConnected) display(data);
      } catch (error) {
        prev.disabled = wasFirst;
        next.disabled = wasLast;
        if (form.isConnected) toast(error.message, 'error');
      } finally {
        submit.disabled = false;
      }
    }
    prev.addEventListener('click', () => changePage(page - 1));
    next.addEventListener('click', () => changePage(page + 1));
    display(result);
  }
  async function action(button) {
    const name = button.dataset.action, targetId = id(button.dataset.id);
    if (name === 'toggle-menu') { const open = !$('#sidebar').classList.contains('open'); $('#sidebar').classList.toggle('open', open); $('#sidebar-backdrop').hidden = !open; button.setAttribute('aria-expanded', String(open)); return; }
    if (name === 'close-dialog') { closeDialog(); return; }
    if (name === 'toggle-mode') { const next = document.documentElement.dataset.mode === 'dark' ? 'light' : 'dark'; document.documentElement.dataset.mode = next; try { localStorage.setItem('mm-mode', next); } catch {} renderChrome(); return; }
    if (name === 'reload') { renderRoute(); return; }
    if (name === 'clear-filters') { navigate(state.route); return; }
    if (name === 'page') { const params = Object.fromEntries(state.params); params.page = button.dataset.page; navigate(state.route, params); return; }
    if (name === 'new-model') { await editModel(); return; }
    if (name === 'edit-model') { await editModel(targetId); return; }
    if (name === 'duckduckgo-images' && canCreateModel()) {
      await duckduckgoDialog(id(button.dataset.model), button.dataset.editor ? $('#dialog-form') : null);
      return;
    }
    if (name === 'tiktok-album' && canCreateModel()) {
      await tiktokAlbumDialog(id(button.dataset.model), id(button.dataset.album), id(button.dataset.account));
      return;
    }
    if (name === 'reddit-bulk' && canCreateModel()) {
      await redditDialog(id(button.dataset.model));
      return;
    }
    if (name === 'facebook-bulk' && canCreateModel()) {
      await facebookDialog(id($('#import-form [name=model_id]')?.value ?? button.dataset.model));
      return;
    }
    if (name === 'clear-source-search') {
      const input = $('#source-search');
      input.value = '';
      filterSources(input);
      input.focus();
      return;
    }
    if (name === 'source-profile' && canCreateModel()) { await editModel(0, button.dataset.platform); return; }
    if (name === 'source-archive') { await sourceArchiveDialog(button.dataset.platform, button.dataset.model); return; }
    if (name === 'upload') {
      const model = $('#import-form [name=model_id]')?.value ?? button.dataset.model ?? state.params.get('model_id');
      await uploadDialog(model || '', button.dataset.platform);
      return;
    }
    if (name === 'edit-media') { await editMedia(targetId); return; }
    if (name === 'organize') { organizeReview(); return; }
    if (name === 'adopt-name') { adoptName(button); return; }
    if (name === 'select-related') {
      const group = state.related.get(targetId) || [];
      $$('[data-review-id]').forEach(el => { el.checked = group.includes(id(el.dataset.reviewId)); });
      reviewSelection();
      return;
    }
    if (name === 'assign-media') { await assignMedia(targetId); return; }
    if (name === 'new-album') { await editAlbum(0, button.dataset.model || ''); return; }
    if (name === 'edit-album') { await editAlbum(targetId); return; }
    if (name === 'album-add-items') { await addAlbumItems(targetId); return; }
    if (name === 'add-media-album') { await addMediaAlbum(targetId); return; }
    if (name === 'album-remove-item') { await api(`/albums/${targetId}/items/${id(button.dataset.media)}`, { method: 'DELETE', body: {} }); toast('Media removed from the album.'); renderRoute(); return; }
    if (name === 'add-evidence') { await addEvidence(targetId); return; }
    if (name === 'claim-model') { claimModel(targetId); return; }
    if (name === 'delete-model') { confirmDelete('model', targetId); return; }
    if (name === 'delete-media') { confirmDelete('media', targetId); return; }
    if (name === 'delete-album') { confirmDelete('album', targetId); return; }
    if (name === 'clear-tiktok' && isAdmin()) { clearTikTok(targetId, button.dataset.name); return; }
    if (name === 'collect' && button.dataset.provider === 'tiktok' && isAdmin()) { await collectTikTok(); return; }
    if (name === 'collect' && isAdmin()) { await collectDialog(button.dataset.provider, button.dataset.name); return; }
    if (name === 'face-refresh') return updateFaceService();
    if (name === 'face-toggle') return updateFaceService({paused: button.dataset.paused !== 'true'});
    if (name === 'face-retry') return updateFaceService({retry_failed: true});
    if (name === 'face-enroll') { await faceDialog(targetId, true); return; }
    if (name === 'face-check') { await faceDialog(targetId, false); return; }
    if (name === 'refresh-jobs') { clearTimeout(state.jobTimer); await refreshJobs(); return; }
    if (name === 'retry-job' || name === 'cancel-job') { await api(`/jobs/${targetId}/${name === 'retry-job' ? 'retry' : 'cancel'}`, { method: 'POST', body: {} }); toast(name === 'retry-job' ? 'Job queued for retry.' : 'Cancellation requested.'); clearTimeout(state.jobTimer); await refreshJobs(); return; }
    if (name === 'review-evidence') { await api(`/evidence/${targetId}`, { method: 'PATCH', body: { status: button.dataset.value } }); toast('Evidence review saved.'); renderRoute(); return; }
    if (name === 'review-claim') { const decision = button.dataset.value; openDialog(decision === 'approved' ? 'Approve profile ownership' : 'Reject ownership claim', dialogForm(notice(decision === 'approved' ? 'Approval grants the claimant management access to this profile. Confirm the supporting evidence before continuing.' : 'This claim will be marked rejected. The current profile ownership will remain in place.', 'warning'), decision === 'approved' ? 'Approve ownership' : 'Reject claim'), async () => { await api(`/admin/claims/${targetId}`, { method: 'PATCH', body: { status: decision } }); closeDialog(); toast('Ownership claim reviewed.'); renderRoute(); }); return; }
    if (name === 'react') {
      if (!state.user) { toast('Sign in to save, rate, or react to content.'); navigate('login'); return; }
      const fieldName = button.dataset.field, value = fieldName === 'favorite' ? button.dataset.value === 'true' : Number(button.dataset.value);
      await api('/reactions', { method: 'POST', body: { target_type: button.dataset.type, target_id: targetId, [fieldName]: value } });
      const y = window.scrollY; await renderRoute(); window.scrollTo({ top: y, behavior: 'instant' }); return;
    }
    if (name === 'report') { reportItem(button.dataset.type, targetId); return; }
    if (name === 'delete-comment') { await api(`/comments/${targetId}`, { method: 'DELETE', body: {} }); toast('Comment deleted.'); renderRoute(); return; }
    if (name === 'enhance-media') {
      openDialog('Enhance image', dialogForm(`${field('scale', 'Output size', 2, { options: [[2, '2× larger'], [4, '4× larger']] })}<p class="form-summary">A new processed item is created; the original stays unchanged. The configured processing engine determines the result. Conventional resizing does not recover original detail.</p>`, 'Queue enhancement'), async data => { await api(`/media/${targetId}/enhance`, { method: 'POST', body: { scale: Number(data.get('scale')) } }); closeDialog(); toast('Enhancement queued.'); navigate('jobs'); }); return;
    }
    if (name === 'similar-media') {
      const result = await api(`/media/${targetId}/similar`, { method: 'POST', body: {} }); const matches = items(result).length ? items(result) : result.matches || [];
      openDialog('Visually similar images', `${notice('This comparison uses overall image appearance. It does not identify faces or establish a person’s identity.')}${matches.length ? `<div class="media-grid dialog-media-grid">${matches.map(match => mediaCard(match.media || match)).join('')}</div>` : empty('No close matches found', 'Add more local images or compare a different image.', 'search', '', true)}<div class="form-actions">${btn('Close', 'close-dialog')}</div>`, null, true); return;
    }
    if (name === 'edit-user') {
      openDialog(`Manage ${button.dataset.name}`, dialogForm(`<div class="form-grid">${field('role', 'Role', button.dataset.role, { options: ['user', 'model', 'administrator'] })}${field('status', 'Status', button.dataset.status, { options: ['active', 'suspended'] })}</div><p class="form-summary">Suspended accounts lose access. At least one active administrator must remain.</p>`), async data => { await api(`/admin/users/${targetId}`, { method: 'PATCH', body: { role: data.get('role'), status: data.get('status') } }); closeDialog(); toast('Account access updated.'); await refreshSession(); renderRoute(); }); return;
    }
    if (name === 'resolve-report') {
      const decision = button.dataset.value;
      openDialog(decision === 'resolved' ? 'Resolve report' : 'Dismiss report', dialogForm(field('note', 'Moderation note', '', { type: 'textarea', rows: 4, required: true, attrs: 'minlength="5" maxlength="3000"', help: 'Record your decision and any action taken on the content.' }), 'Save decision'), async data => { await api(`/admin/reports/${targetId}`, { method: 'PATCH', body: { status: decision, note: data.get('note') } }); closeDialog(); toast('Report decision saved.'); renderRoute(); }); return;
    }
    if (name === 'logout') { await api('/logout', { method: 'POST', body: {} }); await refreshSession(); toast('Signed out.'); navigate('login'); return; }
    if (name === 'export-account') {
      const result = await api('/account/export'); const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' }); const url = URL.createObjectURL(blob); const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'model-manager-account-export.json'; document.body.append(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); toast('Your account export is downloading.'); return;
    }
    if (name === 'delete-account') {
      openDialog('Delete your account', dialogForm(`${notice('This action removes your account access and associated account data. It cannot be undone from this interface. Export anything you want to keep first.', 'warning')}${field('password', 'Confirm your current password', '', { type: 'password', required: true, attrs: 'autocomplete="current-password" maxlength="256"' })}<div class="form-summary">${check('confirm', 'I understand and want to delete my account.', false, true)}</div>`, 'Delete my account', true), async data => { await api('/account', { method: 'DELETE', body: { password: data.get('password') } }); closeDialog(); await refreshSession(); toast('Your account has been deleted.'); navigate('login'); }); return;
    }
  }
  document.addEventListener('click', async event => {
    if (event.target.closest('.skip-link')) { event.preventDefault(); $('#main').focus(); return; }
    const pickerLink = event.target.closest('.dialog-media-grid [data-media-card] a');
    if (pickerLink) { const card = pickerLink.closest('[data-media-card]'); const checkbox = $('input[data-select-media]', card); if (checkbox) { event.preventDefault(); checkbox.checked = !checkbox.checked; checkbox.dispatchEvent(new Event('change', { bubbles: true })); return; } }
    const button = event.target.closest('[data-action]'); if (!button || button.disabled) return;
    event.preventDefault(); const originalDisabled = button.disabled; button.disabled = true;
    try { await action(button); } catch (error) { toast(error.message, 'error'); } finally { button.disabled = originalDisabled; }
  });
  document.addEventListener('submit', event => {
    const form = event.target; if (!(form instanceof HTMLFormElement)) return;
    event.preventDefault();
    if (form.id === 'global-search') { navigate('media', { q: new FormData(form).get('q') }); return; }
    if (form.id === 'filter-form') { navigate(state.route, Object.fromEntries(new FormData(form))); return; }
    if (form.id === 'dialog-form') { if (state.dialogHandler) submitForm(form, state.dialogHandler); return; }
    if (form.id === 'auth-form') {
      submitForm(form, async data => { const mode = form.dataset.mode; const payload = Object.fromEntries(data); if (mode !== 'login' && payload.password !== payload.confirm_password) throw new Error('The passwords do not match.'); delete payload.confirm_password; await api(`/${mode}`, { method: 'POST', body: payload }); await refreshSession(); toast(mode === 'login' ? 'Welcome back.' : 'Your account is ready.'); navigate('dashboard'); }); return;
    }
    if (form.id === 'import-form') {
      submitForm(form, async data => {
        const urls = String(data.get('urls') || '').split(/\r?\n/).map(url => url.trim()).filter(Boolean);
        if (!urls.length) throw new Error('Enter at least one source URL.');
        if (urls.length > 20) throw new Error('Import up to 20 URLs at a time.');
        if (urls.some(url => url.length > 2048)) throw new Error('Each URL can contain up to 2,048 characters.');
        if (urls.some(url => !safeURL(url))) throw new Error('Use HTTP or HTTPS links without login details.');
        const mode = data.get('mode');
        const body = { urls, mode, platform: data.get('platform') || undefined,
          model_id: nullableNumber(data.get('model_id')), rights_confirmed: data.has('rights_confirmed') };
        if (mode === 'public_media') {
          body.limit = Number(data.get('limit'));
          body.kind = data.get('kind');
        } else if (mode === 'metadata' || mode === 'crawl') {
          body.download = data.has('download');
          if (mode === 'crawl') {
            if (isAdmin() && data.has('unlimited')) body.unlimited = true;
            else body.max_pages = Number(data.get('max_pages'));
          }
        }
        await api('/imports', { method: 'POST', body });
        toast('Import queued. You can follow its progress here.');
        navigate('jobs');
      });
      return;
    }
    if (form.id === 'account-form') {
      submitForm(form, async data => { const payload = { display_name: data.get('display_name') }; if (String(data.get('email') || '') !== String(state.user.email || '')) { payload.email = data.get('email'); payload.current_password = data.get('current_password'); if (!payload.current_password) throw new Error('Enter your current password to change your email address.'); } await api('/account', { method: 'PATCH', body: payload }); await refreshSession(); renderChrome(); toast('Your profile has been updated.'); }); return;
    }
    if (form.id === 'password-form') {
      submitForm(form, async data => { if (data.get('new_password') !== data.get('confirm_password')) throw new Error('The new passwords do not match.'); await api('/account', { method: 'PATCH', body: { current_password: data.get('current_password'), new_password: data.get('new_password') } }); form.reset(); await refreshSession(); toast('Password changed.'); }); return;
    }
    if (form.id === 'settings-form') {
      submitForm(form, async data => { const settings = { site_name: data.get('site_name'), theme: data.get('theme'), registration_open: data.has('registration_open') }; await api('/admin/settings', { method: 'PATCH', body: settings }); Object.assign(state.settings, settings); document.documentElement.dataset.theme = settings.theme; await refreshSession(); renderChrome(); toast('Workspace settings saved.'); }); return;
    }
    if (form.dataset.commentType) {
      submitForm(form, async data => { await api('/comments', { method: 'POST', body: { target_type: form.dataset.commentType, target_id: Number(form.dataset.commentId), body: data.get('body') } }); toast('Comment posted.'); const y = window.scrollY; await renderRoute(); window.scrollTo({ top: y, behavior: 'instant' }); });
    }
  });
  document.addEventListener('change', event => {
    const input = event.target;
    if (input.id === 'review-all') {
      $$('[data-review-id]').forEach(el => { el.checked = input.checked; });
      reviewSelection();
    }
    if (input.matches('[data-review-id]')) reviewSelection();
    if (input.matches('[data-select-media]')) { const mediaId = id(input.dataset.selectMedia); if (input.checked) state.selection.add(mediaId); else state.selection.delete(mediaId); input.closest('[data-media-card]')?.classList.toggle('selected', input.checked); if ($('#selection-count')) $('#selection-count').textContent = `${state.selection.size} selected`; }
    if (input.matches('#filter-form select')) input.form.requestSubmit();
  });
  document.addEventListener('dragover', event => { const zone = event.target.closest('#upload-zone'); if (zone) { event.preventDefault(); zone.classList.add('dragging'); } });
  document.addEventListener('dragleave', event => { const zone = event.target.closest('#upload-zone'); if (zone && !zone.contains(event.relatedTarget)) zone.classList.remove('dragging'); });
  document.addEventListener('drop', event => { const zone = event.target.closest('#upload-zone'); if (zone) { event.preventDefault(); zone.classList.remove('dragging'); const input = $('#upload-files'); if (input && !input.matches(':disabled') && event.dataTransfer?.files.length) { input.files = event.dataTransfer.files; input.dispatchEvent(new Event('change', { bubbles: true })); } } });
  document.addEventListener('error', event => { const img = event.target; if (img instanceof HTMLImageElement) { const holder = img.parentElement; if (holder?.classList.contains('media-preview')) { img.remove(); const span = document.createElement('span'); span.className = 'media-empty-icon'; span.innerHTML = `${icon('image')}<span>Preview unavailable</span>`; holder.prepend(span); } else if (holder?.classList.contains('model-portrait') || holder?.classList.contains('profile-photo')) { const label = img.alt; img.remove(); const span = document.createElement('span'); span.className = 'portrait-placeholder'; span.textContent = initials(label); holder.prepend(span); } } }, true);
  $('#sidebar-backdrop').addEventListener('click', closeMenu);
  $('#dialog').addEventListener('click', event => { if (event.target === $('#dialog')) { const rect = $('#dialog').getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) closeDialog(); } });
  $('#dialog').addEventListener('close', event => {
    if (event.target.open) return;
    state.dialogHandler = null;
    state.selection.clear();
    // Release the local File objects held by the upload form's listeners.
    if ($('#upload-fields, #fb-fields, #tt-album-fields, #source-archive-fields', event.target)) event.target.replaceChildren();
  });
  window.addEventListener('hashchange', renderRoute);
  async function init() {
    try { const mode = localStorage.getItem('mm-mode'); if (mode === 'light' || mode === 'dark') document.documentElement.dataset.mode = mode; } catch {}
    try {
      const [, settings] = await Promise.all([refreshSession(), api('/settings').catch(() => ({}))]); state.settings = settings.settings || settings;
      if (['violet', 'ocean', 'rose'].includes(state.settings.theme)) document.documentElement.dataset.theme = state.settings.theme;
      if (!location.hash) { const match = location.pathname.match(/^\/(models|media|albums)\/(\d+)\/?$/); if (match) history.replaceState(null, '', `#/${match[1]}/${match[2]}`); }
      await renderRoute();
    } catch (error) { $('#main').innerHTML = empty('The workspace is not available', error.message, 'alert', '<button type="button" class="btn" id="retry-initialization">Try again</button>'); $('#retry-initialization')?.addEventListener('click', init); }
  }
  init();
})();
