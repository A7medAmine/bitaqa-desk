const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)], app = $('#app');
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt() + ';');
const abc = new Intl.Collator();
let P, tab = 'scan', seen = '', editing = null; // P: places and card layout, only while unlocked
let back = null; addEventListener('focus', () => back && back()); // returning from the website: show what it added

async function api(path, method = 'GET', body) {
  const raw = body instanceof Blob, r = await fetch('/api/' + path, { method, body: raw ? body : body && JSON.stringify(body) }), j = await r.json();
  if (!r.ok) { if (r.status === 403 && j.error === 'Locked') gate(true); throw Error(j.error); }
  return j;
}
let tt; function toast(m) { const t = $('#toast'); t.textContent = m; t.hidden = false; clearTimeout(tt); tt = setTimeout(() => t.hidden = true, 3500); }
const safe = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message === 'Failed to fetch' ? 'Bitaqa Desk is not running. Start it again.' : e.message); } };
const dmy = s => /^\d{4}-\d\d-\d\d$/.test(s || '') ? s.split('-').reverse().join('/') : (s || '');
const iso = s => { // 04031998, 4/3/1998, 04.03.1998
  const m = s.trim().match(/^(\d{1,2})[\/.\- ](\d{1,2})[\/.\- ](\d{4})$/) || s.trim().match(/^(\d\d)(\d\d)(\d{4})$/);
  return m ? `${m[3]}-${m[2].padStart(2, 0)}-${m[1].padStart(2, 0)}` : s.trim();
};
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
const expired = d => d && d < today();
const icon = n => `<svg aria-hidden="true"><use href="/static/icons.svg#${n}"/></svg>`;
const count = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;

// ---- the form ----
// [field, label, kind, where it is printed on the card]. Two in one entry share a column.
const CARD = [
  ['last_name_fr', 'Nom', '', 'names'], ['last_name_ar', 'اللقب', 'ar', 'last_name_ar'],
  ['first_name_fr', 'Prénom', '', 'names'], ['first_name_ar', 'الاسم', 'ar', 'first_name_ar'],
  ['nin', 'NIN', '', 'nin'], ['card_number', 'Card number', '', 'card_number'],
  ['birth_date', 'Born on', 'date', 'birth_date'], [['sex', 'Sex', 'sex', 'sex'], ['blood_type', 'Blood type', '', 'blood_type']],
  ['birth_wilaya', 'Birth wilaya', 'wilaya', 'birth_place_ar'], ['birth_commune', 'Birth commune', 'commune', 'birth_place_ar'],
  ['issue_date', 'Issued on', 'date', 'issue_date'], ['expiry_date', 'Expires on', 'date', 'expiry_date'],
  ['issuing_authority', 'Issued by', 'ar', 'issuing_authority'], ['birth_act', 'Birth act no.', '', 'nin']];
const MORE = [
  ['Contact', [['phone', 'Phone'], ['email', 'Email']]],
  ['Home', [['res_wilaya', 'Wilaya', 'wilaya'], ['res_commune', 'Commune', 'commune'], ['address', 'Address', 'wide']]],
  ['Parents', [['father_first_fr', 'Prénom du père'], ['father_first_ar', 'اسم الأب', 'ar'], ['mother_last_fr', 'Nom de la mère'], ['mother_last_ar', 'لقب الأم', 'ar'], ['mother_first_fr', 'Prénom de la mère'], ['mother_first_ar', 'اسم الأم', 'ar']]],
  ['Other', [['family_status', 'Family situation', 'family'], ['profession', 'Profession'], ['notes', 'Notes', 'wide']]]];
const ALL = [...CARD.flatMap(x => Array.isArray(x[0]) ? x : [x]), ...MORE.flatMap(([, f]) => f)];

const options = (list, v) => '<option value=""></option>' + list.map(([c, n]) => `<option value="${c}" ${String(c) === String(v ?? '') ? 'selected' : ''}>${esc(n)}</option>`).join('');
const wilayas = v => options(P.wilayas.map(w => [w.code, `${String(w.code).padStart(2, 0)} ${w.fr} ${w.ar}`]), v);
// Wilayas 59-69 are newer than the commune list, so their communes are found under the old wilaya: show all.
const communes = (w, v) => options(P.sorted.filter(c => !w || w > 58 || c[1] == w)
  .map(c => [c[0], `${c[2]} ${c[3]}${!w || w > 58 ? ` (${c[1]})` : ''}`]), v);
function control(k, label, kind, v) {
  const name = `id="${k}" aria-label="${esc(label)}"`;
  if (kind === 'sex') return `<select ${name}>${options([['M', 'M / ذكر'], ['F', 'F / أنثى']], v[k])}</select>`;
  if (kind === 'family') return `<select ${name}>${options([['C', 'Célibataire / أعزب'], ['M', 'Marié(e) / متزوج'], ['D', 'Divorcé(e) / مطلق'], ['V', 'Veuf(ve) / أرمل']], v[k])}</select>`;
  if (kind === 'wilaya') return `<select ${name}>${wilayas(v[k])}</select>`;
  if (kind === 'commune') return `<select ${name}>${communes(v[k.replace('commune', 'wilaya')], v[k])}</select>`;
  return `<input ${name} autocomplete="off" spellcheck="false" value="${esc(kind === 'date' ? dmy(v[k]) : v[k])}" ${kind === 'date' ? 'placeholder="dd/mm/yyyy"' : ''}>`;
}
// The piece of the photo where this information is printed.
function cut(id, box, pictures, stamp) {
  if (box === 'names') return pictures.includes('names') ? `<img class="cut" alt="Name line on the back of the card" src="/api/photo/${id}/names?${stamp}">` : '';
  if (!box || !pictures.includes('front')) return '';
  let [x, y, w, h] = P.boxes[box]; y -= .008; h += .016;
  return `<span class="cut" role="img" aria-label="Photo of this line" style="aspect-ratio:${(w * 856 / (h * 540)).toFixed(3)};background-image:url(/api/photo/${id}/front?${stamp});background-size:${100 / w}% ${100 / h}%;background-position:${x / (1 - w) * 100}% ${y / (1 - h) * 100}%"></span>`;
}
// Everything on one panel with two tabs; with photos, the line you are on is marked and enlarged beside it.
function form(v, checks = {}, id = '', pictures = [], buttons = '') {
  const stamp = Date.now(), seen = pictures.includes('front') || pictures.includes('names');
  const field = ([k, l, t, box]) => `<div class="f ${t === 'wide' ? 'wide' : ''} ${checks[k] ? 'look' : ''}" data-k="${k}" ${box ? `data-box="${box}"` : ''} ${t === 'ar' ? 'data-ar' : ''}><div class="name"><label for="${k}">${l}</label><button type="button" class="yes">${icon('check')}It's right</button></div>${control(k, l, t, v)}<small class="why">${esc(checks[k])}</small></div>`;
  const shot = s => pictures.includes(s) ? `<button type="button" class="shot" data-side="${s}" data-zoom="/api/photo/${id}/${s}" aria-label="Enlarge the ${s} photo"><img alt="" src="/api/photo/${id}/${s}?${stamp}">${s === 'front' ? '<i hidden></i>' : ''}</button>` : '';
  return `<div class="check ${seen ? '' : 'solo'}">${seen ? `<div class="panel viewer" data-id="${id}" data-pictures="${pictures.join(' ')}" data-stamp="${stamp}"><div class="lens"></div>${shot('front')}${shot('back')}</div>` : ''}
    <div class="panel"><div class="tabs" role="tablist"><button type="button" role="tab" data-pane="card" class="on">From the card</button><button type="button" role="tab" data-pane="extra">Extra information</button></div>
    <div class="pane" id="card">${CARD.map(x => Array.isArray(x[0]) ? `<div class="half">${x.map(field).join('')}</div>` : field(x)).join('')}</div>
    <div class="pane" id="extra" hidden>${MORE.map(([title, fields]) => `<h3>${title}</h3>${fields.map(field).join('')}`).join('')}</div>${buttons ? `<div class="foot">${buttons}</div>` : ''}</div></div>`;
}
function pane(name) { $$('.pane').forEach(x => x.hidden = x.id !== name); $$('[data-pane]').forEach(b => { b.classList.toggle('on', b.dataset.pane === name); b.setAttribute('aria-selected', b.dataset.pane === name); }); }
function look(box) { // mark and enlarge this line on the photo
  const v = $('.viewer'), at = box?.dataset.box; if (!v || !at) return;
  const pictures = v.dataset.pictures.split(' '), piece = cut(v.dataset.id, at, pictures, v.dataset.stamp), i = $('.shot i', v);
  $('.lens', v).innerHTML = piece ? `${piece}<small>${esc($('label', box).textContent)}</small>` : '<small>This side was not photographed</small>';
  if (i) { i.hidden = !P.boxes[at]; if (P.boxes[at]) { const [x, y, w, h] = P.boxes[at]; i.style.cssText = `left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%`; } }
}
const fine = box => { box.classList.remove('look'); left(); };
function left() { // how many yellow fields remain
  for (const name of ['card', 'extra']) {
    const n = $$('#' + name + ' .f.look').length, b = $(`[data-pane=${name}]`); if (!b) return;
    $('.pill', b)?.remove(); if (n) b.insertAdjacentHTML('beforeend', `<span class="pill warn">${n}</span>`);
  }
  const n = $$('.f.look').length, t = $('#todo'); if (!t) return;
  t.className = 'pill ' + (n ? 'warn' : 'good'); t.innerHTML = n ? `${icon('triangle-alert')}${n} to check` : `${icon('check')}All checked`;
}
function wire() {
  for (const p of ['birth', 'res']) $(`#${p}_wilaya`).onchange = e => { $(`#${p}_commune`).innerHTML = communes(+e.target.value, null); };
  $$('[data-pane]').forEach(b => b.onclick = () => pane(b.dataset.pane));
  $$('.f').forEach(box => {
    box.addEventListener('focusin', () => look(box));
    box.addEventListener('change', () => fine(box));
    const yes = $('.yes', box); if (yes) yes.onclick = () => { fine(box); next(); };
  });
  // Enter means "this one is right": go to the next yellow line, then to Save.
  $('form#c, form#e, form#new').addEventListener('keydown', e => {
    if (e.key !== 'Enter' || !e.target.matches('.f input, .f select')) return;
    e.preventDefault(); fine(e.target.closest('.f')); next();
  });
  // Arabic name typed or corrected: write the Latin one too, unless a person already wrote it.
  for (const k of ['last_name', 'first_name', 'father_first', 'mother_last', 'mother_first']) {
    const ar = $(`#${k}_ar`), fr = $(`#${k}_fr`), box = fr.closest('.f'); let guess = /^Guessed/.test($('.why', box).textContent) ? fr.value : null;
    ar.addEventListener('change', safe(async () => {
      if (fr.value.trim() && fr.value !== guess) return;
      const r = await api('latin', 'POST', { [k + '_ar']: ar.value }), v = r.names[k + '_fr'] || '';
      if (!fr.isConnected || fr.value.trim() && fr.value !== guess) return;
      if (v === fr.value) return;
      guess = fr.value = v; $('.why', box).textContent = r.why; box.classList.toggle('look', !!v); left();
    }));
  }
  left(); look($('.f.look[data-box]') || $('.f[data-box]'));
}
function next() { const box = $('.f.look'); if (box) reach($('input,select', box)); else $('.save')?.focus(); }
function reach(e) { pane(e.closest('.pane').id); e.focus(); }
const raw = () => Object.fromEntries(ALL.map(([k]) => [k, $('#' + k).value]));
function collect() {
  const o = {};
  for (const [k, l, t] of ALL) {
    const v = $('#' + k).value;
    o[k] = t === 'wilaya' || t === 'commune' ? (v === '' ? null : +v) : t === 'date' ? iso(v) : k === 'nin' || k === 'card_number' ? v.replace(/\s/g, '') : v.trim();
    if (t === 'date' && o[k] && !/^\d{4}(-\d\d){0,2}$/.test(o[k])) { reach($('#' + k)); throw Error(l + ': write the date like 04/03/1998'); }
  }
  if (o.nin && !/^\d{18}$/.test(o.nin)) { reach($('#nin')); throw Error(`The NIN has 18 digits, this one has ${o.nin.replace(/\D/g, '').length}`); }
  return o;
}
document.addEventListener('click', e => {
  const z = e.target.closest('[data-zoom]'), d = $('#zoom');
  if (z) { d.innerHTML = `<img alt="Card photo" src="${z.dataset.zoom}?${Date.now()}">`; d.showModal(); } else if (d.open) d.close();
});

// ---- lock screen ----
function gate(setup) {
  $('#top').hidden = true; P = null; editing = null; back = null;
  app.innerHTML = `<div class="gate"><form class="panel"><div class="logo">${icon('id-card')}<span>Bitaqa Desk</span></div>
   ${setup ? '' : '<p class="quiet">Choose a password. It encrypts every customer on this PC. Nobody can recover it, so write it down somewhere safe.</p>'}
   <input id="pw" type="password" aria-label="Password" placeholder="${setup ? 'Password' : 'Password, at least 8 characters'}" autocomplete="${setup ? 'current' : 'new'}-password" ${setup ? '' : 'minlength="8"'} required>
   ${setup ? '' : '<input id="pw2" type="password" placeholder="Type it again" aria-label="Password again" autocomplete="new-password" required>'}
   <button class="main">${setup ? 'Unlock' : 'Start'}</button></form>
   ${setup ? '' : '<div class="row"><span class="quiet">Moving from another PC or version?</span><button type="button" id="rb">Restore a backup</button><input type="file" id="rf" accept=".db" aria-label="Backup file" hidden></div>'}</div>`;
  if (!setup) {
    $('#rb').onclick = () => $('#rf').click();
    $('#rf').onchange = safe(async e => { const f = e.target.files[0]; e.target.value = ''; if (!f) return; await api('restore', 'POST', f); toast('Restored. Use the password of that backup.'); gate(true); });
  }
  $('#pw').focus();
  $('form').onsubmit = safe(async e => {
    e.preventDefault(); if (!setup && $('#pw').value !== $('#pw2').value) throw Error('The two passwords are different');
    await api(setup ? 'unlock' : 'setup', 'POST', { password: $('#pw').value }); boot();
  });
}
async function boot() { const s = await api('state'); if (!s.open) return gate(s.setup); P = await api('places'); P.sorted = P.communes.map((c, i) => [i, ...c]).sort((a, b) => abc.compare(a[2], b[2])); $('#top').hidden = false; show('scan'); }
const light = t => $$('[data-tab]').forEach(b => { b.classList.toggle('on', b.dataset.tab === t); b.toggleAttribute('aria-current', b.dataset.tab === t); });
function show(t) { tab = t; editing = null; back = null; seen = ''; light(t); scrollTo(0, 0); return safe({ scan, people, day, setup }[t])(); }
$$('[data-tab]').forEach(b => b.onclick = () => { if (editing === 'draft' && !confirm('Leave this card without saving? It stays in the Scan list.')) return; show(b.dataset.tab); });
$('#lock').onclick = safe(async () => { await api('lock', 'POST'); gate(true); });

// ---- scan ----
async function scan() {
  const [ph, all] = await Promise.all([api('phone'), api('people')]), last = all.rows.slice(0, 5); if (tab !== 'scan' || editing) return;
  const slot = (s, t, h) => `<label class="slot" id="${s}"><span>${icon('image-plus')}<strong>${t}</strong><small>${h}</small></span><input type="file" accept="image/*" ${s === 'front' ? 'multiple' : ''} aria-label="Photo of the ${s}"></label>`;
  app.innerHTML = `<div class="head"><h1>Scan a card</h1></div><div class="scan"><div>
    <div class="panel"><h2>New card</h2><div class="slots">${slot('front', 'Front', 'Click or drop the photo')}${slot('back', 'Back', 'Has the exact French name')}</div><div id="hint">Phone photos arrive here by themselves.</div></div>
    <div class="lists"><section id="drafts" class="panel" hidden></section>
    ${last.length ? `<section class="panel"><h2>Recent customers</h2><ul class="lines">${last.map(p => `<li><button class="line" data-id="${p.id}"><b>${esc(p.name)}</b><span class="grow quiet" dir="rtl" lang="ar">${esc(p.name_ar)}</span><span class="quiet">${dmy(p.birth_date)}</span>${icon('chevron-right')}</button></li>`).join('')}</ul></section>` : ''}</div></div>
    <aside class="panel pad" id="phone"></aside></div>`;
  $$('.line[data-id]').forEach(b => b.onclick = () => person(b.dataset.id));
  phone(ph, ph.seen > 0);
  let job = '';
  const read = safe(async (side, file) => {
    const box = $('#' + side); if (!file || !box) return;
    $('img', box)?.remove(); const img = new Image(); img.alt = ''; img.src = URL.createObjectURL(file); img.onerror = () => img.remove(); box.prepend(img);
    box.classList.remove('bad', 'next'); box.classList.add('busy'); $('#hint').textContent = `Reading the ${side}…`;
    try {
      const d = await api(`scan?side=${side}&job=${job}`, 'POST', file); job = d.id;
      if (!box.isConnected) return;
      if (d.sides.length === 2) return draft(d);
      $('#' + (side === 'front' ? 'back' : 'front')).classList.add('next');
      $('#hint').innerHTML = side === 'front' ? 'Now the back. <button class="plain" id="skip">Continue without it</button>' : 'Now the front. <button class="plain" id="skip">Continue without it</button>';
      $('#skip').onclick = () => draft(d);
    } catch (e) { box.classList.add('bad'); $('#hint').textContent = e.message; throw e; } finally { box.classList.remove('busy'); }
    return true;
  });
  const take = async (side, files) => { files = [...files]; if (files.length > 1) { if (await read('front', files[0])) await read('back', files[1]); } else await read(side, files[0]); };
  for (const side of ['front', 'back']) {
    const box = $('#' + side), input = $('input', box);
    input.onchange = () => { take(side, input.files); };
    box.ondragover = e => { e.preventDefault(); box.classList.add('over'); };
    box.ondragleave = () => box.classList.remove('over');
    box.ondrop = e => { e.preventDefault(); box.classList.remove('over'); take(side, e.dataTransfer.files); };
  }
  poll();
}
function phone(ph, known) { // the QR code is only needed the first time
  const box = $('#phone'); let usb = false, i = 0;
  if (known) { box.innerHTML = `<span class="pill good">${icon('smartphone')}Phone connected</span><p class="quiet" style="margin:10px 0 12px">Take the front, then the back.</p><button id="qr">Show the QR code</button>`; $('#qr').onclick = () => phone(ph, false); return; }
  const draw = () => {
    const u = usb ? ph.usb : ph.wifi[i % ph.wifi.length];
    box.innerHTML = `<h2>Phone camera</h2><div class="seg" style="margin-top:12px"><button id="wifi" class="${usb ? '' : 'on'}">Wi-Fi</button><button id="usb" class="${usb ? 'on' : ''}">USB cable</button></div>` +
      (!u ? '<p style="margin-top:12px">This PC has no Wi-Fi or network. Use the USB cable.</p>' : `<img alt="QR code for the phone page" src="${u.qr}"><p class="quiet">${usb ? 'Run usb-phone.bat first, then scan this.' : 'Scan it with the phone. The first time it warns about the certificate: tap Advanced, then Proceed.'}</p>${!usb && ph.wifi.length > 1 ? `<button class="plain" id="alt" style="white-space:normal;text-align:left;margin-top:6px">Doesn't open? Try address ${(i + 1) % ph.wifi.length + 1} of ${ph.wifi.length}</button>` : ''}`);
    $('#wifi').onclick = () => { usb = false; draw(); }; $('#usb').onclick = () => { usb = true; draw(); };
    if ($('#alt')) $('#alt').onclick = () => { i++; draw(); };
  };
  draw();
}
const sign = d => JSON.stringify([d.sides, d.fields, d.checks]);
let cur = null; // the card open on screen; if its other side arrives now, add it without losing what was typed
async function poll() {
  if (editing === 'draft' && cur) {
    const d = (await api('drafts')).find(x => x.id === cur.d.id);
    if (!d || editing !== 'draft' || d.id !== cur.d.id || sign(d) === cur.sig) return;
    const now = raw(), mine = Object.keys(now).filter(k => now[k] !== cur.start[k]), at = document.activeElement?.id;
    draft(d);
    for (const k of mine.sort((a, b) => /commune/.test(a) - /commune/.test(b))) { $('#' + k).value = now[k]; $('#' + k).dispatchEvent(new Event('change', { bubbles: true })); }
    if (at && $('#' + at)) $('#' + at).focus();
    return toast('The other side arrived');
  }
  if (tab !== 'scan' || editing || !P || !$('#drafts')) return;
  const ds = await api('drafts'), sig = JSON.stringify(ds); if (sig === seen || editing || !$('#drafts')) return; seen = sig;
  $('#drafts').hidden = !ds.length;
  $('#drafts').innerHTML = `<h2>${count(ds.length, 'card')} waiting</h2><ul class="lines">` + ds.map(d => {
    const n = Object.keys(d.checks).length, pic = s => `<span class="thumb">${d.sides.includes(s) ? `<img alt="" src="/api/photo/${d.id}/${s}">` : ''}</span>`;
    return `<li><button class="line" data-draft="${d.id}"><span class="pair">${pic('front')}${pic('back')}</span><span class="grow"><b>${esc(`${d.fields.last_name_fr || d.fields.last_name_ar || 'New card'} ${d.fields.first_name_fr || d.fields.first_name_ar || ''}`)}</b><br><span class="quiet">${d.known ? 'Returning customer. ' : ''}${d.sides.length === 2 ? '' : d.sides[0] === 'front' ? 'The back is missing. ' : 'The front is missing. '}</span></span><span class="pill ${n ? 'warn' : 'good'}">${n ? n + ' to check' : 'Ready'}</span>${icon('chevron-right')}</button></li>`;
  }).join('') + '</ul>';
  $$('[data-draft]').forEach(b => b.onclick = () => draft(ds.find(d => d.id === b.dataset.draft)));
}
let beat = 0; const tick = () => { poll().catch(() => {}); pairing(); }; // while the page is hidden, look only twice a minute
setInterval(() => { if (!document.hidden || ++beat % 20 === 0) tick(); }, 1500);
document.addEventListener('visibilitychange', () => document.hidden || tick());

function draft(d) {
  editing = 'draft'; cur = { d, sig: sign(d) }; back = null;
  const both = d.sides.length === 2, name = `${d.fields.last_name_fr || d.fields.last_name_ar || 'New card'} ${d.fields.first_name_fr || d.fields.first_name_ar || ''}`;
  app.innerHTML = `<form id="c"><div class="head"><button type="button" id="later" aria-label="Back to the scan list">${icon('arrow-left')}</button><h1>${esc(name)}</h1><span id="todo"></span><span class="grow"></span><button type="button" id="drop" class="danger">${icon('trash-2')}Delete scan</button><button class="main save">${icon('check')}Save customer</button></div>
   ${both ? '' : `<p class="panel pad" style="margin-bottom:18px">${d.sides[0] === 'front' ? 'The back is missing, so the French name is a guess. Take it now and the exact spelling appears here.' : 'The front is missing. Take it now and it appears here.'}</p>`}${form(d.fields, d.checks, d.id, d.pictures)}</form>`;
  wire(); cur.start = raw();
  scrollTo(0, 0); next();
  $('form').onsubmit = safe(async e => { e.preventDefault(); const p = await api(`drafts/${d.id}/save`, 'POST', collect()); await person(p.id); toast('Customer saved. Open the website and press Fill this page.'); });
  $('#later').onclick = () => show('scan');
  $('#drop').onclick = safe(async () => { if (confirm('Delete this scan?')) { await api('drafts/' + d.id, 'DELETE'); show('scan'); } });
}

// ---- customers ----
async function people() {
  app.innerHTML = `<div class="head"><h1>Customers</h1><span id="n" class="pill" hidden></span><span class="grow"></span><div class="find">${icon('search')}<input id="s" placeholder="Name, NIN, card number or phone" aria-label="Search customers"></div><button id="add" class="main">${icon('plus')}Add customer</button></div><div id="list" class="panel"></div>`;
  const load = safe(async () => {
    const q = $('#s').value, r = await api('people?q=' + encodeURIComponent(q)); if (!$('#list')) return;
    $('#n').hidden = !r.count; $('#n').textContent = q ? `${r.rows.length} found` : r.count;
    $('#list').innerHTML = r.rows.length ? `<table><thead><tr><th>Name</th><th></th><th>Born on</th><th>Phone</th><th>Card</th></tr></thead><tbody>${r.rows.map(p => `<tr class="go" tabindex="0" data-id="${p.id}"><td><b>${esc(p.name)}</b></td><td dir="rtl" lang="ar">${esc(p.name_ar)}</td><td>${dmy(p.birth_date)}</td><td>${esc(p.phone)}</td><td>${!p.expiry_date ? '' : expired(p.expiry_date) ? '<span class="pill bad">Expired</span>' : `<span class="pill good">Valid to ${dmy(p.expiry_date)}</span>`}</td></tr>`).join('')}</tbody></table>`
      : `<p class="none" style="padding-top:20px">${q ? 'Nobody matches.' : 'No customers yet. Scan a card, or add someone by hand.'}</p>`;
    $$('#list tr.go').forEach(t => { t.onclick = () => person(t.dataset.id); t.onkeydown = e => e.key === 'Enter' && person(t.dataset.id); });
  });
  $('#s').oninput = load; $('#s').onkeydown = e => { if (e.key === 'Enter') $('#list tr.go')?.click(); }; $('#s').focus();
  $('#add').onclick = () => {
    editing = 'new'; app.innerHTML = `<form id="new"><div class="head"><button type="button" id="later" aria-label="Back to customers">${icon('arrow-left')}</button><h1>Add a customer</h1><span class="grow"></span><button class="main save">${icon('check')}Save customer</button></div>${form({})}</form>`; wire(); $('#later').onclick = () => show('people'); $('#last_name_ar').focus();
    $('form').onsubmit = safe(async e => { e.preventDefault(); const p = await api('people', 'POST', collect()); await person(p.id); toast('Customer saved.'); });
  };
  load();
}
const person = safe(async (id, edit = false) => {
  const p = await api('people/' + id); editing = 'person'; tab = 'people'; light('people');
  const w = P.communes[p.birth_commune], facts = [['NIN', p.nin], ['Card number', p.card_number], ['Born on', dmy(p.birth_date)], ['Born in', w && w[1]], ['Birth act no.', p.birth_act], ['Phone', p.phone], ['Email', p.email], ['Card expires', dmy(p.expiry_date)], ['Address', p.address], ['Father', p.father_first_fr || p.father_first_ar], ['Mother', `${p.mother_last_fr || p.mother_last_ar || ''} ${p.mother_first_fr || p.mother_first_ar || ''}`.trim()]].filter(f => f[1]);
  const latin = `${p.last_name_fr || ''} ${p.first_name_fr || ''}`.trim(), arabic = `${p.last_name_ar || ''} ${p.first_name_ar || ''}`.trim();
  const services = `<table><tbody>${p.visits.slice().reverse().map(v => `<tr><td class="quiet">${new Date(v.at * 1e3).toLocaleString('fr-DZ', { dateStyle: 'short', timeStyle: 'short', hour12: false })}</td><td>${esc(v.service)}</td><td class="num">${v.price} DA</td><td class="num"><button class="plain danger" data-v="${v.id}" aria-label="Remove ${esc(v.service)}">${icon('trash-2')}</button></td></tr>`).join('')}</tbody></table>`;
  app.innerHTML = `<div class="head"><button type="button" id="later" aria-label="Back">${icon('arrow-left')}</button><span class="face">${esc((latin || arabic).split(/\s+/).slice(0, 2).map(w => w[0]).join(latin ? '' : ' '))}</span><div><h1>${esc(latin || arabic || 'No name')}</h1>${latin && arabic ? `<span class="quiet" lang="ar">${esc(arabic)}</span>` : ''}</div>${p.expiry_date ? expired(p.expiry_date) ? '<span class="pill bad">Card expired</span>' : '<span class="pill good">Card valid</span>' : ''}<span class="grow"></span>
    <span class="row" id="view" ${edit ? 'hidden' : ''}>${p.photos.includes('front') || p.photos.includes('back') ? `<button type="button" id="pr">${icon('printer')}Print card</button>` : ''}<button type="button" id="edit" class="main">${icon('pencil')}Edit</button></span></div>
   <div class="person" id="read" ${edit ? 'hidden' : ''}><section class="panel"><h2>Information</h2><div class="facts">${facts.map(([l, v]) => `<button type="button" data-copy="${esc(v)}" title="Copy"><small>${l}</small><b>${esc(v)}</b>${icon('copy')}</button>`).join('')}</div></section>
   <section class="panel"><h2>Services</h2><form id="v" class="service"><input id="service" list="sv" placeholder="What did you do?" aria-label="Service" required><datalist id="sv"></datalist><input id="price" type="number" min="0" step="any" placeholder="Price in DA" aria-label="Price in DA"><button class="main">${icon('plus')}Add</button></form>${p.visits.length ? services : '<p class="none">No services yet.</p>'}</section></div>
   <form id="e" ${edit ? '' : 'hidden'}>${form(p, {}, id, p.photos, `<button type="button" id="del" class="danger">${icon('trash-2')}Delete customer</button><span class="row"><button type="button" id="cancel">Cancel</button><button class="main save">Save changes</button></span>`)}</form>`;
  const openForm = on => { $('#e').hidden = !on; $('#read').hidden = $('#view').hidden = on; };
  $('#later').onclick = () => show('people'); $('#edit').onclick = () => { openForm(true); $('#last_name_fr').focus(); }; $('#cancel').onclick = () => person(id);
  wire(); scrollTo(0, 0);
  $$('[data-copy]').forEach(b => b.onclick = safe(async () => { await navigator.clipboard.writeText(b.dataset.copy); toast(`${$('small', b).textContent} copied`); }));
  $('#sv').innerHTML = JSON.parse(localStorage.services || '[]').map(s => `<option value="${esc(s)}">`).join('');
  $('#v').onsubmit = safe(async e => {
    e.preventDefault(); const s = $('#service').value.trim(); await api(`people/${id}/visit`, 'POST', { service: s, price: $('#price').value || 0 });
    localStorage.services = JSON.stringify([...new Set([s, ...JSON.parse(localStorage.services || '[]')])].slice(0, 40)); await person(id); toast('Service added');
  });
  $$('[data-v]').forEach(b => b.onclick = safe(async () => { if (confirm('Remove this service?')) { await api(`people/${id}/visit/${b.dataset.v}`, 'DELETE'); person(id); } }));
  if ($('#pr')) $('#pr').onclick = () => open('/print/' + id);
  // Send only what was changed here: the extension may have saved a phone number meanwhile.
  const first = raw(), changed = () => { const now = raw(); return Object.fromEntries(Object.entries(collect()).filter(([k]) => now[k] !== first[k])); };
  $('#e').onsubmit = safe(async e => { e.preventDefault(); await api('people/' + id, 'PUT', changed()); await person(id); toast('Changes saved'); });
  back = safe(async () => {
    if (editing !== 'person' || !$('#e') || !$('#e').hidden || $('#service').value) return; let c; try { c = changed(); } catch { return; } if (Object.keys(c).length) return;
    const n = await api('people/' + id); if (n.updated !== p.updated && editing === 'person' && !$('#service').value) person(id);
  });
  $('#del').onclick = safe(async () => { if (confirm('Delete this customer and their services? This cannot be undone.')) { await api('people/' + id, 'DELETE'); show('people'); } });
});

// ---- today ----
async function day() {
  app.innerHTML = `<div class="head"><h1>Services</h1><span class="grow"></span><input type="date" id="d" value="${today()}" style="width:auto" aria-label="Day"></div><div id="rows" class="panel"></div>`;
  const load = safe(async () => {
    const r = await api('day?d=' + $('#d').value); if (!$('#rows')) return;
    $('#rows').innerHTML = r.rows.length ? `<table><thead><tr><th>Time</th><th>Customer</th><th>Service</th><th class="num">Price</th></tr></thead><tbody>${r.rows.map(v => `<tr class="go" tabindex="0" data-id="${v.person}"><td>${new Date(v.at * 1e3).toLocaleTimeString('fr-DZ', { timeStyle: 'short', hour12: false })}</td><td>${esc(v.name)}</td><td>${esc(v.service)}</td><td class="num">${v.price} DA</td></tr>`).join('')}</tbody><tfoot><tr><td colspan="3">Total</td><td class="num">${r.total} DA</td></tr></tfoot></table>`
      : '<p class="none" style="padding-top:20px">No services on this day. Add them from a customer\'s page.</p>';
    $$('#rows .go').forEach(t => { t.onclick = () => person(t.dataset.id); t.onkeydown = e => e.key === 'Enter' && person(t.dataset.id); });
  });
  $('#d').onchange = load; load();
}

// ---- setup ----
async function setup() {
  const ph = await api('phone'); if (tab !== 'setup') return;
  const days = ph.last_backup ? Math.floor((Date.now() / 1e3 - ph.last_backup) / 86400) : null;
  app.innerHTML = `<div class="head"><h1>Setup</h1></div><div class="setup">
   <section class="panel pad stack"><h2>Browser extension</h2><p class="quiet">It fills the websites. Do this once, in Chrome, Edge or Brave.</p><ol><li>Open <code>chrome://extensions</code> and turn on Developer mode.</li><li>Press Load unpacked and choose this folder:<br><code>${esc(ph.ext_path)}</code></li><li>Click the extension's icon and press Connect. This page asks you to say yes.</li></ol><button id="of">Open the folder</button>
   <details><summary>Use the connection key instead</summary><p style="margin-top:8px"><code>${esc(ph.ext_key)}</code></p></details></section>
   <div class="stack"><section class="panel pad stack"><div class="row"><h2 class="grow">Backup</h2><span class="pill ${days === null || days > 7 ? 'warn' : 'good'}">${days === null ? 'Never saved' : days === 0 ? 'Saved today' : `${count(days, 'day')} ago`}</span></div><p class="quiet">Keep it on a USB stick. It opens only with your password.</p><a class="button main" href="/api/backup">${icon('download')}Save a backup</a></section>
   <section class="panel pad stack"><h2>Phone link</h2><p class="quiet">If someone else scanned the QR code, make a new one. The old link stops working.</p><button id="rs">${icon('refresh-cw')}Make a new link</button></section></div></div>`;
  $('.setup a').onclick = () => setTimeout(() => tab === 'setup' && setup(), 1500);
  $('#of').onclick = safe(() => api('open-extension', 'POST'));
  $('#rs').onclick = safe(async () => { await api('phone/reset', 'POST'); toast('New link ready. Scan the new QR code.'); });
}

let asked = ''; async function pairing() { // the extension wants to connect
  const bar = $('#pairbar'); if (!P) { bar.hidden = true; asked = ''; return; }
  let r; try { r = await api('pair'); } catch { return; }
  if ((r.code || '') === asked) return; asked = r.code || ''; bar.hidden = !asked; if (!asked) return;
  bar.innerHTML = `<div class="row"><span class="grow">The browser extension wants to connect. Does it show <b>${esc(asked)}</b>?</span><button class="main" id="py">Yes, connect</button><button id="pn">No</button></div>`;
  const say = yes => safe(async () => { await api('pair', 'POST', { code: asked, yes }); bar.hidden = true; toast(yes ? 'Extension connected' : 'Refused'); });
  $('#py').onclick = say(true); $('#pn').onclick = say(false);
}
safe(boot)();
