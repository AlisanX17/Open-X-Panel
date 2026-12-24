'use strict';
(() => {
const FRONTEND_VERSION = '1.0.0';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const S = { user: null, settings: { panel_name: 'Open X Panel', currency_label: 'تومان', timezone: 'UTC', accent_color: '#f2c230', logo: '' }, timer: null, navTimer: null, actions: {}, nav: 0 };
const view = $('#view');

/* ---------- icons (inline SVG, one consistent stroke set) ---------- */
const ICONS = {
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  userCheck: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="m16 11 2 2 4-4"/>',
  online: '<path d="M5 12.55a11 11 0 0 1 14.08 0M1.42 9a16 16 0 0 1 21.16 0M8.53 16.11a6 6 0 0 1 6.95 0"/><circle cx="12" cy="20" r="1"/>',
  plans: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5M2 12l10 5 10-5"/>',
  servers: '<rect x="2" y="3" width="20" height="8" rx="2"/><rect x="2" y="13" width="20" height="8" rx="2"/><path d="M6 7h.01M6 17h.01"/>',
  activity: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  admins: '<path d="M12 2 4 5v6c0 5 3.4 9.4 8 11 4.6-1.6 8-6 8-11V5z"/><path d="m9 12 2 2 4-4"/>',
  settings: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M17.9 17.9A10.9 10.9 0 0 1 12 19C5.6 19 2 12 2 12a18 18 0 0 1 5.1-5.9M9.9 5.2A10 10 0 0 1 12 5c6.4 0 10 7 10 7a18 18 0 0 1-2.2 3.2M1 1l22 22"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  edit: '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5"/>',
  rotate: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"/>',
  power: '<path d="M12 2v10M18.4 6.6a9 9 0 1 1-12.8 0"/>',
  kick: '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="m10.8 12.2 9.7-9.7M16 7l3 3M14 9l2 2"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>',
  more: '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  checkc: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v5M12 18h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
  ram: '<rect x="2" y="6" width="20" height="10" rx="2"/><path d="M6 10v2M10 10v2M14 10v2M18 10v2M5 16v3M19 16v3"/>',
  disk: '<path d="M22 12H2M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.7 4H7.3a2 2 0 0 0-1.8 1.1zM6 16h.01M10 16h.01"/>',
  traffic: '<path d="M7 4v16M3 16l4 4 4-4M17 20V4M13 8l4-4 4 4"/>',
  timer: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2M9 2h6"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h6"/>',
  chevL: '<path d="m15 18-6-6 6-6"/>', chevR: '<path d="m9 18 6-6-6-6"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.7 4H7.3a2 2 0 0 0-1.8 1.1z"/>',
};
const ic = n => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ''}</svg>`;
const ACT_IC = { edit: 'edit', del: 'trash', renew: 'refresh', toggle: 'power', kick: 'kick', reset: 'rotate', pass: 'key' };
const emptyState = (msg, icon = 'inbox') => `<div class="empty">${ic(icon)}<span>${esc(msg)}</span></div>`;
const GOLD = '#f2c230';
const normAccent = c => (/^#[0-9a-fA-F]{6}$/.test(c || '') && c.toLowerCase() !== '#ff8a24') ? c : GOLD;
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem('openx-theme', t); } catch { /* storage unavailable */ }
  const b = $('#themeToggle'); if (b) b.innerHTML = ic(t === 'light' ? 'sun' : 'moon');
  $$('[data-theme-set]').forEach(x => x.classList.toggle('on', x.dataset.themeSet === t));
  const m = $('meta[name=theme-color]'); if (m) m.content = t === 'light' ? '#f4f3ef' : '#09090a';
}

/* ---------- labels ---------- */
const USER_ST = { active: ['فعال', 'ok'], disabled: ['غیرفعال', 'mute'], volume: ['اتمام حجم', 'bad'], expired: ['منقضی‌شده', 'bad'] };
const ROLE_FA = { admin: 'مدیر اصلی', operator: 'اپراتور' };
const GB = 1024 ** 3;
const ACTION_FA = {
  login_success: 'ورود', login_failed: 'ورود ناموفق', logout: 'خروج', password_changed: 'تغییر رمز', settings_updated: 'تغییر تنظیمات',
  vpn_user_created: 'ساخت کاربر VPN', vpn_user_updated: 'ویرایش کاربر VPN', vpn_user_renewed: 'تمدید کاربر', vpn_user_enabled: 'فعال‌سازی کاربر',
  vpn_user_disabled: 'غیرفعال‌سازی کاربر', vpn_usage_reset: 'ریست مصرف', vpn_user_kicked: 'قطع اتصال', vpn_config_downloaded: 'دانلود کانفیگ',
  vpn_user_deleted: 'حذف کاربر VPN', vpn_auto_blocked: 'قطع خودکار',
  plan_created: 'ثبت پلن', plan_updated: 'ویرایش پلن', plan_deleted: 'حذف پلن',
  admin_created: 'ساخت مدیر', admin_updated: 'ویرایش مدیر', admin_deleted: 'حذف مدیر', admin_password_reset: 'بازنشانی رمز مدیر',
  admin_bootstrap: 'ساخت اولین مدیر', migration: 'به‌روزرسانی دیتابیس', cli_password_reset: 'بازنشانی رمز (CLI)',
};

/* ---------- formatting ---------- */
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const nf = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 2 });
const num = n => nf.format(n ?? 0);
const money = n => `${num(n)} ${esc(S.settings.currency_label)}`;
const dtfDate = new Intl.DateTimeFormat('fa-IR-u-ca-persian', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'UTC' });
function fmtDate(v) {
  if (!v) return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v);
  return m ? dtfDate.format(new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]))) : esc(v);
}
function fmtDateTime(v) {
  if (!v) return '—';
  try { return new Intl.DateTimeFormat('fa-IR-u-ca-persian', { dateStyle: 'short', timeStyle: 'short', timeZone: S.settings.timezone || 'UTC' }).format(new Date(v)); }
  catch { return esc(v); }
}
function todayISO() {
  try { return new Intl.DateTimeFormat('en-CA', { timeZone: S.settings.timezone || 'UTC' }).format(new Date()); }
  catch { return new Date().toISOString().slice(0, 10); }
}
function addDays(iso, days) { const d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + days); return d.toISOString().slice(0, 10); }
function uptime(s) { const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return (d ? num(d) + ' روز ' : '') + num(h) + ' ساعت ' + num(m) + ' دقیقه'; }
const badge = (map, key) => { const [t, c] = map[key] || [key, 'mute']; return `<span class="badge ${c}">${esc(t)}</span>`; };
const activeBadge = a => `<span class="badge ${a ? 'ok' : 'mute'}">${a ? 'فعال' : 'غیرفعال'}</span>`;

/* ---------- api ---------- */
async function api(path, { method = 'GET', body, query } = {}) {
  let url = '/api' + path;
  if (query) {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) if (v !== '' && v != null) p.set(k, v);
    const qs = p.toString();
    if (qs) url += '?' + qs;
  }
  const res = await fetch(url, {
    method, credentials: 'same-origin',
    headers: { 'X-Requested-With': 'OpenXPanel', ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON */ }
  if (res.status === 401 && path !== '/login') { showLogin(); throw new Error(data?.detail || 'ورود لازم است'); }
  if (!res.ok) throw new Error(data?.detail || 'خطای ارتباط با سرور');
  return data;
}
function csvUrl(kind, query) {
  const p = new URLSearchParams({ format: 'csv' });
  for (const [k, v] of Object.entries(query || {})) if (v) p.set(k, v);
  return `/api/vpn/${kind}?${p}`;
}

/* ---------- ui kit ---------- */
function toast(msg, type = 'ok') {
  const el = document.createElement('div');
  el.className = 'toast' + (type === 'error' ? ' error' : '');
  el.setAttribute('role', type === 'error' ? 'alert' : 'status');
  el.innerHTML = ic(type === 'error' ? 'alert' : 'checkc');
  const txt = document.createElement('span'); txt.textContent = msg; el.appendChild(txt);
  $('#toasts').appendChild(el);
  setTimeout(() => el.remove(), type === 'error' ? 6000 : 3500);
}
const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, 'error'); } };

function openModal(title, html, { wide = false } = {}) {
  const el = document.createElement('div');
  el.className = 'modal-backdrop';
  el.innerHTML = `<div class="modal${wide ? ' wide' : ''}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="modal-head"><h3>${esc(title)}</h3><button class="icon-btn" type="button" data-close aria-label="بستن">${ic('x')}</button></div><div class="modal-body">${html}</div></div>`;
  document.body.appendChild(el);
  const onKey = e => { if (e.key === 'Escape' && $$('.modal-backdrop').pop() === el) el.close(); };
  el.close = () => { el.remove(); document.removeEventListener('keydown', onKey); };
  document.addEventListener('keydown', onKey);
  el.addEventListener('mousedown', e => { if (e.target === el) el.close(); });
  el.addEventListener('click', e => { if (e.target.closest('[data-close]')) el.close(); });
  return el;
}
function confirmBox(message, okLabel = 'حذف') {
  return new Promise(resolve => {
    const m = openModal('تأیید عملیات', `<p>${esc(message)}</p><div class="form-actions" style="margin-top:18px"><button class="btn danger" data-ok type="button">${esc(okLabel)}</button><button class="btn ghost" data-close type="button">انصراف</button></div>`);
    let done = false;
    const finish = v => { if (!done) { done = true; resolve(v); } };
    $('[data-ok]', m).addEventListener('click', () => { finish(true); m.close(); });
    const orig = m.close; m.close = () => { finish(false); orig(); };
  });
}

function fieldHtml(f, v) {
  const id = 'f_' + f.name, val = v ?? f.default ?? '';
  const full = f.full ? ' full' : '';
  if (f.type === 'checkbox') return `<div class="${full}"><label class="check"><input type="checkbox" id="${id}" name="${f.name}" ${val ? 'checked' : ''}>${esc(f.checkLabel || f.label)}</label></div>`;
  let input;
  if (f.type === 'textarea') input = `<textarea id="${id}" name="${f.name}" maxlength="${f.max || 2000}">${esc(val)}</textarea>`;
  else if (f.type === 'select') input = `<select id="${id}" name="${f.name}">${f.options.map(([k, l]) => `<option value="${esc(k)}" ${String(k) === String(val) ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
  else if (f.type === 'picker') input = `<input id="${id}" name="${f.name}" list="dl_${f.name}" autocomplete="off" value="${esc(val)}" placeholder="جست‌وجو و انتخاب از فهرست" ${f.required ? 'required' : ''}><datalist id="dl_${f.name}"></datalist>`;
  else if (f.type === 'datalist') input = `<input id="${id}" name="${f.name}" list="dl_${f.name}" value="${esc(val)}" maxlength="${f.max || 60}" ${f.required ? 'required' : ''}><datalist id="dl_${f.name}">${f.options.map(o => `<option value="${esc(o)}">`).join('')}</datalist>`;
  else input = `<input id="${id}" name="${f.name}" type="${f.type || 'text'}" value="${esc(val)}" ${f.required ? 'required' : ''} ${f.attrs || ''}>`;
  return `<div class="${full}"><label for="${id}">${esc(f.label)}${f.required ? ' *' : ''}${input}</label>${f.hint ? `<div class="hint">${esc(f.hint)}</div>` : ''}</div>`;
}
function readForm(form, fields) {
  const out = {};
  for (const f of fields) {
    const el = form.elements[f.name];
    let raw = f.type === 'checkbox' ? el.checked : el.value.trim();
    switch (f.cast || (f.type === 'checkbox' ? 'bool' : 'str')) {
      case 'bool': out[f.name] = !!raw; break;
      case 'int': out[f.name] = raw === '' ? null : parseInt(raw, 10); break;
      case 'float': out[f.name] = raw === '' ? null : parseFloat(raw); break;
      case 'date': out[f.name] = raw === '' ? null : raw; break;
      case 'id': out[f.name] = raw === '' ? null : parseInt(raw, 10); break;
      case 'picker': {
        if (raw === '') { out[f.name] = null; break; }
        const m = /#(\d+)\s*$/.exec(raw);
        if (!m) throw new Error(`«${f.label}» را از فهرست پیشنهادی انتخاب کنید`);
        out[f.name] = parseInt(m[1], 10); break;
      }
      default: out[f.name] = raw;
    }
  }
  return out;
}
function bindPickers(form, fields) {
  for (const f of fields.filter(x => x.type === 'picker')) {
    const input = form.elements[f.name], dl = $('#dl_' + f.name, form);
    let t;
    const load = async () => {
      try {
        const d = await api(f.endpoint, { query: { q: input.value.replace(/\s*[—-]\s*#\d+\s*$/, ''), page_size: 20 } });
        dl.innerHTML = d.items.map(i => `<option value="${esc(f.labelFn(i))}">`).join('');
      } catch { /* ignore */ }
    };
    input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 250); });
    input.addEventListener('focus', load);
  }
}
function formModal({ title, fields, values = {}, submitLabel = 'ذخیره', onSubmit, wide, onMount, note = '' }) {
  const m = openModal(title, `<form class="form-grid">${fields.map(f => fieldHtml(f, values[f.name])).join('')}${note ? `<div class="hint full">${esc(note)}</div>` : ''}<div class="form-error" role="alert"></div><div class="form-actions"><button class="btn primary" type="submit">${esc(submitLabel)}</button><button class="btn ghost" type="button" data-close>انصراف</button></div></form>`, { wide });
  const form = $('form', m), err = $('.form-error', m), btn = $('[type=submit]', form);
  bindPickers(form, fields);
  form.addEventListener('submit', async e => {
    e.preventDefault(); err.textContent = ''; btn.disabled = true;
    try { await onSubmit(readForm(form, fields), m); }
    catch (ex) { err.textContent = ex.message; }
    finally { btn.disabled = false; }
  });
  onMount?.(form, m);
  const first = $('input:not([type=checkbox]),select,textarea', form); first?.focus();
  return m;
}

function table(columns, rows, empty = 'موردی برای نمایش وجود ندارد.') {
  if (!rows.length) return emptyState(empty);
  return `<table><thead><tr>${columns.map(c => `<th>${esc(c.label)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${columns.map(c => `<td class="${c.cls || ''}" data-label="${esc(c.label)}"><div class="cell">${c.cell(r)}</div></td>`).join('')}</tr>`).join('')}</tbody></table>`;
}
const btnAct = (act, id, label, cls = '') => `<button class="btn small ${cls}" type="button" data-act="${act}" data-id="${id}">${ACT_IC[act] ? ic(ACT_IC[act]) : ''}${label}</button>`;
const menuItem = (act, id, label, cls = '') => `<button type="button" role="menuitem" class="${cls}" data-act="${act}" data-id="${id}">${ACT_IC[act] ? ic(ACT_IC[act]) : ''}${label}</button>`;
const kebab = (items) => `<span class="kebab"><button class="icon-btn" style="width:32px;height:32px;font-size:16px" type="button" data-menu aria-haspopup="menu" aria-label="گزینه‌های بیشتر" title="گزینه‌های بیشتر">${ic('more')}</button><template>${items}</template></span>`;
const isAdmin = () => S.user?.role === 'admin';

function areaChart(rows, fmtLabel, every = 1, fmtVal = fmtBytes) {
  const n = rows.length;
  if (!n) return emptyState('داده‌ای برای نمودار وجود ندارد.', 'traffic');
  const W = 720, H = 260, pl = 10, pr = 10, pt = 26, pb = 32, ch = H - pt - pb;
  const max = Math.max(1, ...rows.map(r => r.value)), step = n > 1 ? (W - pl - pr) / (n - 1) : 0;
  const X = i => pl + i * step, Y = v => pt + ch - (v / max) * ch, f = v => v.toFixed(1);
  let d = `M${f(X(0))} ${f(Y(rows[0].value))}`;
  for (let i = 1; i < n; i++) { const mx = (X(i - 1) + X(i)) / 2; d += `C${f(mx)} ${f(Y(rows[i - 1].value))} ${f(mx)} ${f(Y(rows[i].value))} ${f(X(i))} ${f(Y(rows[i].value))}`; }
  const area = `${d}L${f(X(n - 1))} ${H - pb}L${f(X(0))} ${H - pb}Z`;
  const grid = [0, .5, 1].map(t => `<line class="grid-l" x1="${pl}" x2="${W - pr}" y1="${f(pt + ch - t * ch)}" y2="${f(pt + ch - t * ch)}"/>`).join('');
  const labels = rows.map((r, i) => i % every === 0 ? `<text x="${f(X(i))}" y="${H - 9}" text-anchor="middle">${esc(fmtLabel(r.label))}</text>` : '').join('');
  const hits = rows.map((r, i) => `<g data-tip="${esc(fmtLabel(r.label))}|${esc(fmtVal(r.value))}" data-x="${f(X(i))}" data-y="${f(Y(r.value))}"><line class="cross" x1="${f(X(i))}" x2="${f(X(i))}" y1="${pt}" y2="${H - pb}"/><circle class="pt" cx="${f(X(i))}" cy="${f(Y(r.value))}" r="5"/><rect class="hit" x="${f(X(i) - (step || W) / 2)}" y="0" width="${f(step || W)}" height="${H}"/></g>`).join('');
  return `<div class="chart-box"><svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="نمودار ترافیک"><defs><linearGradient id="ga" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:var(--accent);stop-opacity:.34"/><stop offset="1" style="stop-color:var(--accent);stop-opacity:0"/></linearGradient></defs>${grid}<text x="${pl}" y="14">${esc(fmtVal(max))}</text><path class="area" d="${area}"/><path class="line" d="${d}"/>${labels}${hits}</svg><div class="chart-tip" aria-hidden="true"></div></div>`;
}
function bindChartTips(root) {
  $$('.chart-box', root).forEach(box => {
    const svg = $('svg', box), tip = $('.chart-tip', box);
    const hide = () => { $$('g.on', svg).forEach(g => g.classList.remove('on')); tip.classList.remove('on'); };
    svg.addEventListener('pointermove', e => {
      const g = e.target.closest('g[data-tip]'); if (!g) return hide();
      $$('g.on', svg).forEach(x => x.classList.remove('on')); g.classList.add('on');
      const [l, v] = g.dataset.tip.split('|'), k = svg.getBoundingClientRect().width / 720;
      tip.innerHTML = `<small>${l}</small><b>${v}</b>`;
      tip.style.left = (+g.dataset.x * k) + 'px'; tip.style.top = (+g.dataset.y * k) + 'px'; tip.classList.add('on');
    });
    svg.addEventListener('pointerleave', hide);
  });
}
function donut(segs, centerLabel) {
  const total = segs.reduce((a, x) => a + x.value, 0), R = 54, C = 2 * Math.PI * R;
  let off = 0;
  const arcs = total ? segs.filter(x => x.value > 0).map(x => { const len = x.value / total * C, el = `<circle class="seg" cx="70" cy="70" r="${R}" style="stroke:${x.color}" stroke-dasharray="${len.toFixed(2)} ${(C - len).toFixed(2)}" stroke-dashoffset="${(-off).toFixed(2)}" transform="rotate(-90 70 70)"><title>${esc(x.label)}: ${num(x.value)}</title></circle>`; off += len; return el; }).join('') : '';
  const legend = segs.map(x => `<div><i style="background:${x.color}"></i><span>${esc(x.label)}</span><b>${num(x.value)}</b></div>`).join('');
  return `<div class="donut-wrap"><svg class="donut" viewBox="0 0 140 140" role="img" aria-label="${esc(centerLabel)}"><circle class="track" cx="70" cy="70" r="${R}"/>${arcs}<text x="70" y="72" font-size="26" font-weight="700">${num(total)}</text><text x="70" y="92" font-size="11" style="fill:var(--dim)">${esc(centerLabel)}</text></svg><div class="legend">${legend}</div></div>`;
}
function gauge(label, pct, detail, icon) {
  const R = 50, C = +(2 * Math.PI * R).toFixed(2), p = Math.min(100, Math.max(0, +pct || 0));
  return `<div class="gauge"><svg viewBox="0 0 120 120" role="img" aria-label="${esc(label)} ${num(p)} درصد"><circle class="track" cx="60" cy="60" r="${R}"/><circle class="val${p >= 90 ? ' hot' : ''}" cx="60" cy="60" r="${R}" transform="rotate(-90 60 60)" stroke-dasharray="${C}" style="stroke-dashoffset:${C}" data-g="${p}" data-c="${C}"/><text x="60" y="66" font-size="21">${num(p)}٪</text></svg><b>${esc(label)}</b><small>${detail || '&nbsp;'}</small></div>`;
}
const dayLabel = iso => new Intl.DateTimeFormat('fa-IR-u-ca-persian', { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(iso + 'T00:00:00Z'));
const monthLabel = ym => new Intl.DateTimeFormat('fa-IR-u-ca-persian', { month: 'short', year: '2-digit', timeZone: 'UTC' }).format(new Date(ym + '-15T00:00:00Z'));
function applyMeters(root = document) {
  requestAnimationFrame(() => {
    $$('[data-w]', root).forEach(e => { const w = Math.min(100, Math.max(0, +e.dataset.w || 0)); e.style.width = w + '%'; e.classList.toggle('hot', w >= 90); });
    $$('[data-g]', root).forEach(e => { e.style.strokeDashoffset = +e.dataset.c * (1 - Math.min(100, Math.max(0, +e.dataset.g)) / 100); });
  });
}

/* ---------- generic list page ---------- */
const pageState = {};
function bindModal(m, handlers) {
  m.addEventListener('click', e => {
    const b = e.target.closest('[data-mact]');
    if (b && handlers[b.dataset.mact]) guard(handlers[b.dataset.mact])(b.dataset.id, b);
  });
}
function listPage(key, cfg) {
  const st = (pageState[key] ||= { q: '', page: 1, filters: {} });
  const cache = {};
  const filtersHtml = (cfg.filters || []).map(f => f.type === 'date'
    ? `<input type="date" data-filter="${f.name}" value="${esc(st.filters[f.name] || '')}" title="${esc(f.label)}" aria-label="${esc(f.label)}">`
    : `<select data-filter="${f.name}" aria-label="${esc(f.label)}">${f.options.map(([k, l]) => `<option value="${esc(k)}" ${String(st.filters[f.name] || '') === String(k) ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`).join('');
  view.innerHTML = `<div class="page-head"><div><h2>${esc(cfg.title)}</h2><p>${esc(cfg.subtitle || '')}</p></div>${cfg.addLabel ? `<button class="btn primary" type="button" data-act="add">${ic('plus')}${esc(cfg.addLabel)}</button>` : ''}</div>
    <div id="summary"></div>
    <div class="card"><div class="toolbar"><label class="search">${ic('search')}<input type="search" id="q" placeholder="${esc(cfg.searchPlaceholder || 'جست‌وجو...')}" value="${esc(st.q)}" aria-label="جست‌وجو"></label>${filtersHtml}${cfg.csv ? `<a class="btn ghost" id="csvLink" href="#">${ic('file')}خروجی CSV</a>` : ''}</div>
    <div class="table-wrap" id="tbl"><div class="skel" style="height:180px;border:0"></div></div><div class="pager" id="pager"></div></div>`;
  let seq = 0, pages = 1;
  const load = guard(async () => {
    const my = ++seq, nav = S.nav;
    const data = await api(cfg.endpoint, { query: { q: st.q, page: st.page, page_size: 20, ...st.filters } });
    if (my !== seq || nav !== S.nav) return;
    pages = Math.max(1, Math.ceil(data.total / data.page_size));
    if (st.page > pages) { st.page = pages; return load(); }
    data.items.forEach(r => { cache[r.id] = r; });
    $('#tbl').innerHTML = table(cfg.columns, data.items, cfg.empty);
    $('#pager').innerHTML = `<span>${num(data.total)} مورد</span><div><button class="btn small ghost" data-act="prev" ${st.page <= 1 ? 'disabled' : ''}>${ic('chevR')}قبلی</button><span>صفحه ${num(st.page)} از ${num(pages)}</span><button class="btn small ghost" data-act="next" ${st.page >= pages ? 'disabled' : ''}>بعدی${ic('chevL')}</button></div>`;
    if (cfg.csv) $('#csvLink').href = csvUrl(cfg.csv, { ...st.filters, ...(cfg.csvParams?.(st) || {}) });
    cfg.onData?.(data, $('#summary'));
  });
  let t;
  $('#q').addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => { st.q = e.target.value.trim(); st.page = 1; load(); }, 300); });
  $$('[data-filter]').forEach(el => el.addEventListener('change', () => { st.filters[el.dataset.filter] = el.value; st.page = 1; load(); }));
  S.reload = load;
  S.actions = { prev: () => { if (st.page > 1) { st.page--; load(); } }, next: () => { if (st.page < pages) { st.page++; load(); } }, ...cfg.actions({ load, cache }) };
  load();
}
const saved = (m, msg = 'ذخیره شد') => { m.close(); toast(msg); S.reload?.(); };
const delAction = (path, label, cache, nameOf) => async id => {
  if (!(await confirmBox(`«${nameOf(cache[id])}» حذف شود؟ این عمل قابل بازگشت نیست.`))) return;
  await api(`${path}/${id}`, { method: 'DELETE' }); toast(label + ' حذف شد'); S.reload();
};


/* ---------- vpn helpers ---------- */
function fmtBytes(n) {
  if (!n) return '۰ بایت';
  const u = ['بایت', 'کیلوبایت', 'مگابایت', 'گیگابایت', 'ترابایت']; let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${num(Math.round(v * 100) / 100)} ${u[i]}`;
}
function daysLeft(iso) {
  if (!iso) return 'بدون انقضا';
  const d = Math.ceil((new Date(iso) - Date.now()) / 86400000);
  return d < 0 ? 'منقضی شده' : d === 0 ? 'امروز تمام می‌شود' : `${num(d)} روز مانده`;
}
const usageCell = u => {
  if (!u.volume_bytes) return `${fmtBytes(u.used_bytes)}<small>حجم نامحدود</small>`;
  const pct = Math.min(100, u.used_bytes / u.volume_bytes * 100);
  return `${fmtBytes(u.used_bytes)} از ${fmtBytes(u.volume_bytes)}<div class="meter"><i data-w="${pct.toFixed(1)}"></i></div>`;
};
const onlineDot = u => u.online ? '<span class="badge ok" title="' + esc(u.online_ip || '') + '">آنلاین</span>' : '';

/* ---------- vpn users ---------- */
async function loadPlans() { try { return (await api('/plans', { query: { active: 1, page_size: 100 } })).items; } catch { return []; } }

function downloadModal(id, name) {
  const m = openModal('کاربر ساخته شد', `<p>کاربر <b dir="ltr">${esc(name)}</b> آماده است. فایل کانفیگ را دانلود کنید و برای مشتری بفرستید.</p>
    <div class="form-actions" style="margin-top:16px"><a class="btn primary" href="/api/vpn/users/${id}/config" download>${ic('download')}دانلود فایل ‎.ovpn</a><button class="btn ghost" data-close type="button">بستن</button></div>
    <div class="hint" style="margin-top:12px">این فایل شامل کلید اختصاصی کاربر است؛ فقط برای خود او ارسال شود.</div>`);
  return m;
}

async function userForm() {
  const plans = await loadPlans();
  const serverData = await api('/vpn/servers');
  const serverOptions = serverData.items
    .filter(x => x.status === 'active')
    .map(x => [x.id, `${x.name} · ${x.protocol.toUpperCase()} ${x.port}`]);
  const byId = Object.fromEntries(plans.map(p => [String(p.id), p]));
  formModal({
    title: 'کاربر VPN جدید', submitLabel: 'ساخت کاربر', values: { volume_gb: 10, duration_days: 30 },
    note: 'پس از ساخت، فایل ‎.ovpn آماده دانلود است. نام کاربری بعداً قابل تغییر یا استفاده‌ی دوباره نیست.',
    fields: [
      { name: 'server_id', label: 'سرور VPN', type: 'select', options: serverOptions, required: true },
      { name: 'username', label: 'نام کاربری (نام کانفیگ)', required: true, attrs: 'maxlength="32" pattern="[A-Za-z0-9][A-Za-z0-9_\\-]*" autocomplete="off" dir="ltr"', hint: 'فقط حروف انگلیسی، عدد، - و _' },
      { name: 'plan', label: 'پلن آماده (اختیاری)', type: 'select', options: [['', '— دستی —'], ...plans.map(p => [p.id, `${p.name} · ${num(p.volume_gb)} GB · ${num(p.duration_days)} روز`])] },
      { name: 'volume_gb', label: 'حجم (گیگابایت)', type: 'number', cast: 'float', required: true, attrs: 'min="0" step="any"', hint: '۰ = نامحدود' },
      { name: 'duration_days', label: 'مدت اعتبار (روز)', type: 'number', cast: 'int', required: true, attrs: 'min="0" max="3650" step="1"', hint: '۰ = بدون انقضا' },
      { name: 'note', label: 'توضیحات (مثلاً آیدی تلگرام خریدار)', type: 'textarea', full: true, max: 500 },
    ],
    onMount: form => form.elements.plan.addEventListener('change', e => { const p = byId[e.target.value]; if (p) { form.elements.volume_gb.value = p.volume_gb; form.elements.duration_days.value = p.duration_days; } }),
    onSubmit: async (p, m) => {
      const { plan, ...body } = p;
      const r = await api('/vpn/users', { method: 'POST', body });
      m.close(); S.reload?.(); downloadModal(r.id, body.username);
    },
  });
}

function usersPage() {
  listPage('users', {
    title: 'کاربران VPN', subtitle: 'ساخت کانفیگ، حجم و زمان هر کاربر', addLabel: 'کاربر جدید', endpoint: '/vpn/users', csv: 'users', searchPlaceholder: 'جست‌وجوی نام کاربری یا توضیحات',
    filters: [{ name: 'status', label: 'وضعیت', options: [['', 'همه وضعیت‌ها'], ['active', 'فعال'], ['online', 'آنلاین'], ['expiring', 'نزدیک انقضا (۷ روز)'], ['volume', 'اتمام حجم'], ['expired', 'منقضی'], ['disabled', 'غیرفعال']] }],
    columns: [
      { label: 'کاربر', cell: u => `<b dir="ltr">${esc(u.username)}</b>${u.note ? `<small>${esc(u.note)}</small>` : ''}` },
      { label: 'وضعیت', cell: u => `${badge(USER_ST, u.status)} ${onlineDot(u)}` },
      { label: 'مصرف', cell: usageCell, cls: 'usage' },
      { label: 'اعتبار', cell: u => `${u.expires_at ? fmtDate(u.expires_at) : 'نامحدود'}<small>${daysLeft(u.expires_at)}</small>` },
      { label: 'آخرین اتصال', cell: u => u.last_seen_at ? `${fmtDateTime(u.last_seen_at)}<small dir="ltr">${esc(u.last_ip || '')}</small>` : '—' },
      { label: '', cell: u => `<div class="actions"><a class="btn small soft" href="/api/vpn/users/${u.id}/config" download>${ic('download')}کانفیگ</a>${btnAct('renew', u.id, 'تمدید')}${btnAct('edit', u.id, 'ویرایش')}${kebab(`${menuItem('toggle', u.id, u.is_enabled ? 'غیرفعال‌سازی' : 'فعال‌سازی')}${u.online ? menuItem('kick', u.id, 'قطع اتصال') : ''}${menuItem('reset', u.id, 'ریست مصرف')}${isAdmin() ? '<hr>' + menuItem('del', u.id, 'حذف کاربر', 'danger') : ''}`)}</div>` },
    ],
    csvParams: st => ({ q: st.q }),
    onData: () => applyMeters($('#tbl')),
    empty: 'هنوز کاربری ساخته نشده است. با «کاربر جدید» شروع کنید.',
    actions: ({ cache }) => ({
      add: () => userForm(),
      edit: id => { const u = cache[id]; formModal({ title: `ویرایش ${u.username}`, values: { note: u.note, volume_gb: u.volume_bytes / GB, expires_at: u.expires_at ? u.expires_at.slice(0, 10) : '' },
        note: 'برای نامحدود کردن حجم عدد ۰ و برای حذف انقضا تاریخ را خالی بگذارید.',
        fields: [{ name: 'volume_gb', label: 'حجم کل (گیگابایت)', type: 'number', cast: 'float', required: true, attrs: 'min="0" step="any"' },
          { name: 'expires_at', label: 'تاریخ پایان اعتبار (میلادی)', type: 'date', cast: 'date' },
          { name: 'note', label: 'توضیحات', type: 'textarea', full: true, max: 500 }],
        onSubmit: async (body, m) => { body.expires_at = body.expires_at || ''; await api(`/vpn/users/${id}`, { method: 'PUT', body }); saved(m); } }); },
      renew: id => { const u = cache[id]; formModal({ title: `تمدید ${u.username}`, submitLabel: 'تمدید', values: { volume_gb: u.volume_bytes ? u.volume_bytes / GB : 10, duration_days: 30, reset_usage: true },
        note: 'با «ریست مصرف» حجم از صفر شمرده می‌شود و مدت از همین الان شروع می‌شود. بدون آن، مدت به انتهای اعتبار فعلی اضافه می‌شود.',
        fields: [{ name: 'volume_gb', label: 'حجم جدید (گیگابایت)', type: 'number', cast: 'float', required: true, attrs: 'min="0" step="any"', hint: '۰ = نامحدود' },
          { name: 'duration_days', label: 'مدت (روز)', type: 'number', cast: 'int', required: true, attrs: 'min="0" max="3650" step="1"', hint: '۰ = بدون انقضا' },
          { name: 'reset_usage', type: 'checkbox', label: 'مصرف', checkLabel: 'مصرف قبلی ریست شود', full: true }],
        onSubmit: async (body, m) => { await api(`/vpn/users/${id}/renew`, { method: 'POST', body }); saved(m, 'تمدید شد'); } }); },
      toggle: async id => { const u = cache[id]; await api(`/vpn/users/${id}/toggle`, { method: 'POST', body: { enabled: !u.is_enabled } }); toast(u.is_enabled ? 'کاربر غیرفعال شد' : 'کاربر فعال شد'); S.reload(); },
      kick: async id => { const r = await api(`/vpn/users/${id}/kick`, { method: 'POST' }); toast(r.killed ? 'اتصال قطع شد' : 'کاربر الان وصل نیست'); S.reload(); },
      reset: async id => { if (!(await confirmBox(`مصرف «${cache[id].username}» صفر شود؟`, 'ریست'))) return; await api(`/vpn/users/${id}/reset-usage`, { method: 'POST' }); toast('مصرف صفر شد'); S.reload(); },
      del: async id => { if (!(await confirmBox(`«${cache[id].username}» حذف و گواهی‌اش برای همیشه باطل شود؟ این عمل قابل بازگشت نیست.`))) return; await api(`/vpn/users/${id}`, { method: 'DELETE' }); toast('کاربر حذف شد'); S.reload(); },
    }),
  });
}

/* ---------- online ---------- */
async function onlinePage(silent) {
  const my = S.nav;
  const d = await api('/vpn/online');
  if (my !== S.nav) return;
  const agents = d.agents || [];
  const warn = agents.filter(a => !a.reachable || !a.management).map(a =>
    `<div class="note"><b>${esc(a.server_name)}:</b> ${
      !a.reachable ? `Agent در دسترس نیست. ${esc(a.error || '')}` :
      'رابط مدیریت OpenVPN فعال نیست.'
    }</div>`
  ).join('');
  view.innerHTML = `<div class="page-head"><div><h2>کاربران آنلاین</h2><p>اتصال‌های فعال همین لحظه؛ هر ۱۰ ثانیه به‌روز می‌شود</p></div></div>${warn}
    <div class="card"><div class="table-wrap">${table([
      { label: 'کاربر', cell: u => `<b dir="ltr">${esc(u.username)}</b>` },
      { label: 'سرور', cell: u => esc(u.server_name || '—') },
      { label: 'IP کاربر', cell: u => esc(u.ip), cls: 'num' }, { label: 'IP داخلی', cell: u => esc(u.virtual_address), cls: 'num' },
      { label: 'شروع اتصال', cell: u => u.connected_at ? fmtDateTime(new Date(u.connected_at * 1000).toISOString()) : '—' },
      { label: 'مصرف این نشست', cell: u => fmtBytes(u.session_rx + u.session_tx) },
      { label: 'مصرف کل / حجم', cell: u => u.used_bytes == null ? '—' : `${fmtBytes(u.used_bytes)} / ${u.volume_bytes ? fmtBytes(u.volume_bytes) : 'نامحدود'}` },
      { label: '', cell: u => u.id ? btnAct('kick', u.id, 'قطع اتصال', 'danger') : '' }], d.items, 'الان هیچ کاربری وصل نیست.')}</div></div>`;
  S.actions = { kick: async id => { const r = await api(`/vpn/users/${id}/kick`, { method: 'POST' }); toast(r.killed ? 'اتصال قطع شد' : 'کاربر الان وصل نیست'); onlinePage(true); } };
  clearInterval(S.timer);
  S.timer = setInterval(() => { if (location.hash.startsWith('#/online') && !$('.modal-backdrop')) onlinePage(true).catch(() => {}); }, 10000);
}

/* ---------- plans ---------- */
const planFields = [
  { name: 'name', label: 'نام پلن', required: true, attrs: 'maxlength="80"', full: true },
  { name: 'volume_gb', label: 'حجم (GB)', type: 'number', cast: 'float', required: true, attrs: 'min="0" step="any"' },
  { name: 'duration_days', label: 'مدت اعتبار (روز)', type: 'number', cast: 'int', required: true, attrs: 'min="1" max="3650" step="1"' },
  { name: 'price', label: 'قیمت فروش', type: 'number', cast: 'int', required: true, attrs: 'min="0" step="1"' },
  { name: 'is_active', type: 'checkbox', label: 'وضعیت', checkLabel: 'پلن فعال است' },
  { name: 'description', label: 'توضیحات', type: 'textarea', full: true, max: 1000 },
];
function plansPage() {
  listPage('plans', {
    title: 'پلن‌ها', subtitle: 'قالب‌های آماده برای ساخت سریع کاربر (حجم، مدت و قیمت)', addLabel: 'پلن جدید', endpoint: '/plans', searchPlaceholder: 'جست‌وجوی نام پلن',
    filters: [{ name: 'active', label: 'وضعیت', options: [['', 'همه'], ['1', 'فعال'], ['0', 'غیرفعال']] }],
    columns: [
      { label: 'نام', cell: p => `${esc(p.name)}<small>${esc(p.description)}</small>` }, { label: 'حجم', cell: p => num(p.volume_gb) + ' GB', cls: 'num' },
      { label: 'مدت', cell: p => num(p.duration_days) + ' روز', cls: 'num' }, { label: 'قیمت', cell: p => money(p.price) }, { label: 'وضعیت', cell: p => activeBadge(p.is_active) },
      { label: '', cell: p => `<div class="actions">${btnAct('edit', p.id, 'ویرایش')}${isAdmin() ? btnAct('del', p.id, 'حذف', 'danger') : ''}</div>` }],
    actions: ({ cache }) => {
      const form = p => formModal({ title: p ? 'ویرایش پلن' : 'پلن جدید', fields: planFields.map(f => f.name === 'price' ? { ...f, label: `قیمت (${S.settings.currency_label})` } : f), values: p || { is_active: 1 },
        onSubmit: async (body, m) => { await api(p ? `/plans/${p.id}` : '/plans', { method: p ? 'PUT' : 'POST', body }); saved(m); } });
      return { add: () => form(null), edit: id => form(cache[id]), del: delAction('/plans', 'پلن', cache, r => r.name) };
    },
  });
}

/* ---------- dashboard ---------- */
const SRV_ST = { active: ['فعال', 'ok'], provisioning: ['در حال راه‌اندازی', 'warn'], stopped: ['متوقف', 'mute'], failed: ['ناموفق', 'bad'] };
const kpi = (icon, label, value, sub = '', cls = '', vc = '') => `<div class="stat ${cls}"><div class="stat-top"><span class="lbl">${label}</span><span class="chip-ic">${ic(icon)}</span></div><strong class="${vc}">${value}</strong><small>${sub || '&nbsp;'}</small></div>`;
async function dashboardPage(silent) {
  const my = S.nav;
  if (!silent) view.innerHTML = `<div class="grid g4">${'<div class="skel"></div>'.repeat(4)}</div><div class="grid g21" style="margin-top:16px"><div class="skel" style="height:300px"></div><div class="skel" style="height:300px"></div></div>`;
  const [d, srv, onl] = await Promise.all([api('/dashboard'), api('/vpn/servers').catch(() => ({ items: [] })), api('/vpn/online').catch(() => ({ items: [], agents: [] }))]);
  if (my !== S.nav) return;
  const u = d.users, t = d.traffic, sv = d.server, a = d.agent, servers = srv.items || [], agents = onl.agents || [];
  const activeSrv = servers.filter(x => x.status === 'active').length, agentsOk = agents.filter(x => x.reachable).length;
  const warn = !a.reachable ? `<div class="note" style="margin:0 0 16px"><b>agent روی سرور در دسترس نیست.</b> ساخت کاربر و اعمال محدودیت‌ها تا اتصال دوباره کار نمی‌کند. ${esc(a.error || '')}</div>`
    : !a.management ? '<div class="note" style="margin:0 0 16px"><b>رابط مدیریت OpenVPN فعال نیست.</b> تا فعال نشود، کاربران آنلاین و مصرف حجم شمرده نمی‌شوند؛ <b dir="ltr">enable-management.sh</b> را روی سرور اجرا کنید.</div>' : '';
  const srvList = servers.map(x => {
    const [lt, lc] = SRV_ST[x.status] || [x.status, 'mute'], ag = agents.find(g => g.server_id === x.id);
    return `<div class="mini-srv"><span class="chip-ic">${ic('servers')}</span><div><b>${esc(x.name)}</b><small><span dir="ltr">${esc(String(x.protocol).toUpperCase())} ${esc(x.port)}</span> · ${num(x.users)} کاربر${ag ? (ag.reachable ? ' · Agent متصل' : ' · Agent قطع') : ''}</small></div><span class="badge ${ag && !ag.reachable ? 'bad' : lc}">${ag && !ag.reachable ? 'قطع' : lt}</span></div>`;
  }).join('') || emptyState('سروری ثبت نشده است.', 'servers');
  view.innerHTML = `${warn}
    <div class="grid g4">
      ${kpi('users', 'کل کاربران', num(u.total), `${num(u.active)} کاربر فعال`)}
      ${kpi('online', 'آنلاین الان', num(u.online), 'اتصال‌های فعال', 'accent', 't-ok')}
      ${kpi('servers', 'سرورهای فعال', `${num(activeSrv)} <span class="unit">از ${num(servers.length)}</span>`, agents.length ? `Agent متصل: ${num(agentsOk)} از ${num(agents.length)}` : (a.reachable ? 'agent متصل' : 'agent قطع'))}
      ${kpi('traffic', 'ترافیک امروز', fmtBytes(t.today), 'از ساعت ۰۰ به وقت UTC')}
    </div>
    <div class="grid g21" style="margin-top:16px">
      <div class="card"><div class="card-head"><div><h3>${ic('traffic')}ترافیک روزانه</h3><p>۳۰ روز گذشته</p></div><span class="badge gold">${fmtBytes(t.last30)}</span></div>${areaChart(d.daily, dayLabel, 5)}</div>
      <div class="card"><div class="card-head"><div><h3>${ic('users')}وضعیت کاربران</h3><p>بر اساس وضعیت حساب</p></div></div>${donut([
        { label: 'فعال', value: u.active, color: 'var(--green)' }, { label: 'غیرفعال', value: u.disabled, color: 'var(--dim)' },
        { label: 'اتمام حجم', value: u.volume, color: 'var(--amber)' }, { label: 'منقضی‌شده', value: u.expired, color: 'var(--red)' }], 'کاربر')}</div>
    </div>
    <div class="grid g4" style="margin-top:16px">
      ${kpi('timer', 'نزدیک انقضا', num(u.expiring_soon), 'تا ۷ روز آینده', '', 't-warn')}
      ${kpi('alert', 'اتمام حجم / منقضی', num(u.volume + u.expired), `${num(u.volume)} حجم تمام · ${num(u.expired)} منقضی · ${num(u.disabled)} غیرفعال`, '', 't-bad')}
      ${kpi('traffic', 'ترافیک ۳۰ روز اخیر', fmtBytes(t.last30))}
      ${kpi('download', 'مجموع مصرف کاربران', fmtBytes(t.used_total), 'کاربران حذف‌نشده')}
    </div>
    <div class="grid g2" style="margin-top:16px">
      <div class="card"><div class="card-head"><div><h3>${ic('cpu')}منابع میزبان</h3><p>سرور اجراکننده‌ی پنل</p></div><span class="badge ${a.reachable ? 'ok' : 'bad'}">${a.reachable ? 'agent متصل' : 'agent قطع'}</span></div>
        <div class="gauges">${gauge('پردازنده', sv.cpu_percent, '')}${gauge('حافظه', sv.memory_percent, `${num(sv.memory_used_gb)} از ${num(sv.memory_total_gb)} GB`)}${gauge('دیسک', sv.disk_percent, `${num(sv.disk_used_gb)} از ${num(sv.disk_total_gb)} GB`)}</div>
        <div class="row" style="margin-top:12px"><span>زمان روشن‌بودن</span><b>${uptime(sv.uptime_seconds)}</b></div></div>
      <div class="card"><div class="card-head"><div><h3>${ic('servers')}سرورهای VPN</h3><p>وضعیت و تعداد کاربران</p></div><a href="#/servers">مشاهده همه</a></div>${srvList}</div>
    </div>
    <div class="card" style="margin-top:16px"><div class="card-head"><div><h3>${ic('activity')}آخرین فعالیت‌ها</h3><p>${isAdmin() ? 'فعالیت مدیران' : 'فعالیت شما'}</p></div><a href="#/activity">مشاهده همه</a></div>
      ${d.recent_activity.map(x => `<div class="event"><span class="event-icon">${ic('activity')}</span><div><b>${esc(ACTION_FA[x.action] || x.action)}${x.detail ? ' — ' + esc(x.detail) : ''}</b><small>${esc(x.username || 'سیستم')} · ${fmtDateTime(x.created_at)}</small></div></div>`).join('') || emptyState('فعالیتی ثبت نشده است.', 'activity')}</div>`;
  applyMeters(view); bindChartTips(view);
  clearInterval(S.timer);
  S.timer = setInterval(() => { if (location.hash.startsWith('#/dashboard') && !$('.modal-backdrop')) dashboardPage(true).catch(() => {}); }, 30000);
}

/* ---------- servers ---------- */
async function serversPage() {
  const my = S.nav;
  const [srv, onl] = await Promise.all([api('/vpn/servers'), api('/vpn/online').catch(() => ({ items: [], agents: [] }))]);
  if (my !== S.nav) return;
  const items = srv.items || [], agents = onl.agents || [], conns = onl.items || [];
  const card = x => {
    const [lt, lc] = SRV_ST[x.status] || [x.status, 'mute'], ag = agents.find(g => g.server_id === x.id);
    const agentB = !ag ? '<span class="badge mute">نامشخص</span>' : ag.reachable ? '<span class="badge ok">متصل</span>' : '<span class="badge bad">قطع</span>';
    const mgmtB = !ag || !ag.reachable ? '<span class="badge mute">نامشخص</span>' : ag.management ? '<span class="badge ok">فعال</span>' : '<span class="badge warn">غیرفعال</span>';
    return `<div class="card srv"><div class="srv-head"><span class="chip-ic">${ic('servers')}</span><div><h3>${esc(x.name)}</h3><p>${esc(x.description || '—')}</p></div><span class="badge ${lc}">${lt}</span></div>
      <div class="srv-meta"><div><small>پروتکل و پورت</small><b dir="ltr">${esc(String(x.protocol).toUpperCase())} ${esc(x.port)}</b></div><div><small>زیرشبکه</small><b dir="ltr">${esc(x.subnet)}</b></div>
        <div><small>کاربران</small><b>${num(x.users)}</b></div><div><small>آنلاین الان</small><b class="t-ok">${num(conns.filter(c => c.server_id === x.id).length)}</b></div>
        <div><small>Agent</small>${agentB}</div><div><small>رابط مدیریت</small>${mgmtB}</div></div>
      ${ag && ag.reachable === false && ag.error ? `<div class="note" style="margin:0">${esc(ag.error)}</div>` : ''}
      <div class="hint" style="margin:0">${ag && ag.updated ? 'آخرین بررسی: ' + fmtDateTime(ag.updated) + ' · ' : ''}ایجاد: ${fmtDate(x.created_at)}</div>
       ${x.remote_node_id ? `<div class="actions"><button class="btn danger small" data-act="serverRemove" data-id="${x.id}">حذف سرور خارج</button></div>` : ''}</div>`;
  };
  view.innerHTML = `<div class="page-head"><div><h2>سرورها و نودها</h2><p>وضعیت سرورهای OpenVPN، Agentها و اتصال‌های فعال؛ هر ۱۰ ثانیه به‌روز می‌شود</p></div></div>
    <div class="grid g3" style="margin-bottom:16px">
      ${kpi('servers', 'کل سرورها', num(items.length), `${num(items.filter(x => x.status === 'active').length)} سرور فعال`)}
      ${kpi('users', 'کاربران روی سرورها', num(items.reduce((n, x) => n + (x.users || 0), 0)), 'کاربران حذف‌نشده')}
      ${kpi('online', 'آنلاین الان', num(conns.length), 'مجموع همه‌ی سرورها', 'accent', 't-ok')}
    </div>
    ${items.length ? `<div class="srv-grid">${items.map(card).join('')}</div>` : `<div class="card">${emptyState('هنوز سروری ثبت نشده است.', 'servers')}</div>`}`;
  S.actions = {
    serverRemove: async id => {
      const item = items.find(x => Number(x.id) === Number(id));
      if (!(await confirmBox('سرور خارج «' + item.name + '» و سرویس اختصاصی Open-X آن حذف شود؟ ابتدا باید همه کاربران آن حذف شده باشند.', 'حذف سرور'))) return;
      await api('/vpn/servers/' + id, {method:'DELETE'});
      toast('سرور خارج حذف شد؛ سرویس‌های دیگر دست‌نخورده ماندند');
      serversPage();
    }
  };
  clearInterval(S.timer);
  S.timer = setInterval(() => { if (location.hash.startsWith('#/servers') && !$('.modal-backdrop')) serversPage().catch(() => {}); }, 10000);
}

/* ---------- BackPack ---------- */
async function backpackPage() {
  const my = S.nav;
  const data = await api('/backpack/nodes');
  const pairData = await api('/backpack/pairs');
  if (my !== S.nav) return;
  const nodes = data.items || [];
  const pairs = pairData.items || [];
  const selected = Number(new URLSearchParams(location.hash.split('?')[1] || '').get('node')) || (nodes[0]?.id || 0);
  const node = nodes.find(n => n.id === selected);
  let status = {}, tunnels = [], nodeError = '';
  if (node) {
    try {
      const pair = await Promise.all([api('/backpack/nodes/' + node.id + '/status'), api('/backpack/nodes/' + node.id + '/tunnels')]);
      status = pair[0].node || {}; tunnels = pair[1].items || [];
    } catch (e) { nodeError = e.message; }
    if (my !== S.nav) return;
  }
  const nodeCards = nodes.map(n => '<div class="card"><div class="card-head"><div><h3>' + esc(n.name) + '</h3><p dir="ltr">' + esc(n.ssh_username) + '@' + esc(n.host) + ':' + num(n.ssh_port) + '</p></div>' +
    '<span class="badge ' + (n.host_fingerprint ? 'ok' : 'warn') + '">' + (n.host_fingerprint ? 'اثر انگشت ثبت شد' : 'نیازمند اعتماد') + '</span></div>' +
    '<div class="hint">آخرین اتصال: ' + fmtDateTime(n.last_seen_at) + '</div><div class="actions" style="margin-top:12px">' +
    '<a class="btn ' + (n.id === selected ? 'primary' : 'ghost') + '" href="#/backpack?node=' + n.id + '">مدیریت نود</a>' +
    '<button class="btn ghost" type="button" data-act="check" data-id="' + n.id + '">بررسی اتصال</button>' +
    '<button class="btn ghost" type="button" data-act="applyLink" data-id="' + n.id + '">اعمال لینک ایران</button>' +
    '<button class="btn primary" type="button" data-act="vpnInstall" data-id="' + n.id + '">نصب OpenVPN</button>' +
    '<button class="btn ghost" type="button" data-act="install" data-id="' + n.id + '">نصب BackPack</button>' +
    '<button class="btn ghost" type="button" data-act="trustReset" data-id="' + n.id + '">بازنشانی اعتماد</button>' +
    '<button class="btn danger" type="button" data-act="remove" data-id="' + n.id + '">حذف</button></div></div>').join('');
  const rows = tunnels.map(t => '<tr><td><b dir="ltr">' + esc(t.name) + '</b><small>' + esc(t.kind || '—') + '</small></td><td dir="ltr">' + esc(t.service || '—') + '</td><td>' + activeBadge(t.active) + '</td><td>' + activeBadge(t.enabled) + '</td><td>' + esc(t.role || '—') + '</td><td>' + esc(t.tunnelPort || '—') + '</td><td><div class="actions">' +
    btnAct('tunnelEdit', t.name, 'ویرایش') + btnAct('start', t.name, 'شروع') + btnAct('stop', t.name, 'توقف', 'danger') + btnAct('restart', t.name, 'راه‌اندازی مجدد') + btnAct('logs', t.name, 'لاگ') + (t.role === 'client' ? btnAct('linktest', t.name, 'تست مسیر') : '') + btnAct('tunnelDelete', t.name, 'حذف', 'danger') + '</div></td></tr>').join('');
  const pairRows = pairs.map(p => '<div class="card"><div class="card-head"><div><b dir="ltr">' + esc(p.left_node + ' / ' + p.left_tunnel) + '</b><div class="hint">↔</div><b dir="ltr">' + esc(p.right_node + ' / ' + p.right_tunnel) + '</b></div><div class="actions">' +
    '<button class="btn small" data-act="pairstart" data-id="' + p.id + '">شروع هر دو</button><button class="btn small danger" data-act="pairstop" data-id="' + p.id + '">توقف هر دو</button><button class="btn small" data-act="pairrestart" data-id="' + p.id + '">راه‌اندازی مجدد</button><button class="btn small ghost" data-act="pairlogs" data-id="' + p.id + '">لاگ‌ها</button><button class="btn small danger" data-act="unpair" data-id="' + p.id + '">لغو جفت</button></div></div></div>').join('');
  view.innerHTML = '<div class="page-head"><div><h2>مدیریت ناوگان BackPack</h2><p>ثبت چند نود با اتصال مستقیم SSH؛ رمزها در دیتابیس به‌صورت رمزنگاری‌شده نگهداری می‌شوند.</p></div>' +
    '<div class="actions"><button class="btn primary" type="button" data-act="deploy">' + ic('plus') + 'ساخت تونل ایران ↔ خارج</button><button class="btn ghost" type="button" data-act="add">افزودن نود</button></div></div>' +
    '<div class="note" style="margin-bottom:16px"><b>نکته امنیتی:</b> برای اتصال، پنل به حساب SSH نود دسترسی دارد. دسترسی root فقط روی سرورهایی بدهید که به پنل اعتماد دارید. اثرانگشت کلید میزبان در اولین اتصال ثبت و در اتصال‌های بعدی کنترل می‌شود؛ پیش از اولین اتصال، هویت سرور را از مسیر مستقل بررسی کنید.</div>' +
    (nodes.length ? '<div class="grid g2" style="margin-bottom:16px">' + nodeCards + '</div>' : '<div class="card" style="margin-bottom:16px">' + emptyState('هنوز نود BackPack ثبت نشده است.', 'servers') + '</div>') +
    '<div class="card" style="margin-bottom:16px"><div class="card-head"><div><h3>جفت‌کردن تونل‌ها</h3><p>اتصال مدیریتی دو تونل موجود؛ تنظیمات و کانفیگ سرورها تغییر نمی‌کند.</p></div><button class="btn primary" data-act="pairadd" ' + (nodes.length < 2 ? 'disabled' : '') + '>جفت جدید</button></div>' +
    (pairs.length ? '<div class="stack">' + pairRows + '</div>' : emptyState('هنوز تونلی جفت نشده است.', 'link')) + '</div>' +
    (node && nodeError ? '<div class="card"><p class="form-error">' + esc(nodeError) + '</p><div class="actions"><button class="btn ghost" data-act="refresh">تلاش دوباره</button></div></div>' :
     node ? '<div class="grid g3" style="margin-bottom:16px">' + kpi('servers', 'نام میزبان', esc(status.hostname || node.name), esc(status.distro || status.os || node.host)) +
      kpi('activity', 'نسخه BackPack', esc(status.version || '—'), esc(status.arch || '')) +
      kpi('online', 'وضعیت نود', 'متصل', 'CPU ' + num(status.cpuPercent) + '٪ · RAM ' + num(status.memPercent) + '٪', 'accent', 't-ok') + '</div>' +
      '<div class="card"><div class="card-head"><div><h3>' + ic('servers') + 'تونل‌های ' + esc(node.name) + '</h3><p>' + num(tunnels.length) + ' تونل</p></div><div class="actions"><button class="btn primary" data-act="tunnelApply">ساخت / ویرایش تونل</button><button class="btn ghost" data-act="refresh">' + ic('activity') + 'بروزرسانی</button></div></div>' +
      (tunnels.length ? '<div class="table-wrap"><table><thead><tr><th>نام</th><th>سرویس</th><th>اجرا</th><th>فعال‌سازی</th><th>نقش</th><th>پورت</th><th>عملیات</th></tr></thead><tbody>' + rows + '</tbody></table></div>' : emptyState('هیچ تونلی در این نود پیدا نشد.', 'servers')) + '</div>' :
      '<div class="card">' + emptyState('برای مشاهده تونل‌ها یک نود را انتخاب کنید.', 'servers') + '</div>');
  const reload = () => backpackPage().catch(e => toast(e.message, 'error'));
  S.actions = {
    deploy: async () => {
      if (nodes.length < 2) return toast('ابتدا دو نود اضافه کنید: یکی سرور ایران و یکی سرور خارج', 'error');
      const vpn = ((await api('/vpn/servers')).items || []).filter(v => v.remote_node_id);
      const opts = nodes.map(n => [String(n.id), n.name + ' (' + n.host + ')']);
      formModal({title:'ساخت تونل ایران ↔ خارج',submitLabel:'ساخت و تست تونل',wide:true,
        note:'پنل هر دو سمت را می‌سازد، BackPack را در صورت نیاز نصب می‌کند و فقط وقتی اتصال واقعاً برقرار شد آن را ثبت می‌کند. این کار ممکن است چند دقیقه طول بکشد.',
        fields:[
          {name:'name',label:'نام تونل',required:true,attrs:'maxlength="36" dir="ltr"'},
          {name:'iran_node_id',label:'سرور ایران',type:'select',cast:'int',options:opts},
          {name:'kharej_node_id',label:'سرور خارج',type:'select',cast:'int',options:opts},
          {name:'transport',label:'نوع انتقال',type:'select',options:[['tcpmux','TCP Mux (پیشنهادی)'],['tcp','TCP'],['wsmux','WebSocket Mux'],['wssmux','WebSocket TLS Mux'],['ws','WebSocket'],['wss','WebSocket TLS'],['stealth','Stealth'],['kcp','KCP'],['quic','QUIC'],['udp','UDP (فقط ترافیک UDP)'],['pck','PCK'],['xdi','XDi']]},
          {name:'tunnel_port',label:'پورت تونل',type:'number',cast:'int',required:true,attrs:'min="1" max="65535"'},
          {name:'iran_address',label:'IP عمومی سرور ایران',attrs:'dir="ltr"',hint:'خالی = همان آدرس SSH نود ایران'},
          {name:'vpn_server_id',label:'انتشار سرور VPN',type:'select',cast:'int',options:[['0','— هیچ —'], ...vpn.map(v => [String(v.id), v.name + ' (' + v.port + '/' + v.protocol + ')'])],hint:'کانفیگ‌های جدید کاربران به IP ایران وصل می‌شوند'},
          {name:'public_port',label:'پورت کاربران روی ایران',type:'number',cast:'int',attrs:'min="1" max="65535"',hint:'خالی = همان پورت VPN'},
          {name:'ports',label:'پورت‌های دیگر',attrs:'dir="ltr" placeholder="443,8443=2096"',hint:'اگر سرور VPN انتخاب کرده‌اید، اختیاری است'},
          {name:'carry_udp',type:'checkbox',label:'UDP',checkLabel:'عبور UDP از پورت‌ها (برای VPN روی UDP خودکار است)'},
          {name:'preset',label:'پروفایل عملکرد',type:'select',options:[['balance','متعادل'],['turbo','توربو'],['aggressive','تهاجمی'],['throughput','بیشترین گذردهی (فقط KCP)']]}
        ],
        values:{transport:'tcpmux',tunnel_port:3080,preset:'balance',iran_node_id:String(nodes[0].id),kharej_node_id:String(nodes[1].id)},
        onSubmit:async(p,m)=>{p.public_port=p.public_port||0;const r=await api('/backpack/tunnels/deploy',{method:'POST',body:p});m.close();toast(r.public_endpoint ? 'تونل وصل شد. آدرس کاربران: ' + r.public_endpoint : 'تونل با موفقیت وصل شد');reload();}
      });
    },
    install: async id => {toast('در حال بررسی و نصب BackPack…');const r=await api('/backpack/nodes/'+id+'/install',{method:'POST'});toast(r.installed_now?'BackPack نصب شد':'BackPack از قبل نصب است ('+r.version+')');reload();},
    trustReset: async id => {if(!await confirmBox('فقط اگر سرور را دوباره نصب کرده‌اید ادامه دهید. اثر انگشت SSH بازنشانی شود؟','بازنشانی'))return;await api('/backpack/nodes/'+id+'/trust-reset',{method:'POST'});toast('اثر انگشت در اتصال بعدی دوباره ثبت می‌شود');reload();},
    tunnelDelete: async name => {if(!await confirmBox('تونل «'+name+'» از سرور حذف شود؟ اگر جفت شده باشد، سمت مقابل هم حذف می‌شود.'))return;await api('/backpack/nodes/'+node.id+'/tunnels/'+encodeURIComponent(name),{method:'DELETE',query:{both:'true'}});toast('تونل حذف شد');reload();},
    add: () => formModal({ title: 'افزودن نود BackPack', submitLabel: 'اتصال و ثبت نود', note: 'اگر BackPack نصب نباشد، پنل نسخه رسمی v2.0.0 را از GitHub روی نود نصب می‌کند. رمز SSH به‌صورت رمزنگاری‌شده ذخیره می‌شود.',
      fields: [{name:'name',label:'نام نود',required:true,attrs:'maxlength="64" dir="ltr"'},{name:'host',label:'IP یا دامنه',required:true,attrs:'maxlength="253" dir="ltr"'},{name:'ssh_port',label:'پورت SSH',type:'number',required:true},{name:'ssh_username',label:'نام کاربری SSH',required:true,attrs:'dir="ltr"'},{name:'password',label:'رمز SSH',type:'password',required:true,attrs:'autocomplete="new-password" dir="ltr"'},{name:'install_if_missing',type:'checkbox',label:'نصب خودکار BackPack',checkLabel:'در صورت نبودن، نسخه رسمی v2.0.0 نصب شود'}],
      values:{ssh_port:22,ssh_username:'root',install_if_missing:true}, onSubmit:async(p,m)=>{p.ssh_port=Number(p.ssh_port);const result=await api('/backpack/nodes',{method:'POST',body:p});m.close();toast(result.installed?'نود متصل و BackPack نصب شد':'نود با موفقیت متصل شد');reload();}}),
    check: async id => {await api('/backpack/nodes/'+id+'/check',{method:'POST'});toast('اتصال نود موفق بود');reload();},
    applyLink: id => {
      const n = nodes.find(x => Number(x.id) === Number(id));
      formModal({title:'اعمال Setup Link روی ' + n.name,submitLabel:'اعمال لینک روی سرور خارج',wide:true,
        note:'این کار لینک ساخته‌شده روی سرور ایران را از طریق SSH روی همین نود خارج اعمال می‌کند و ممکن است تونل هم‌نام را به‌روزرسانی کند. لینک شامل اطلاعات محرمانه اتصال است؛ فقط لینک مورد اعتماد خودت را وارد کن.',
        fields:[{name:'setup_link',label:'Setup Link سرور ایران',type:'textarea',required:true,max:4096,hint:'لینک باید با backpack:// شروع شود.'}],
        onSubmit:async(p,m)=>{const r=await api('/backpack/nodes/'+id+'/setup-link',{method:'POST',body:p});m.close();toast('Setup Link روی نود اعمال شد');if(r.output)openModal('گزارش اعمال Setup Link','<pre dir="ltr" style="white-space:pre-wrap;max-height:55vh;overflow:auto">'+esc(r.output)+'</pre>',{wide:true});reload();}
      });
    },
    vpnInstall: id => {
      const n = nodes.find(x => Number(x.id) === Number(id));
      formModal({title:'نصب سرور VPN روی ' + n.name,submitLabel:'نصب OpenVPN و اتصال Agent',note:'این عملیات روی نود خارج OpenVPN و Agent نصب می‌کند. اگر OpenVPN از قبل روی این سرور نصب باشد، برای جلوگیری از بازنویسی متوقف می‌شود. پورت در صورت اشغال به‌صورت خودکار تغییر می‌کند.',
        fields:[
          {name:'name',label:'نام سرور',required:true,attrs:'maxlength="64" dir="ltr"'},
          {name:'port',label:'پورت پیشنهادی',type:'number',required:true,attrs:'min="1024" max="65535"'},
          {name:'protocol',label:'پروتکل',type:'select',options:[['udp','UDP'],['tcp','TCP']]},
          {name:'subnet',label:'زیرشبکه VPN',required:true,attrs:'dir="ltr"'}
        ],
        values:{name:n.name.slice(0,59) + '-vpn',port:1195,protocol:'udp',subnet:'10.9.0.0/24'},
        onSubmit:async(p,m)=>{p.node_id=id;p.port=Number(p.port);const r=await api('/vpn/servers/remote',{method:'POST',body:p});m.close();toast('سرور VPN نصب شد؛ پورت ' + r.port + ' را در فایروال ارائه‌دهنده باز کنید');location.hash='#/servers';}
      });
    },
    remove: async id => {const n=nodes.find(x=>x.id===Number(id));if(await confirmBox('نود «'+n.name+'» از پنل حذف شود؟ تونل‌های روی سرور دست‌نخورده می‌مانند.')){await api('/backpack/nodes/'+id,{method:'DELETE'});toast('نود از پنل حذف شد');location.hash='#/backpack';}},
    tunnelApply: () => formModal({title:'ساخت یا ویرایش تونل BackPack',submitLabel:'اعمال تنظیمات روی نود',wide:true,note:'این فرم تونل معکوس می‌سازد یا تنظیمات تونل هم‌نام را به‌روزرسانی می‌کند. برای جفت واقعی، سمت سرور و کلاینت را روی دو نود جداگانه با نام و توکن یکسان بسازید. پورت مقصد فقط در سمت سرور وارد می‌شود.',
      fields:[
        {name:'name',label:'نام تونل',required:true,attrs:'maxlength="40" dir="ltr"'},
        {name:'role',label:'نقش این نود',type:'select',options:[['server','سرور (Iran)'],['client','کلاینت (Kharej)']]},
        {name:'transport',label:'نوع انتقال',type:'select',options:[['tcp','TCP'],['tcpmux','TCP Mux'],['udp','UDP'],['kcp','KCP'],['ws','WebSocket'],['wss','WebSocket TLS'],['wsmux','WebSocket Mux'],['wssmux','WebSocket TLS Mux'],['quic','QUIC'],['pck','PCK'],['xdi','XDi'],['stealth','Stealth']]},
        {name:'tunnel_port',label:'پورت تونل',required:true,attrs:'dir="ltr" placeholder="مثلاً 443"'},
        {name:'token',label:'توکن مشترک',required:true,attrs:'minlength="16" dir="ltr" autocomplete="off"'},
        {name:'carry_udp',type:'checkbox',label:'UDP',checkLabel:'عبور UDP از پورت‌ها (فقط سمت سرور)'},
        {name:'server_addr',label:'آدرس سرور (فقط سمت کلاینت)',attrs:'dir="ltr" placeholder="IP یا دامنه سرور ایران"'},
        {name:'ports',label:'پورت‌های مقصد (فقط سمت سرور)',attrs:'dir="ltr" placeholder="مثلاً 80,443"'},
        {name:'preset',label:'پروفایل عملکرد',type:'select',options:[['balance','متعادل'],['turbo','توربو'],['aggressive','تهاجمی'],['throughput','بیشترین گذردهی (KCP)']]}
      ],
      values:{role:'server',transport:'tcp',preset:'balance'},
      onSubmit:async(p,m)=>{const r=await api('/backpack/nodes/'+node.id+'/tunnels',{method:'POST',body:p});m.close();toast(r.result.created?'تونل ساخته شد':'تنظیمات تونل به‌روزرسانی شد');reload();}
    }),
    tunnelEdit: async name => {
      const current = await api('/backpack/nodes/' + node.id + '/tunnels/' + encodeURIComponent(name) + '/settings');
      const values = {
        name: current.name || name,
        role: current.role || 'server',
        transport: current.transport || 'tcp',
        tunnel_port: current.tunnelPort || '',
        server_addr: current.serverHost || '',
        ports: Array.isArray(current.ports) ? current.ports.join(',') : '',
        preset: current.preset || 'balance',
        carry_udp: !!current.tune?.acceptUDP,
        token: ''
      };
      formModal({title:'ویرایش تونل ' + name,submitLabel:'اعمال تغییرات',wide:true,
        note:'تغییر انتقال، پورت تونل یا توکن باید در سمت مقابل هم اعمال شود، وگرنه اتصال قطع می‌شود. برای ساخت دوباره هر دو سمت، تونل را حذف و از «ساخت تونل ایران ↔ خارج» استفاده کنید.',
        fields:[
          {name:'name',label:'نام تونل',required:true,attrs:'maxlength="40" dir="ltr"'},
          {name:'role',label:'نقش این نود',type:'select',options:[['server','سرور (Iran)'],['client','کلاینت (Kharej)']]},
          {name:'transport',label:'نوع انتقال',type:'select',options:[['tcp','TCP'],['tcpmux','TCP Mux'],['udp','UDP'],['kcp','KCP'],['ws','WebSocket'],['wss','WebSocket TLS'],['wsmux','WebSocket Mux'],['wssmux','WebSocket TLS Mux'],['quic','QUIC'],['pck','PCK'],['xdi','XDi'],['stealth','Stealth']]},
          {name:'tunnel_port',label:'پورت تونل',required:true,attrs:'dir="ltr"'},
          {name:'token',label:'توکن مشترک',attrs:'minlength="16" dir="ltr" autocomplete="off"',hint:'خالی = توکن فعلی حفظ می‌شود'},
          {name:'carry_udp',type:'checkbox',label:'UDP',checkLabel:'عبور UDP از پورت‌ها (فقط سمت سرور)'},
          {name:'server_addr',label:'آدرس سرور (فقط سمت کلاینت)',attrs:'dir="ltr"'},
          {name:'ports',label:'پورت‌های مقصد (فقط سمت سرور)',attrs:'dir="ltr"'},
          {name:'preset',label:'پروفایل عملکرد',type:'select',options:[['balance','متعادل'],['turbo','توربو'],['aggressive','تهاجمی'],['throughput','بیشترین گذردهی (فقط KCP)']]}
        ],
        values,
        onSubmit:async(p,m)=>{const r=await api('/backpack/nodes/'+node.id+'/tunnels',{method:'POST',body:p});m.close();toast(r.result.created?'تونل ساخته شد':'تنظیمات تونل به‌روزرسانی شد');reload();}
      });
    },
    pairadd: () => {
      const opts = nodes.map(n => [String(n.id), n.name + ' — ' + n.host]);
      formModal({title:'جفت‌کردن دو تونل موجود',submitLabel:'ثبت جفت',note:'این کار فقط ارتباط مدیریتی را ثبت می‌کند. ابتدا هر دو تونل باید جداگانه روی نودها ساخته شده باشند.',
        fields:[{name:'left_node_id',label:'نود اول',type:'select',cast:'int',options:opts,required:true},{name:'left_tunnel',label:'نام تونل اول',required:true,attrs:'dir="ltr"'},{name:'right_node_id',label:'نود دوم',type:'select',cast:'int',options:opts,required:true},{name:'right_tunnel',label:'نام تونل دوم',required:true,attrs:'dir="ltr"'}],
        values:{left_node_id:String(node?.id||nodes[0]?.id),right_node_id:String(nodes[1]?.id||nodes[0]?.id)},
        onSubmit:async(p,m)=>{await api('/backpack/pairs',{method:'POST',body:p});m.close();toast('دو تونل جفت شدند');reload();}});
    },
    unpair: async id => {if(await confirmBox('فقط ارتباط مدیریتی این جفت حذف شود؟ تونل‌ها روی سرورها باقی می‌مانند.')){await api('/backpack/pairs/'+id,{method:'DELETE'});toast('جفت حذف شد');reload();}},
    pairstart: async id => {const r=await api('/backpack/pairs/'+id+'/start',{method:'POST'});toast(r.ok?'هر دو تونل شروع شدند':'یکی از دو سمت ناموفق بود',r.ok?'success':'error');reload();},
    pairstop: async id => {if(!await confirmBox('هر دو سمت تونل متوقف شوند؟'))return;const r=await api('/backpack/pairs/'+id+'/stop',{method:'POST'});toast(r.ok?'هر دو تونل متوقف شدند':'یکی از دو سمت ناموفق بود',r.ok?'success':'error');reload();},
    pairrestart: async id => {const r=await api('/backpack/pairs/'+id+'/restart',{method:'POST'});toast(r.ok?'هر دو تونل راه‌اندازی شدند':'یکی از دو سمت ناموفق بود',r.ok?'success':'error');reload();},
    pairlogs: async id => {
      const [left,right] = await Promise.all([api('/backpack/pairs/'+id+'/logs?side=left'),api('/backpack/pairs/'+id+'/logs?side=right')]);
      openModal('لاگ هر دو سمت تونل','<h4>سمت اول</h4><pre dir="ltr" style="white-space:pre-wrap;max-height:35vh;overflow:auto">'+esc(left.text||'بدون لاگ')+'</pre><h4>سمت دوم</h4><pre dir="ltr" style="white-space:pre-wrap;max-height:35vh;overflow:auto">'+esc(right.text||'بدون لاگ')+'</pre>',{wide:true});
    },
    logs: async name => {const r=await api('/backpack/nodes/'+node.id+'/tunnels/'+encodeURIComponent(name)+'/logs');openModal('لاگ '+name,'<pre dir="ltr" style="white-space:pre-wrap;max-height:65vh;overflow:auto">'+esc(r.text||'لاگی ثبت نشده است.')+'</pre>',{wide:true});},
    linktest: async name => {const r=await api('/backpack/nodes/'+node.id+'/tunnels/'+encodeURIComponent(name)+'/linktest',{method:'POST'});openModal('نتیجه تست مسیر','<pre dir="ltr" style="white-space:pre-wrap">'+esc(JSON.stringify(r,null,2))+'</pre>');},
    refresh: reload,
    start: async name => {await api('/backpack/nodes/'+node.id+'/tunnels/'+encodeURIComponent(name)+'/start',{method:'POST'});toast('تونل شروع شد');reload();},
    stop: async name => {if(!await confirmBox('تونل «'+name+'» متوقف شود؟'))return;await api('/backpack/nodes/'+node.id+'/tunnels/'+encodeURIComponent(name)+'/stop',{method:'POST'});toast('تونل متوقف شد');reload();},
    restart: async name => {if(!await confirmBox('تونل «'+name+'» مجدداً راه‌اندازی شود؟'))return;await api('/backpack/nodes/'+node.id+'/tunnels/'+encodeURIComponent(name)+'/restart',{method:'POST'});toast('درخواست راه‌اندازی مجدد ارسال شد');reload();},
  };
}
/* ---------- activity ---------- */
async function activityPage() {
  const my = S.nav;
  const admins = isAdmin() ? await api('/admins') : [];
  if (my !== S.nav) return;
  listPage('activity', {
    title: 'گزارش فعالیت', subtitle: isAdmin() ? 'ثبت همه عملیات حساس مدیران (Audit Log)' : 'فعالیت‌های حساب شما', endpoint: '/activity', searchPlaceholder: 'جست‌وجو در نوع یا شرح فعالیت',
    filters: isAdmin() ? [{ name: 'username', label: 'مدیر', options: [['', 'همه مدیران'], ...admins.map(a => [a.username, a.display_name ? `${a.display_name} (${a.username})` : a.username])] }] : [],
    columns: [{ label: 'زمان', cell: a => fmtDateTime(a.created_at) }, { label: 'مدیر', cell: a => esc(a.username || 'سیستم') },
      { label: 'عملیات', cell: a => `<span class="badge ${/failed|deleted|blocked/.test(a.action) ? 'bad' : /created|renewed|enabled|success|bootstrap/.test(a.action) ? 'ok' : 'mute'}">${esc(ACTION_FA[a.action] || a.action)}</span>` }, { label: 'شرح', cell: a => esc(a.detail) }, { label: 'IP', cell: a => esc(a.ip || '—'), cls: 'num' }],
    actions: () => ({}),
  });
}

/* ---------- admins ---------- */
async function adminsPage() {
  const my = S.nav;
  const list = await api('/admins');
  if (my !== S.nav) return;
  const byId = Object.fromEntries(list.map(a => [a.id, a]));
  view.innerHTML = `<div class="page-head"><div><h2>مدیران</h2><p>حساب‌ها، نقش‌ها و دسترسی‌ها</p></div><button class="btn primary" type="button" data-act="add">${ic('plus')}مدیر جدید</button></div>
    <div class="card"><div class="table-wrap">${table([
      { label: 'کاربر', cell: a => `${esc(a.display_name || a.username)}<small>${esc(a.username)}</small>` }, { label: 'نقش', cell: a => `<span class="badge ${a.role === 'admin' ? 'warn' : 'mute'}">${ROLE_FA[a.role]}</span>` },
      { label: 'وضعیت', cell: a => activeBadge(a.is_active) }, { label: 'آخرین ورود', cell: a => fmtDateTime(a.last_login_at) }, { label: 'تاریخ ایجاد', cell: a => fmtDate(a.created_at) },
      { label: 'فعالیت‌ها', cell: a => num(a.activity_count), cls: 'num' },
      { label: '', cell: a => `<div class="actions">${btnAct('edit', a.id, 'ویرایش')}${btnAct('pass', a.id, 'رمز جدید')}${a.id === S.user.id ? '' : btnAct('del', a.id, 'حذف', 'danger')}</div>` }], list)}</div>
    <div class="note"><b>اپراتور:</b> کاربر VPN می‌سازد، تمدید و ویرایش می‌کند و کانفیگ می‌دهد؛ حذف کاربر، مدیریت مدیران و تنظیمات فقط برای مدیر اصلی است. آخرین مدیر اصلی فعال قابل حذف، غیرفعال‌سازی یا تنزل نیست.</div></div>`;
  const reload = () => adminsPage().catch(e => toast(e.message, 'error'));
  const roleField = { name: 'role', label: 'نقش', type: 'select', options: [['operator', 'اپراتور'], ['admin', 'مدیر اصلی']] };
  S.actions = {
    add: () => formModal({ title: 'مدیر جدید', submitLabel: 'ساخت حساب', note: `رمز عبور حداقل ${num(12)} نویسه باشد.`,
      fields: [{ name: 'username', label: 'نام کاربری', required: true, attrs: 'maxlength="32" autocomplete="off" dir="ltr"' }, { name: 'display_name', label: 'نام نمایشی', attrs: 'maxlength="80"' },
        { name: 'password', label: 'رمز عبور', type: 'password', required: true, attrs: 'autocomplete="new-password" dir="ltr"' }, roleField], values: { role: 'operator' },
      onSubmit: async (p, m) => { await api('/admins', { method: 'POST', body: p }); m.close(); toast('مدیر ساخته شد'); reload(); } }),
    edit: id => { const a = byId[id]; formModal({ title: `ویرایش ${a.username}`, fields: [{ name: 'display_name', label: 'نام نمایشی', attrs: 'maxlength="80"' }, roleField, { name: 'is_active', type: 'checkbox', label: 'وضعیت', checkLabel: 'حساب فعال است' }], values: a,
      onSubmit: async (p, m) => { await api(`/admins/${id}`, { method: 'PUT', body: p }); m.close(); toast('ذخیره شد'); reload(); } }); },
    pass: id => formModal({ title: `رمز جدید برای ${byId[id].username}`, submitLabel: 'تغییر رمز', note: 'همه نشست‌های فعال این مدیر بسته می‌شود.',
      fields: [{ name: 'new_password', label: 'رمز عبور جدید', type: 'password', required: true, attrs: 'autocomplete="new-password" dir="ltr"' }],
      onSubmit: async (p, m) => { await api(`/admins/${id}/password`, { method: 'POST', body: p }); m.close(); toast('رمز تغییر کرد'); reload(); } }),
    del: async id => { if (await confirmBox(`حساب «${byId[id].username}» حذف شود؟`)) { await api(`/admins/${id}`, { method: 'DELETE' }); toast('مدیر حذف شد'); reload(); } },
  };
}

/* ---------- settings ---------- */
async function settingsPage() {
  const my = S.nav;
  const s = await api('/settings');
  if (my !== S.nav) return;
  Object.assign(S.settings, s);
  const tzs = (typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : ['Asia/Tehran', 'Europe/Amsterdam']).concat('UTC');
  const ro = isAdmin() ? '' : 'disabled';
  view.innerHTML = `<div class="page-head"><div><h2>تنظیمات</h2><p>ظاهر پنل، امنیت و حساب شما</p></div></div>
    <div class="grid g2">
    <div class="card"><div class="card-head"><h3>${ic('settings')}عمومی و ظاهر</h3></div>
      <form id="generalForm" class="stack">
        <div><div class="field-label">تم نمایش (فقط روی همین مرورگر)</div><div class="seg" role="group" aria-label="تم نمایش"><button type="button" data-theme-set="dark">${ic('moon')}تیره</button><button type="button" data-theme-set="light">${ic('sun')}روشن</button></div></div>
        <label>نام پنل<input name="panel_name" maxlength="60" required value="${esc(s.panel_name)}" ${ro}></label>
        <label>منطقه زمانی<input name="timezone" list="tzList" required value="${esc(s.timezone)}" ${ro}><datalist id="tzList">${tzs.map(z => `<option value="${esc(z)}">`).join('')}</datalist></label>
        <label>واحد پول<input name="currency_label" maxlength="20" required value="${esc(s.currency_label)}" ${ro}></label>
        <label>رنگ اصلی<input name="accent_color" type="color" value="${esc(normAccent(s.accent_color))}" ${ro}></label>
        <div><div class="field-label">لوگو (PNG، JPEG یا WebP؛ حداکثر ۲۰۰ کیلوبایت)</div>
          <div style="display:flex;gap:12px;align-items:center"><div class="logo-preview" id="logoPrev">${s.logo ? `<img alt="" src="${esc(s.logo)}">` : 'بدون لوگو'}</div>
          <div><input type="file" id="logoFile" accept="image/png,image/jpeg,image/webp" ${ro} style="margin:0"> ${isAdmin() ? '<button class="btn small ghost" type="button" id="logoRemove" style="margin-top:6px">حذف لوگو</button>' : ''}</div></div></div>
        ${isAdmin() ? '<button class="btn primary" type="submit">ذخیره تنظیمات</button>' : '<div class="hint">فقط مدیر اصلی می‌تواند این بخش را تغییر دهد.</div>'}
        <div class="form-error" id="generalMsg" role="status"></div></form></div>
    <div class="card"><div class="card-head"><h3>${ic('admins')}امنیت و نشست‌ها</h3></div>
      <form id="securityForm" class="stack">
        <label>مدت اعتبار نشست (ساعت)<input name="session_hours" type="number" min="1" max="72" required value="${s.session_hours}" ${ro}></label>
        <label>حداکثر تلاش ناموفق ورود<input name="max_login_attempts" type="number" min="3" max="20" required value="${s.max_login_attempts}" ${ro}></label>
        <label>مدت قفل پس از تلاش‌های ناموفق (دقیقه)<input name="lockout_minutes" type="number" min="1" max="120" required value="${s.lockout_minutes}" ${ro}></label>
        ${isAdmin() ? '<button class="btn primary" type="submit">ذخیره تنظیمات امنیتی</button>' : ''}<div class="hint">تغییر مدت نشست روی ورودهای بعدی اعمال می‌شود.</div><div class="form-error" id="securityMsg" role="status"></div></form></div>
    <div class="card"><div class="card-head"><h3>${ic('key')}تغییر رمز عبور من</h3></div>
      <form id="passForm" class="stack">
        <label>رمز فعلی<input name="current_password" type="password" autocomplete="current-password" required dir="ltr"></label>
        <label>رمز جدید (حداقل ${num(12)} نویسه)<input name="new_password" type="password" autocomplete="new-password" required dir="ltr"></label>
        <label>تکرار رمز جدید<input name="repeat" type="password" autocomplete="new-password" required dir="ltr"></label>
        <button class="btn primary" type="submit">تغییر رمز</button><div class="hint">پس از تغییر، نشست‌های دیگر این حساب بسته می‌شوند.</div><div class="form-error" id="passMsg" role="status"></div></form></div>
    <div class="card"><div class="card-head"><h3>${ic('info')}درباره نسخه‌ها</h3></div>
      <div class="row"><span>نسخه Backend</span><b dir="ltr">${esc(s.backend_version)}</b></div><div class="row"><span>نسخه Frontend</span><b dir="ltr">${FRONTEND_VERSION}</b></div>
      <div class="row"><span>روش به‌روزرسانی</span><b>دستی، پس از تهیه پشتیبان</b></div><div class="row"><span>کاربر فعلی</span><b>${esc(S.user.username)} (${ROLE_FA[S.user.role]})</b></div>
      <div class="note">پشتیبان خودکار دیتابیس پیش از هر migration در پوشه <b dir="ltr">/data/backups</b> ذخیره می‌شود. ساخت و ابطال کانفیگ‌ها از طریق سرویس openx-agent روی خود سرور انجام می‌شود؛ حجم و زمان هر کاربر را پنل اعمال می‌کند (با تأخیر حدود ۱۵ ثانیه).</div></div></div>`;
  $$('[data-theme-set]').forEach(b => b.addEventListener('click', () => setTheme(b.dataset.themeSet)));
  setTheme(document.documentElement.dataset.theme || 'dark');
  let pendingLogo;
  const msg = (id, t, ok) => { const el = $(id); el.textContent = t; el.className = ok ? 'form-ok' : 'form-error'; };
  $('#logoFile').addEventListener('change', e => {
    const f = e.target.files[0]; if (!f) return;
    if (!/^image\/(png|jpeg|webp)$/.test(f.type) || f.size > 200 * 1024) { msg('#generalMsg', 'لوگو باید PNG، JPEG یا WebP و کمتر از ۲۰۰ کیلوبایت باشد.'); e.target.value = ''; return; }
    const r = new FileReader(); r.onload = () => { pendingLogo = r.result; $('#logoPrev').innerHTML = `<img alt="" src="${r.result}">`; msg('#generalMsg', ''); }; r.readAsDataURL(f);
  });
  $('#logoRemove')?.addEventListener('click', () => { pendingLogo = ''; $('#logoPrev').textContent = 'بدون لوگو'; });
  const save = (formId, msgId, build) => $(formId).addEventListener('submit', async e => {
    e.preventDefault(); msg(msgId, '');
    if (!isAdmin()) return;
    try { await api('/settings', { method: 'PUT', body: build(e.target) }); const fresh = await api('/settings'); applyBranding(fresh); msg(msgId, 'ذخیره شد.', true); toast('تنظیمات ذخیره شد'); }
    catch (ex) { msg(msgId, ex.message); }
  });
  save('#generalForm', '#generalMsg', f => ({ panel_name: f.panel_name.value.trim(), timezone: f.timezone.value.trim(), currency_label: f.currency_label.value.trim(), accent_color: f.accent_color.value, ...(pendingLogo !== undefined ? { logo: pendingLogo } : {}) }));
  save('#securityForm', '#securityMsg', f => ({ session_hours: +f.session_hours.value, max_login_attempts: +f.max_login_attempts.value, lockout_minutes: +f.lockout_minutes.value }));
  $('#passForm').addEventListener('submit', async e => {
    e.preventDefault(); const f = e.target; msg('#passMsg', '');
    if (f.new_password.value !== f.repeat.value) return msg('#passMsg', 'تکرار رمز با رمز جدید یکسان نیست.');
    try { await api('/me/password', { method: 'POST', body: { current_password: f.current_password.value, new_password: f.new_password.value } }); f.reset(); msg('#passMsg', 'رمز تغییر کرد.', true); toast('رمز عبور تغییر کرد'); }
    catch (ex) { msg('#passMsg', ex.message); }
  });
  S.actions = {};
}

/* ---------- branding, auth, router ---------- */
function applyBranding(s) {
  Object.assign(S.settings, s);
  const accent = normAccent(S.settings.accent_color), rgb = [1, 3, 5].map(i => parseInt(accent.slice(i, i + 2), 16));
  const lum = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255;
  document.documentElement.style.setProperty('--accent', accent);
  document.documentElement.style.setProperty('--on-accent', lum > 0.55 ? '#1a1406' : '#ffffff');
  const name = S.settings.panel_name || 'Open X Panel';
  document.title = name;
  $('#brandName').textContent = name; $('#footName').textContent = name; $('#loginTitle').textContent = 'ورود به ' + name;
  for (const id of ['#brandMark', '#loginMark']) {
    const el = $(id);
    if (/^data:image\/(png|jpeg|webp);base64,/.test(S.settings.logo || '')) { el.textContent = ''; const img = document.createElement('img'); img.alt = ''; img.src = S.settings.logo; el.appendChild(img); }
    else el.textContent = name.trim().charAt(0).toUpperCase() || 'X';
  }
}
const PAGES = {
  dashboard: ['داشبورد', dashboardPage], users: ['کاربران VPN', usersPage], online: ['آنلاین‌ها', onlinePage], servers: ['سرورها', serversPage], backpack: ['BackPack', backpackPage, true], plans: ['پلن‌ها', plansPage],
  activity: ['گزارش فعالیت', activityPage], admins: ['مدیران', adminsPage, true], settings: ['تنظیمات', settingsPage],
};
const NAV = [['عملیات', ['dashboard', 'dashboard'], ['users', 'users'], ['online', 'online'], ['servers', 'servers'], ['backpack', 'servers'], ['plans', 'plans']], ['سیستم', ['activity', 'activity'], ['admins', 'admins'], ['settings', 'settings']]];
function buildNav() {
  $('#nav').innerHTML = NAV.map(([group, ...items]) => `<div class="nav-label">${group}</div>` + items.filter(([k]) => !PAGES[k][2] || isAdmin()).map(([k, i]) => `<a class="nav-item" href="#/${k}" data-nav="${k}" title="${esc(PAGES[k][0])}"><span class="ni">${ic(i)}</span><span class="label">${PAGES[k][0]}</span><span class="nav-meta" data-meta="${k}"></span></a>`).join('')).join('');
}
async function pollNav() {
  if (!S.user || document.hidden) return;
  try {
    const [d, o] = await Promise.all([api('/dashboard'), api('/vpn/online')]);
    const set = (k, text, cls = '') => { const el = $(`[data-meta="${k}"]`); if (el) { el.textContent = text; el.className = 'nav-meta ' + cls; } };
    set('users', num(d.users.total));
    set('online', d.users.online ? num(d.users.online) : '', 'live');
    const ag = o.agents || [], bad = ag.some(x => !x.reachable);
    set('servers', '', ag.length ? 'dot' + (bad ? ' bad' : '') : '');
    const el = $('[data-meta="servers"]'); if (el) el.title = bad ? 'حداقل یک Agent در دسترس نیست' : 'همه‌ی Agentها متصل‌اند';
  } catch { /* وضعیت منو اختیاری است و خطای آن نباید صفحه را مختل کند */ }
}
async function route() {
  if (!S.user) return;
  let key = location.hash.replace(/^#\//, '').split('?')[0];
  if (!PAGES[key] || (PAGES[key][2] && !isAdmin())) key = 'dashboard';
  S.nav++; clearInterval(S.timer); S.actions = {}; S.reload = null;
  $$('.nav-item').forEach(a => { const on = a.dataset.nav === key; a.classList.toggle('active', on); on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'); });
  view.style.animation = 'none'; void view.offsetWidth; view.style.animation = '';
  $('#pageTitle').textContent = PAGES[key][0];
  closeMenu();
  try { await PAGES[key][1](); $('#envPill').classList.remove('off'); }
  catch (e) { if (S.user) { view.innerHTML = `<div class="card">${emptyState(e.message, 'alert')}</div>`; toast(e.message, 'error'); $('#envPill').classList.add('off'); } }
}
function showLogin() {
  S.user = null; clearInterval(S.timer); clearInterval(S.navTimer);
  $('#shell').hidden = true; $('#authOverlay').hidden = false; $('#loginPassword').value = '';
  $$('.modal-backdrop').forEach(m => m.remove());
}
async function enterApp(me) {
  S.user = me;
  applyBranding(await api('/settings'));
  $('#userName').textContent = me.display_name || me.username; $('#userRole').textContent = ROLE_FA[me.role]; $('#userAvatar').textContent = (me.display_name || me.username).charAt(0).toUpperCase();
  $('#footVersion').textContent = `Backend ${me.version} · Frontend ${FRONTEND_VERSION}`;
  buildNav();
  $('#authOverlay').hidden = true; $('#shell').hidden = false;
  route();
  pollNav(); clearInterval(S.navTimer); S.navTimer = setInterval(pollNav, 30000);
}
const openMenu = () => { $('#sidebar').classList.add('open'); $('#scrim').classList.add('show'); };
const closeMenu = () => { $('#sidebar').classList.remove('open'); $('#scrim').classList.remove('show'); };
const mobileNav = () => matchMedia('(max-width:860px)').matches;
function setRail(on) {
  $('#shell').classList.toggle('collapsed', on);
  $('#menuToggle').setAttribute('aria-expanded', String(!on));
  try { localStorage.setItem('openx-rail', on ? '1' : '0'); } catch { /* storage unavailable */ }
}
$('#menuToggle').addEventListener('click', () => { if (mobileNav()) openMenu(); else setRail(!$('#shell').classList.contains('collapsed')); });
$('#themeToggle').addEventListener('click', () => setTheme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light'));
$('#pwToggle').addEventListener('click', () => {
  const i = $('#loginPassword'), show = i.type === 'password';
  i.type = show ? 'text' : 'password'; $('#pwToggle').innerHTML = ic(show ? 'eyeOff' : 'eye');
  $('#pwToggle').setAttribute('aria-label', show ? 'پنهان کردن رمز عبور' : 'نمایش رمز عبور');
});
/* منوی شناور عملیات ردیف‌ها: محتوای <template> کنار دکمه در یک لایه‌ی fixed باز می‌شود تا درون جدول بریده نشود */
function placeMenu(m) {
  if (!m._for.isConnected) return m.remove();
  const r = m._for.getBoundingClientRect(), w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(r.right - w, innerWidth - w - 8)) + 'px';
  m.style.top = (r.bottom + 6 + h > innerHeight - 8 ? Math.max(8, r.top - h - 6) : r.bottom + 6) + 'px';
}
document.addEventListener('click', e => {
  const trigger = e.target.closest('[data-menu]'), open = $('.menu');
  const same = !!(open && trigger && open._for === trigger);
  open?.remove();
  if (!trigger || same) return;
  const tpl = $('template', trigger.parentElement); if (!tpl) return;
  const m = document.createElement('div'); m.className = 'menu'; m.setAttribute('role', 'menu'); m._for = trigger;
  m.appendChild(tpl.content.cloneNode(true)); document.body.appendChild(m); placeMenu(m);
});
const replaceMenus = () => $$('.menu').forEach(placeMenu);
window.addEventListener('scroll', replaceMenus, true);
window.addEventListener('resize', replaceMenus);
document.addEventListener('keydown', e => { if (e.key === 'Escape') { $$('.menu').forEach(m => m.remove()); closeMenu(); } });
$('#scrim').addEventListener('click', closeMenu);
window.addEventListener('hashchange', route);
document.addEventListener('click', e => {
  const b = e.target.closest('[data-act]');
  if (!b || b.closest('.modal-backdrop')) return;
  const fn = S.actions[b.dataset.act];
  if (fn) { e.preventDefault(); guard(fn)(b.dataset.id, b); }
});
$('#loginForm').addEventListener('submit', async e => {
  e.preventDefault();
  const msg = $('#loginMessage'), btn = $('button[type=submit]', e.target);
  msg.textContent = 'در حال بررسی...'; btn.disabled = true;
  try {
    await api('/login', { method: 'POST', body: { username: $('#loginUsername').value, password: $('#loginPassword').value } });
    msg.textContent = ''; await enterApp(await api('/me'));
  } catch (err) { msg.textContent = err.message; }
  finally { btn.disabled = false; }
});
$('#logoutButton').addEventListener('click', async () => { try { await api('/logout', { method: 'POST' }); } catch { /* already out */ } showLogin(); });

$$('[data-ic]').forEach(el => { el.innerHTML = ic(el.dataset.ic); });
setTheme(document.documentElement.dataset.theme || 'dark');
try { setRail(localStorage.getItem('openx-rail') === '1'); } catch { /* storage unavailable */ }
(async function boot() {
  try { applyBranding(await api('/branding')); } catch { /* keep defaults */ }
  try { await enterApp(await api('/me')); } catch { showLogin(); }
})();
})();
