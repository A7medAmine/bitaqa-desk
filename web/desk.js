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
const dmy = s => /^\d{4}(-\d\d){0,2}$/.test(s || '') ? [...s.split('-'), 'XX', 'XX'].slice(0, 3).reverse().join('/') : (s || ''); // presumed: XX/XX/1971
const iso = s => { // 04031998, 4/3/1998, 04.03.1998, XX/XX/1971
  const p = s.trim().match(/^x{1,2}[\/.\- ]?(\d{1,2}|x{1,2})[\/.\- ]?(\d{4})$/i); if (p) return /x/i.test(p[1]) ? p[2] : `${p[2]}-${p[1].padStart(2, 0)}`;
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
  [['email', 'E-mail', 'mail'], ['email_password', 'E-mail password', 'secret']],
  ['nin', 'NIN', '', 'nin'], ['card_number', 'Card number', '', 'card_number'],
  [['birth_date', 'Born on', 'date', 'birth_date'], ['birth_presumed', 'Presumed / مفترض', 'presumed', 'birth_date']], [['sex', 'Sex', 'sex', 'sex'], ['blood_type', 'Blood type', 'blood', 'blood_type']],
  ['birth_wilaya', 'Birth wilaya', 'wilaya', 'birth_place_ar'], ['birth_commune', 'Birth commune', 'commune', 'birth_place_ar'],
  ['issue_date', 'Issued on', 'date', 'issue_date'], ['expiry_date', 'Expires on', 'date', 'expiry_date'],
  ['issuing_authority', 'Issued by', 'ar', 'issuing_authority'], ['birth_act', 'Birth act no.', '', 'nin']];
const LICENCE = [['licence_number', 'Licence number', '', 'licence'], ['licence_categories', 'Categories', '', 'licence'],
  ['licence_issue_date', 'Issued on', 'date', 'licence'], ['licence_expiry_date', 'Expires on', 'date', 'licence'], ['licence_authority', 'Issued by', 'ar', 'licence']];
const MORE = [
  ['Contact', [['phone', 'Phone']]],
  ['Home', [['res_wilaya', 'Wilaya', 'wilaya'], ['res_commune', 'Commune', 'commune'], ['address_fr', 'Adresse'], ['address', 'العنوان', 'ar']]],
  ['Parents', [['father_first_fr', 'Prénom du père'], ['father_first_ar', 'اسم الأب', 'ar'], ['mother_last_fr', 'Nom de la mère'], ['mother_last_ar', 'لقب الأم', 'ar'], ['mother_first_fr', 'Prénom de la mère'], ['mother_first_ar', 'اسم الأم', 'ar']]],
  ['Other', [['family_status', 'Family situation', 'family'], ['profession', 'Profession'], ['notes', 'Notes', 'wide']]]];
const ALL = [...CARD.flatMap(x => Array.isArray(x[0]) ? x : [x]), ...LICENCE, ...MORE.flatMap(([, f]) => f), ['email_made', '', 'presumed']];

const options = (list, v) => '<option value=""></option>' + list.map(([c, n]) => `<option value="${c}" ${String(c) === String(v ?? '') ? 'selected' : ''}>${esc(n)}</option>`).join('');
const BLOOD = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'];
const wilayas = v => options(P.wilayas.map(w => [w.code, `${String(w.code).padStart(2, 0)} ${w.fr} ${w.ar}`]), v);
// Wilayas 59-69 are newer than the commune list, so their communes are found under the old wilaya: show all.
const communes = (w, v) => options(P.sorted.filter(c => !w || w > 58 || c[1] == w)
  .map(c => [c[0], `${c[2]} ${c[3]}${!w || w > 58 ? ` (${c[1]})` : ''}`]), v);
function control(k, label, kind, v) {
  const name = `id="${k}" aria-label="${esc(label)}"`;
  if (kind === 'sex') return `<select ${name}>${options([['M', 'M / ذكر'], ['F', 'F / أنثى']], v[k])}</select>`;
  if (kind === 'blood') return `<select ${name}>${options([...new Set([...BLOOD, v[k]])].filter(Boolean).map(b => [esc(b), b]), v[k])}</select>`; // one typed before there was a list is kept
  if (kind === 'presumed') return `<select ${name}><option value="">No</option><option value="1" ${v[k] ? 'selected' : ''}>Yes, XX/XX</option></select>`;
  if (kind === 'family') return `<select ${name}>${options([['C', 'Célibataire / أعزب'], ['M', 'Marié(e) / متزوج'], ['D', 'Divorcé(e) / مطلق'], ['V', 'Veuf(ve) / أرمل']], v[k])}</select>`;
  if (kind === 'wilaya') return `<select ${name}>${wilayas(v[k])}</select>`;
  if (kind === 'commune') return `<select ${name}>${communes(v[k.replace('commune', 'wilaya')], v[k])}</select>`;
  // Not type=password: the browser would offer to keep it, and may send it to its own cloud.
  const tools = what => `<button type="button" data-take="${k}" title="Copy" aria-label="Copy the ${what}">${icon('copy')}</button><button type="button" data-make="${k}" title="Make another one" aria-label="Make another ${what}">${icon('refresh-cw')}</button>`;
  if (kind === 'secret') return `<span class="join"><input ${name} title="Click to see it" autocomplete="off" spellcheck="false" dir="ltr" value="${esc(v[k])}">${tools('password')}</span>`;
  if (kind === 'mail') return `<span class="join"><input ${name} autocomplete="off" spellcheck="false" dir="ltr" value="${esc(v[k])}">${tools('address')}</span><input type="hidden" id="email_made" value="${v.email_made ? '1' : ''}"><small id="unopened" hidden>Made from the name, not opened yet. <button type="button" class="plain" id="opened">It's open now</button></small>`;
  return `<input ${name} autocomplete="off" spellcheck="false" value="${esc(kind === 'date' ? dmy(v[k]) : v[k])}" ${kind === 'date' ? 'placeholder="dd/mm/yyyy"' : ''}>`;
}
// A deposit receipt has no fixed layout: the server says where each value was found.
let marks = null;
// Where this is printed: which photo, and the place on it. The licence is only looked at for what the ID card's front doesn't show.
function spot(k, box, pictures) {
  if (marks) { const at = marks.boxes[k === 'birth_presumed' ? 'birth_date' : k]; return at && { side: 'receipt', at, ratio: marks.ratio }; }
  const front = pictures.includes('front') && P.boxes[box], at = front || pictures.includes('licence') && (P.licence[k] || P.licence[box]);
  return at && { side: front ? 'front' : 'licence', at, ratio: 856 / 540 };
}
const slice = (src, [x, y, w, h], ratio) => { x = Math.max(x - .008, 0); y = Math.max(y - .008, 0); w = Math.min(w + .016, .99); h = Math.min(h + .016, .99);
  return `<span class="cut" role="img" aria-label="Photo of this line" style="aspect-ratio:${(w * ratio / h).toFixed(3)};background-image:url(${src});background-size:${100 / w}% ${100 / h}%;background-position:${Math.min(x / (1 - w), 1) * 100}% ${Math.min(y / (1 - h), 1) * 100}%"></span>`; };
// Everything on one panel with two tabs; with photos, the line you are on is marked and enlarged beside it.
function form(v, checks = {}, id = '', pictures = [], buttons = '', found = null) {
  marks = found;
  const stamp = Date.now(), seen = ['front', 'names', 'licence', 'licence_back', 'receipt'].some(s => pictures.includes(s));
  const field = ([k, l, t, box]) => `<div class="f ${t === 'wide' ? 'wide' : ''} ${checks[k] ? 'look' : ''}" data-k="${k}" ${box ? `data-box="${box}"` : ''} ${t === 'ar' ? 'data-ar' : ''}><div class="name"><label for="${k}">${l}</label>${t === 'mail' ? `<select id="domain" aria-label="E-mail service">${['gmail.com', 'outlook.com', 'yahoo.com', 'hotmail.com'].map(d => `<option ${(v.email || '').endsWith('@' + d) ? 'selected' : ''}>${d}</option>`).join('')}</select>` : ''}<button type="button" class="yes">${icon('check')}It's right</button></div>${control(k, l, t, v)}<small class="why">${esc(checks[k])}</small></div>`;
  const shot = s => pictures.includes(s) ? `<button type="button" class="shot" data-side="${s}" data-zoom="/api/photo/${id}/${s}" aria-label="Enlarge the ${s.replace('_', ' ')} photo" ${s === 'receipt' ? `style="aspect-ratio:${found ? found.ratio : '4/3'}"` : ''}><img alt="" src="/api/photo/${id}/${s}?${stamp}">${/^(front|licence|receipt)$/.test(s) ? '<i hidden></i>' : ''}</button>` : '';
  return `<div class="check ${seen ? '' : 'solo'}">${seen ? `<div class="panel viewer" data-id="${id}" data-pictures="${pictures.join(' ')}" data-stamp="${stamp}"><div class="lens"></div>${['front', 'back', 'licence', 'licence_back', 'receipt'].map(shot).join('')}</div>` : ''}
    <div class="panel"><div class="tabs" role="tablist"><button type="button" role="tab" data-pane="card" class="on">From the card</button><button type="button" role="tab" data-pane="licence">Driving licence</button><button type="button" role="tab" data-pane="extra">Extra information</button></div>
    <div class="pane" id="card">${CARD.map(x => Array.isArray(x[0]) ? `<div class="half ${x[0][0] === 'email' ? 'mailbox' : ''}">${x.map(field).join('')}</div>` : field(x)).join('')}</div>
    <div class="pane" id="licence" hidden>${LICENCE.map(field).join('')}</div>
    <div class="pane" id="extra" hidden>${MORE.map(([title, fields]) => `<h3>${title}</h3>${fields.map(field).join('')}`).join('')}</div>${buttons ? `<div class="foot">${buttons}</div>` : ''}</div></div>`;
}
function pane(name) { $$('.pane').forEach(x => x.hidden = x.id !== name); $$('[data-pane]').forEach(b => { b.classList.toggle('on', b.dataset.pane === name); b.setAttribute('aria-selected', b.dataset.pane === name); }); }
function look(box) { // mark and enlarge this line on the photo
  const v = $('.viewer'), at = box && (marks ? box.dataset.k : box.dataset.box); if (!v || !at) return;
  const pictures = v.dataset.pictures.split(' '), photo = s => `/api/photo/${v.dataset.id}/${s}?${v.dataset.stamp}`;
  const strip = at === 'names' && pictures.includes('names'), here = !strip && spot(box.dataset.k, at, pictures), i = here && $(`.shot[data-side=${here.side}] i`, v);
  const piece = strip ? `<img class="cut" alt="Name line on the back of the card" src="${photo('names')}">` : here ? slice(photo(here.side), here.at, here.ratio) : '';
  $('.lens', v).innerHTML = piece ? `${piece}<small>${esc($('label', box).textContent)}</small>` : `<small>${marks ? 'Not found on the receipt' : pictures.includes('receipt') ? 'Press the photo to enlarge it' : 'This side was not photographed'}</small>`;
  $$('.shot i', v).forEach(x => x.hidden = x !== i);
  if (i) { const [x, y, w, h] = here.at; i.style.cssText = `left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%`; }
}
const fine = box => { box.classList.remove('look'); left(); };
function left() { // how many yellow fields remain
  for (const name of ['card', 'licence', 'extra']) {
    const n = $$('#' + name + ' .f.look').length, b = $(`[data-pane=${name}]`); if (!b) return;
    $('.pill', b)?.remove(); if (n) b.insertAdjacentHTML('beforeend', `<span class="pill warn">${n}</span>`);
  }
  const n = $$('.f.look').length, t = $('#todo'); if (!t) return;
  t.className = 'pill ' + (n ? 'warn' : 'good'); t.innerHTML = n ? `${icon('triangle-alert')}${n} to check` : `${icon('check')}All checked`;
}
// The e-mail address and its password are made from the name by themselves and follow it when it is corrected, but only
// for a new customer, and never once a person typed their own or copied them. made: what the app wrote, null for a saved customer.
let making = null; // Save waits for this
function mailbox(made) {
  const mail = $('#email'), pass = $('#email_password'), flag = $('#email_made'), names = ['last_name_fr', 'first_name_fr', 'last_name_ar', 'first_name_ar'];
  const value = k => $('#' + k).value.trim(), show = () => { $('#unopened').hidden = !flag.value; };
  const whose = () => JSON.stringify([value('last_name_fr') || value('last_name_ar'), value('first_name_fr') || value('first_name_ar'), iso(value('birth_date')).slice(0, 4)]);
  const ask = (make, turn) => api('account', 'POST', { make, turn, domain: $('#domain').value, person: { ...Object.fromEntries(names.map(k => [k, value(k)])), birth_date: iso(value('birth_date')) } });
  const put = (e, v) => { e.value = v; e.dataset.own = ''; e.classList.remove('hush'); if (e === mail) { flag.value = '1'; show(); } };
  let turn = mail.value ? 1 : 0, last = mail.value ? whose() : '', asked = 0;
  for (const e of [mail, pass]) {
    e.dataset.own = made && e.value === (made[e.id] || '') ? '' : '1';
    e.addEventListener('input', () => { e.dataset.own = '1'; if (e === mail) { flag.value = ''; show(); } });
  }
  if (pass.value && pass.dataset.own) pass.classList.add('hush');
  flag.addEventListener('change', show); show(); // it changes by a script when the other side of the card arrives
  $('#opened').onclick = () => { flag.value = ''; mail.dataset.own = '1'; show(); };
  $$('[data-take]').forEach(b => b.onclick = safe(async () => {
    const e = $('#' + b.dataset.take); if (!e.value) throw Error('Nothing to copy yet');
    e.dataset.own = '1'; // it may be in use from now on
    if (e === pass) return copySecret(e.value);
    await navigator.clipboard.writeText(e.value); toast('Address copied');
  }));
  $$('[data-make]').forEach(b => b.onclick = safe(async () => {
    const e = $('#' + b.dataset.make), alone = e === mail && !pass.value ? 'both' : e === mail ? 'email' : 'password';
    if (e.value.trim() && e.dataset.own && !confirm(`Replace the ${e === mail ? 'address' : 'password'} already written here?`)) return;
    const r = await ask(alone, e === mail ? turn : 0); if (e === mail) turn++;
    for (const x of [mail, pass]) if (r[x.id]) put(x, r[x.id]);
  }));
  $('#domain').onchange = safe(async () => { if (mail.value && !mail.dataset.own) { put(mail, (await ask('email', 0)).email); turn = 1; } });
  return () => { // the name or the birth date changed
    if (!made || mail.dataset.own || whose() === last || !names.some(value)) return;
    last = whose(); const mine = ++asked;
    making = ask('both', 0).then(r => {
      if (mine !== asked || !mail.isConnected || mail.dataset.own) return;
      put(mail, r.email); turn = 1;
      if (!pass.dataset.own && pass.value.split('@')[0] !== r.email_password.split('@')[0]) put(pass, r.email_password);
    }, () => {});
  };
}
// Some communes have an address ready, in both languages. It comes and goes with the commune, unless another one was typed.
function homes() {
  const now = () => P.homes[$('#res_commune').value] || {}; let was = now();
  return () => { const next = now(); for (const k of ['address_fr', 'address']) { const e = $('#' + k); if (!e.value.trim() || e.value === was[k]) e.value = next[k] || ''; } was = next; };
}
function wire(made = null) {
  const renamed = mailbox(made), moved = homes();
  for (const k of ['last_name_fr', 'first_name_fr', 'last_name_ar', 'first_name_ar', 'birth_date']) $('#' + k).addEventListener('change', renamed);
  $('#birth_date').addEventListener('change', e => { if (/^\d{4}(-\d\d)?$/.test(iso(e.target.value))) $('#birth_presumed').value = '1'; });
  for (const p of ['birth', 'res']) $(`#${p}_wilaya`).onchange = e => { $(`#${p}_commune`).innerHTML = communes(+e.target.value, null); if (p === 'res') moved(); };
  $('#res_commune').addEventListener('change', moved);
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
      guess = fr.value = v; $('.why', box).textContent = r.why; box.classList.toggle('look', !!v); left(); renamed();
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
    o[k] = t === 'wilaya' || t === 'commune' ? (v === '' ? null : +v) : t === 'date' ? iso(v) : t === 'presumed' ? v === '1' : /^(nin|card_number|licence_number)$/.test(k) ? v.replace(/\s/g, '') : v.trim();
    if (t === 'date' && o[k] && !/^\d{4}(-\d\d){0,2}$/.test(o[k])) { reach($('#' + k)); throw Error(l + ': write the date like 04/03/1998'); }
  }
  if (o.nin && !/^\d{18}$/.test(o.nin)) { reach($('#nin')); throw Error(`The NIN has 18 digits, this one has ${o.nin.replace(/\D/g, '').length}`); }
  return o;
}
document.addEventListener('click', e => {
  const z = e.target.closest('[data-zoom]'), d = $('#zoom');
  if (z) { d.innerHTML = `<img alt="Photo" src="${z.dataset.zoom}?${Date.now()}">`; d.showModal(); } else if (d.open) d.close();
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
// Nothing more to photograph: a receipt, both sides of the ID card, or the front of a licence (its back only confirms it).
const idCard = d => d.sides.includes('front') || d.sides.includes('back');
const whole = d => d.sides[0] === 'receipt' || (idCard(d) ? d.sides.includes('front') && d.sides.includes('back') : d.sides.includes('licence'));
async function scan() {
  const [ph, all] = await Promise.all([api('phone'), api('people')]), last = all.rows.slice(0, 5); if (tab !== 'scan' || editing) return;
  const slot = (s, t, h) => `<label class="slot" id="${s}"><span>${icon('image-plus')}<strong>${t}</strong><small>${h}</small></span><input type="file" accept="image/*" ${s === 'front' ? 'multiple' : ''} aria-label="Photo of the ${s}"></label>`;
  app.innerHTML = `<div class="head"><h1>Scan a card</h1></div><div class="scan"><div>
    <div class="panel"><h2>New card</h2><div class="slots">${slot('front', 'Front', 'ID card or driving licence')}${slot('back', 'Back', 'Has the exact French name')}${slot('receipt', 'No card yet? Deposit receipt', 'وصل إيداع: click or drop the photo')}</div><div id="hint">Phone photos arrive here by themselves.</div></div>
    <div class="lists"><section id="drafts" class="panel" hidden></section>
    ${last.length ? `<section class="panel"><h2>Recent customers</h2><ul class="lines">${last.map(p => `<li><button class="line" data-id="${p.id}"><b>${esc(p.name)}</b><span class="grow quiet" dir="rtl" lang="ar">${esc(p.name_ar)}</span><span class="quiet">${dmy(p.birth_date)}</span>${icon('chevron-right')}</button></li>`).join('')}</ul></section>` : ''}</div></div>
    <aside class="panel pad" id="phone"></aside></div>`;
  $$('.line[data-id]').forEach(b => b.onclick = () => person(b.dataset.id));
  phone(ph, ph.seen > 0); linked = ph.app;
  let job = '';
  const read = safe(async (side, file, more) => { // more: its other side comes next
    const box = $('#' + side); if (!file || !box) return;
    $('img', box)?.remove(); const img = new Image(); img.alt = ''; img.src = URL.createObjectURL(file); img.onerror = () => img.remove(); box.prepend(img);
    box.classList.remove('bad', 'next'); box.classList.add('busy'); $('#hint').textContent = `Reading the ${side}…`;
    try {
      const d = await api(`scan?side=${side}&job=${side === 'receipt' ? '' : job}`, 'POST', file); if (d.sides[0] !== 'receipt') job = d.id;
      if (!box.isConnected) return;
      if (d.sides[0] === 'receipt' || !more && whole(d)) return draft(d);
      $('#' + (side === 'front' ? 'back' : 'front')).classList.add('next');
      $('#hint').innerHTML = side === 'front' ? 'Now the back. <button class="plain" id="skip">Continue without it</button>' : 'Now the front. <button class="plain" id="skip">Continue without it</button>';
      $('#skip').onclick = () => draft(d);
    } catch (e) { box.classList.add('bad'); $('#hint').textContent = e.message; throw e; } finally { box.classList.remove('busy'); }
    return true;
  });
  const take = async (side, files) => { files = [...files]; if (files.length > 1) { if (await read('front', files[0], true)) await read('back', files[1]); } else await read(side, files[0]); };
  for (const side of ['front', 'back', 'receipt']) {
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
  if (known) { const away = ph.app_seen && !ph.app; box.innerHTML = `<span class="pill ${away ? '' : 'good'}">${icon('smartphone')}${away ? 'Phone app closed' : ph.app ? 'Phone app connected' : 'Phone connected'}</span><p class="quiet" style="margin:10px 0 12px">${away ? 'Open Bitaqa on the phone, it connects by itself.' : 'Take the front, then the back.'}</p><button id="qr">Show the QR code</button>`; $('#qr').onclick = () => phone(ph, false); return; }
  const draw = () => {
    const u = usb ? ph.usb : ph.wifi[i % ph.wifi.length];
    box.innerHTML = `<h2>Phone camera</h2><div class="seg" style="margin-top:12px"><button id="wifi" class="${usb ? '' : 'on'}">Wi-Fi</button><button id="usb" class="${usb ? 'on' : ''}">USB cable</button></div>` +
      (!u ? '<p style="margin-top:12px">This PC has no Wi-Fi or network. Use the USB cable.</p>' : `<img alt="QR code for the phone page" src="${u.qr}"><p class="quiet">${usb ? 'Run usb-phone.bat first, then scan this.' : 'Scan it once with the Bitaqa app. Without the app, use the phone\'s camera: the browser warns about the certificate, tap Advanced, then Proceed.'}</p>${!usb && ph.wifi.length > 1 ? `<button class="plain" id="alt" style="white-space:normal;text-align:left;margin-top:6px">Doesn't open? Try address ${(i + 1) % ph.wifi.length + 1} of ${ph.wifi.length}</button>` : ''}`);
    $('#wifi').onclick = () => { usb = false; draw(); }; $('#usb').onclick = () => { usb = true; draw(); };
    if ($('#alt')) $('#alt').onclick = () => { i++; draw(); };
  };
  draw();
}
const sign = d => JSON.stringify([d.sides, d.fields, d.checks]);
let cur = null; // the card open on screen; if its other side arrives now, add it without losing what was typed
async function poll() {
  if (editing === 'draft' && cur) {
    const open = cur, d = (await api('drafts')).find(x => x.id === open.d.id);
    if (editing !== 'draft' || cur !== open) return;
    if (!d) { await show('scan'); return toast('This card was finished on the phone or in another window'); }
    if (sign(d) === cur.sig) return;
    const now = raw(), mine = Object.keys(now).filter(k => now[k] !== cur.start[k]), at = document.activeElement?.id;
    const held = d.made?.email || !now.email_made ? ['email', 'email_password'].filter(k => now[k] && $('#' + k).dataset.own) : []; // typed or copied
    if (held.length) mine.push(...held, 'email_made');
    draft(d);
    for (const k of held) $('#' + k).dataset.own = '1';
    for (const k of mine.sort((a, b) => /commune/.test(a) - /commune/.test(b))) { $('#' + k).value = now[k]; $('#' + k).dispatchEvent(new Event('change', { bubbles: true })); }
    if (at && $('#' + at)) $('#' + at).focus();
    return toast(d.sides.length > open.d.sides.length ? 'The other side arrived' : 'Corrected on the phone');
  }
  if (tab !== 'scan' || editing || !P || !$('#drafts')) return;
  const ds = await api('drafts'), sig = JSON.stringify(ds); if (sig === seen || editing || !$('#drafts')) return; seen = sig;
  $('#drafts').hidden = !ds.length;
  $('#drafts').innerHTML = `<h2>${count(ds.length, 'card')} waiting</h2><ul class="lines">` + ds.map(d => {
    const n = Object.keys(d.checks).length, pic = s => `<span class="thumb">${d.sides.includes(s) ? `<img alt="" src="/api/photo/${d.id}/${s}">` : ''}</span>`;
    return `<li><button class="line" data-draft="${d.id}"><span class="pair">${d.sides[0] === 'receipt' ? pic('receipt') : idCard(d) ? pic('front') + pic('back') : pic('licence') + pic('licence_back')}</span><span class="grow"><b>${esc(`${d.fields.last_name_fr || d.fields.last_name_ar || 'New card'} ${d.fields.first_name_fr || d.fields.first_name_ar || ''}`)}</b><br><span class="quiet">${d.known ? 'Returning customer. ' : ''}${d.sides[0] === 'receipt' ? 'Deposit receipt. ' : whole(d) ? idCard(d) ? '' : 'Driving licence. ' : d.sides.includes('front') ? 'The back is missing. ' : 'The front is missing. '}</span></span><span class="pill ${n ? 'warn' : 'good'}">${n ? n + ' to check' : 'Ready'}</span>${icon('chevron-right')}</button></li>`;
  }).join('') + '</ul>';
  $$('[data-draft]').forEach(b => b.onclick = () => draft(ds.find(d => d.id === b.dataset.draft)));
}
let beat = 0; const tick = () => { peek().catch(() => {}); poll().catch(() => {}); pairing(); }; // while the page is hidden, look only twice a minute
// The lock screen: opens by itself when the password was typed in the browser extension.
async function peek() { if (P || updating || !$('.gate')) return; const s = await (await fetch('/api/state?peek=1')).json(); if (s.open && !P && $('.gate')) await boot(); }
setInterval(() => { if (!document.hidden || ++beat % 20 === 0) tick(); }, 1500);
document.addEventListener('visibilitychange', () => document.hidden || tick());

function draft(d) {
  editing = 'draft'; cur = { d, sig: sign(d) }; back = null;
  const has = s => d.sides.includes(s), full = whole(d) && idCard(d), name = `${d.fields.last_name_fr || d.fields.last_name_ar || 'New card'} ${d.fields.first_name_fr || d.fields.first_name_ar || ''}`;
  app.innerHTML = `<form id="c"><div class="head"><button type="button" id="later" aria-label="Back to the scan list">${icon('arrow-left')}</button><h1>${esc(name)}</h1><span id="todo"></span><span class="grow"></span><button type="button" id="drop" class="danger">${icon('trash-2')}Delete scan</button><button class="main save">${icon('check')}Save customer</button></div>
   ${full ? '' : `<p class="panel pad" style="margin-bottom:18px">${d.sides[0] === 'receipt' ? `Read from a deposit receipt${d.known ? ', and this customer is already saved: only what was missing is added' : ''}. ${d.fields.nin ? '' : 'It has no NIN: type it, or scan the card when it is ready and it joins this customer.'}` : has('front') ? has('licence') ? 'The back of the ID card is missing, so the French name is the one on the licence. Take it now and it is compared.' : 'The back is missing, so the French name is a guess. Take it now and the exact spelling appears here.' : has('licence') && !idCard(d) ? `Read from a driving licence${d.known ? ', and this customer is already saved: only what was missing is added' : ''}. ${d.fields.card_number ? '' : 'An ID card has its own number and dates: scan it too and it joins this customer.'}` : 'The front is missing. Take it now and it appears here.'}</p>`}${form(d.fields, d.checks, d.id, d.pictures, '', d.marks)}</form>`;
  wire(d.made || {}); cur.start = raw();
  scrollTo(0, 0); next();
  $('form').onsubmit = safe(async e => { e.preventDefault(); await making; const all = collect(), open = cur; cur = null; let p; try { p = await api(`drafts/${d.id}/save`, 'POST', all); } catch (x) { cur = open; throw x; } await person(p.id); toast('Customer saved. Open the website and press Fill this page.'); });
  $('#later').onclick = () => show('scan');
  $('#drop').onclick = safe(async () => { if (confirm('Delete this scan?')) { cur = null; await api('drafts/' + d.id, 'DELETE'); show('scan'); } });
}

// ---- customers ----
async function people() {
  app.innerHTML = `<div class="head"><h1>Customers</h1><span id="n" class="pill" hidden></span><span class="grow"></span><div class="find">${icon('search')}<input id="s" placeholder="Name, NIN, card, licence or phone number" aria-label="Search customers"></div><button id="add" class="main">${icon('plus')}Add customer</button></div><div id="list" class="panel"></div>`;
  const load = safe(async () => {
    const q = $('#s').value, r = await api('people?q=' + encodeURIComponent(q)); if (!$('#list')) return;
    $('#n').hidden = !r.count; $('#n').textContent = q ? `${r.rows.length} found` : r.count;
    $('#list').innerHTML = r.rows.length ? `<table><thead><tr><th>Name</th><th></th><th>Born on</th><th>Phone</th><th>Card</th></tr></thead><tbody>${r.rows.map(p => `<tr class="go" tabindex="0" data-id="${p.id}"><td><b>${esc(p.name)}</b></td><td dir="rtl" lang="ar">${esc(p.name_ar)}</td><td>${dmy(p.birth_date)}</td><td>${esc(p.phone)}</td><td>${!p.expiry_date ? '' : expired(p.expiry_date) ? '<span class="pill bad">Expired</span>' : `<span class="pill good">Valid to ${dmy(p.expiry_date)}</span>`}</td></tr>`).join('')}</tbody></table>`
      : `<p class="none" style="padding-top:20px">${q ? 'Nobody matches.' : 'No customers yet. Scan a card, or add someone by hand.'}</p>`;
    $$('#list tr.go').forEach(t => { t.onclick = () => person(t.dataset.id); t.onkeydown = e => e.key === 'Enter' && person(t.dataset.id); });
  });
  $('#s').oninput = load; $('#s').onkeydown = e => { if (e.key === 'Enter') $('#list tr.go')?.click(); }; $('#s').focus();
  $('#add').onclick = () => {
    editing = 'new'; app.innerHTML = `<form id="new"><div class="head"><button type="button" id="later" aria-label="Back to customers">${icon('arrow-left')}</button><h1>Add a customer</h1><span class="grow"></span><button class="main save">${icon('check')}Save customer</button></div>${form({})}</form>`; wire({}); $('#later').onclick = () => show('people'); $('#last_name_ar').focus();
    $('form').onsubmit = safe(async e => { e.preventDefault(); await making; const p = await api('people', 'POST', collect()); await person(p.id); toast('Customer saved.'); });
  };
  load();
}
const person = safe(async (id, edit = false) => {
  const p = await api('people/' + id); editing = 'person'; tab = 'people'; light('people');
  const w = P.communes[p.birth_commune], facts = [['NIN', p.nin], ['Card number', p.card_number], ['Born on', dmy(p.birth_date)], ['Born in', w && w[1]], ['Birth act no.', p.birth_act], ['Phone', p.phone], ['Card expires', dmy(p.expiry_date)], ['Driving licence', p.licence_number], ['Categories', p.licence_categories], ['Licence expires', dmy(p.licence_expiry_date)], ['Adresse', p.address_fr], ['العنوان', p.address], ['Father', p.father_first_fr || p.father_first_ar], ['Mother', `${p.mother_last_fr || p.mother_last_ar || ''} ${p.mother_first_fr || p.mother_first_ar || ''}`.trim()]].filter(f => f[1]);
  const latin = `${p.last_name_fr || ''} ${p.first_name_fr || ''}`.trim(), arabic = `${p.last_name_ar || ''} ${p.first_name_ar || ''}`.trim();
  const services = `<table><tbody>${p.visits.slice().reverse().map(v => `<tr><td class="quiet">${new Date(v.at * 1e3).toLocaleString('fr-DZ', { dateStyle: 'short', timeStyle: 'short', hour12: false })}</td><td>${esc(v.service)}</td><td class="num">${v.price} DA</td><td class="num"><button class="plain danger" data-v="${v.id}" aria-label="Remove ${esc(v.service)}">${icon('trash-2')}</button></td></tr>`).join('')}</tbody></table>`;
  // One password for each website, made when its sign-up form was filled from the extension.
  const sites = (p.accounts || []).slice().reverse(), fact = (l, v) => v ? `<button type="button" data-copy="${esc(v)}" title="Copy"><small>${l}</small><b>${esc(v)}</b>${icon('copy')}</button>` : '';
  const websites = `<section class="panel" id="websites"><h2>Website accounts</h2>${sites.map((a, i) => `<div class="site"><div class="row"><b class="grow">${esc(a.site)}</b><button type="button" class="plain" data-peek="${i}">Show password</button><button type="button" class="plain danger" data-account="${esc(a.id)}" data-n="${esc(a.site)}" aria-label="Delete the account of ${esc(a.site)}">${icon('trash-2')}</button></div>
    <div class="facts">${fact('User name', a.username)}${fact('E-mail', a.email)}${fact('Phone', a.phone)}<button type="button" data-secret="${i}" title="Copy"><small>Password</small><b>••••••••</b>${icon('copy')}</button></div><p class="quiet">Form filled on ${new Date(a.at * 1e3).toLocaleDateString('fr-DZ')}</p></div>`).join('')}</section>`;
  app.innerHTML = `<div class="head"><button type="button" id="later" aria-label="Back">${icon('arrow-left')}</button><span class="face">${esc((latin || arabic).split(/\s+/).slice(0, 2).map(w => w[0]).join(latin ? '' : ' '))}</span><div><h1>${esc(latin || arabic || 'No name')}</h1>${latin && arabic ? `<span class="quiet" lang="ar">${esc(arabic)}</span>` : ''}</div>${p.expiry_date ? expired(p.expiry_date) ? '<span class="pill bad">Card expired</span>' : '<span class="pill good">Card valid</span>' : ''}${expired(p.licence_expiry_date) ? '<span class="pill bad">Licence expired</span>' : ''}<span class="grow"></span>
    <span class="row" id="view" ${edit ? 'hidden' : ''}>${p.photos.some(s => /^(front|back|licence|licence_back)$/.test(s)) ? `<button type="button" id="pr">${icon('printer')}Print card</button>` : ''}<button type="button" id="edit" class="main">${icon('pencil')}Edit</button></span></div>
   <div class="person" id="read" ${edit ? 'hidden' : ''}><div class="stack"><section class="panel" id="account"><div class="row filehead"><h2 class="grow">E-mail account</h2>${p.email_password ? '<button type="button" class="plain" id="peek">Show password</button>' : ''}</div>
    ${p.email || p.email_password ? `<div class="facts">${p.email ? `<button type="button" data-copy="${esc(p.email)}" title="Copy"><small>Address</small><b>${esc(p.email)}</b>${icon('copy')}</button>` : ''}${p.email_password ? `<button type="button" id="secret" title="Copy"><small>Password</small><b>••••••••</b>${icon('copy')}</button>` : ''}</div>${p.email && p.email_made ? '<p class="unopened">Made from the name, not opened yet. <button type="button" class="plain">It\'s open now</button></p>' : ''}`
      : `<p class="none">No e-mail yet. <button type="button" id="mk">Make one from the name</button></p>`}</section>${sites.length ? websites : ''}<section class="panel"><h2>Information</h2><div class="facts">${facts.map(([l, v]) => `<button type="button" data-copy="${esc(v)}" title="Copy"><small>${l}</small><b>${esc(v)}</b>${icon('copy')}</button>`).join('')}</div></section></div>
   <div class="stack">   <section class="panel"><h2>Services</h2><form id="v" class="service"><input id="service" list="sv" placeholder="What did you do?" aria-label="Service" required><datalist id="sv"></datalist><input id="price" type="number" min="0" step="any" placeholder="Price in DA" aria-label="Price in DA"><button class="main">${icon('plus')}Add</button></form>${p.visits.length ? services : '<p class="none">No services yet.</p>'}</section>
   <section class="panel" id="files"><div class="row filehead"><h2 class="grow">Files <span class="quiet" id="many"></span></h2>${p.unkept.length ? `<button type="button" id="keep">${icon('image-plus')}Keep the scanned photo${p.unkept.length > 1 ? 's' : ''}</button>` : ''}<label class="button main">${icon('plus')}Add files<input type="file" id="add" multiple aria-label="Add files"></label></div><div id="drawer"></div></section></div></div>
   <form id="e" ${edit ? '' : 'hidden'}>${form(p, {}, id, p.photos, `<button type="button" id="del" class="danger">${icon('trash-2')}Delete customer</button><span class="row"><button type="button" id="cancel">Cancel</button><button class="main save">Save changes</button></span>`)}</form>`;
  const openForm = on => { $('#e').hidden = !on; $('#read').hidden = $('#view').hidden = on; };
  $('#later').onclick = () => show('people'); $('#edit').onclick = () => { openForm(true); $('#last_name_fr').focus(); }; $('#cancel').onclick = () => person(id);
  wire(); scrollTo(0, 0);
  $$('[data-copy]').forEach(b => b.onclick = safe(async () => { await navigator.clipboard.writeText(b.dataset.copy); toast(`${$('small', b).textContent} copied`); }));
  const box = $('#account'), save = async data => { await api('people/' + id, 'PUT', data); person(id); };
  if ($('#secret')) $('#secret').onclick = safe(() => copySecret(p.email_password));
  const peekAt = (b, text) => e => { const hidden = b.textContent !== text; b.textContent = hidden ? text : '••••••••'; e.target.textContent = hidden ? 'Hide password' : 'Show password'; };
  if ($('#peek')) $('#peek').onclick = peekAt($('#secret b'), p.email_password);
  sites.forEach((a, i) => { $(`[data-secret="${i}"]`).onclick = safe(() => copySecret(a.password)); $(`[data-peek="${i}"]`).onclick = peekAt($(`[data-secret="${i}"] b`), a.password); });
  $$('[data-account]').forEach(b => b.onclick = safe(async () => { if (confirm(`Delete the password kept for ${b.dataset.n}? The account on the website itself stays.`)) { await api(`people/${id}/accounts/${b.dataset.account}`, 'DELETE'); person(id); } }));
  if ($('#mk')) $('#mk').onclick = safe(async () => save({ ...await api('account', 'POST', { make: 'both', person: p }), email_made: true }));
  if ($('.unopened button', box)) $('.unopened button', box).onclick = safe(() => save({ email_made: false }));
  files(id);
  $('#sv').innerHTML = JSON.parse(localStorage.services || '[]').map(s => `<option value="${esc(s)}">`).join('');
  $('#v').onsubmit = safe(async e => {
    e.preventDefault(); const s = $('#service').value.trim(); await api(`people/${id}/visit`, 'POST', { service: s, price: $('#price').value || 0 });
    localStorage.services = JSON.stringify([...new Set([s, ...JSON.parse(localStorage.services || '[]')])].slice(0, 40)); await person(id); toast('Service added');
  });
  $$('[data-v]').forEach(b => b.onclick = safe(async () => { if (confirm('Remove this service?')) { await api(`people/${id}/visit/${b.dataset.v}`, 'DELETE'); person(id); } }));
  if ($('#pr')) $('#pr').onclick = () => open('/print/' + id);
  // Send only what was changed here: the extension may have saved a phone number meanwhile.
  const first = raw(), changed = () => { const now = raw(); if (now.email !== first.email) first.email_made = null; return Object.fromEntries(Object.entries(collect()).filter(([k]) => now[k] !== first[k])); };
  $('#e').onsubmit = safe(async e => { e.preventDefault(); await api('people/' + id, 'PUT', changed()); await person(id); toast('Changes saved'); });
  back = safe(async () => {
    if (editing !== 'person' || !$('#e') || !$('#e').hidden || $('#service').value) return; let c; try { c = changed(); } catch { return; } if (Object.keys(c).length) return;
    const n = await api('people/' + id); if (n.updated !== p.updated && editing === 'person' && !$('#service').value) person(id);
  });
  $('#del').onclick = safe(async () => { if (confirm('Delete this customer, their services and their files? This cannot be undone.')) { await api('people/' + id, 'DELETE'); show('people'); } });
});

// ---- the customer's files: encrypted in the same database, opened only here ----
async function copySecret(text) { // through Windows, so it stays out of the clipboard history and of the cloud clipboard
  const { ok } = await api('clip', 'POST', { text });
  if (!ok) await navigator.clipboard.writeText(text);
  toast(ok ? 'Password copied. It leaves the clipboard in a minute.' : 'Password copied');
}
const size = n => n < 1e6 ? Math.max(1, Math.round(n / 1e3)) + ' KB' : (n / 1e6).toFixed(1) + ' MB';
function files(id) {
  const base = `people/${id}/files`, box = $('#files');
  const load = safe(async () => {
    const { files: all } = await api(base); if (!box.isConnected) return;
    $('#many').textContent = all.length || '';
    $('#drawer').innerHTML = all.length ? `<ul class="drawer">${all.map(f => { const url = `/api/${base}/${f.id}`, photo = /\.(jpe?g|png|webp|gif|bmp)$/i.test(f.name), pdf = /\.pdf$/i.test(f.name);
      return `<li>${photo ? `<button type="button" class="peek" data-zoom="${url}" aria-label="Open ${esc(f.name)}"><img alt="" loading="lazy" src="${url}"></button>` : `<a class="peek" ${pdf ? 'target="_blank" rel="noopener"' : 'download'} href="${url}" aria-label="Open ${esc(f.name)}">${icon('file-text')}<span>${esc((f.name.match(/\.(\w{1,5})$/) || ['', 'file'])[1].toUpperCase())}</span></a>`}
        <b title="${esc(f.name)}" dir="auto">${esc(f.name)}</b><small>${size(f.size)}, ${new Date(f.at * 1e3).toLocaleDateString('fr-DZ')}</small>
        <span class="row"><a class="button" href="${url}?save=1" download>${icon('download')}Save a copy</a><button type="button" class="plain danger" data-f="${f.id}" data-n="${esc(f.name)}" aria-label="Delete ${esc(f.name)}">${icon('trash-2')}</button></span></li>`; }).join('')}</ul>`
      : '<p class="none">Drop scans, photos or documents here. They are encrypted on this PC and included in the backup.</p>';
    $$('[data-f]').forEach(b => b.onclick = safe(async () => { if (confirm(`Delete "${b.dataset.n}"? This cannot be undone.`)) { await api(`${base}/${b.dataset.f}`, 'DELETE'); load(); } }));
  });
  const put = safe(async list => {
    list = [...list]; let done = 0;
    for (const f of list) { toast(`Encrypting ${++done} of ${list.length}…`); try { if (f.size > 25e6) throw Error('too big, 25 MB at most'); await api(`${base}?name=${encodeURIComponent(f.name)}`, 'POST', f); } catch (e) { await load(); throw Error(`${f.name}: ${e.message}`); } }
    await load(); if (done) toast(count(done, 'file') + ' saved');
  });
  $('#add').onchange = e => { put(e.target.files); e.target.value = ''; };
  box.ondragover = e => { e.preventDefault(); box.classList.add('over'); };
  box.ondragleave = e => { if (!box.contains(e.relatedTarget)) box.classList.remove('over'); };
  box.ondrop = e => { e.preventDefault(); box.classList.remove('over'); put(e.dataTransfer.files); };
  if ($('#keep')) $('#keep').onclick = safe(async () => { const { kept } = await api(`people/${id}/keep`, 'POST'); $('#keep').remove(); await load(); toast(count(kept, 'photo') + ' saved with the files'); });
  load();
}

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
  const [ph, up] = await Promise.all([api('phone'), api('update')]); if (tab !== 'setup') return;
  const days = ph.last_backup ? Math.floor((Date.now() / 1e3 - ph.last_backup) / 86400) : null;
  app.innerHTML = `<div class="head"><h1>Setup</h1></div><div class="setup">
   <div class="stack"><section class="panel pad stack"><h2>Browser extension</h2><p class="quiet">It fills the websites. Do this once, in Chrome, Edge or Brave.</p><ol><li>Open <code>chrome://extensions</code>, turn on Developer mode and leave it on.</li><li>Press Load unpacked and choose this folder:<br><code>${esc(ph.ext_path)}</code></li><li>Click the extension's icon and press Connect. This page asks you to say yes.</li></ol><button id="of">Open the folder</button>
   <details><summary>Use the connection key instead</summary><p style="margin-top:8px"><code>${esc(ph.ext_key)}</code></p></details></section>
   <section class="panel pad stack" id="update"></section></div>
   <div class="stack"><section class="panel pad stack"><div class="row"><h2 class="grow">Backup</h2><span class="pill ${days === null || days > 7 ? 'warn' : 'good'}">${days === null ? 'Never saved' : days === 0 ? 'Saved today' : `${count(days, 'day')} ago`}</span></div><p class="quiet">Keep it on a USB stick. It opens only with your password.</p><a class="button main" href="/api/backup">${icon('download')}Save a backup</a></section>
   <form class="panel pad stack" id="shop"><h2>Your e-mail address</h2><p class="quiet">Written instead of the customer's on Damancom (CASNOS) and the police declaration website, so the document comes to you and you can print it. Leave it empty to use the customer's own.</p><div class="join"><input type="email" id="shopmail" aria-label="Your e-mail address" autocomplete="off" spellcheck="false" dir="ltr" value="${esc(ph.shop_email)}"><button class="main">Save</button></div></form>
   <section class="panel pad stack"><h2>Phone link</h2><p class="quiet">If someone else scanned the QR code, make a new one. The old link stops working.</p><button id="rs">${icon('refresh-cw')}Make a new link</button></section></div></div>`;
  update(up);
  $('.setup a').onclick = () => setTimeout(() => tab === 'setup' && setup(), 1500);
  $('#of').onclick = safe(() => api('open-extension', 'POST'));
  $('#shop').onsubmit = e => { e.preventDefault(); safe(async () => { const r = await api('shop-email', 'POST', { email: $('#shopmail').value }); $('#shopmail').value = r.shop_email; toast(r.shop_email ? 'Saved. Used from the next time you fill a page.' : "Saved. The customer's own address is used."); })(); };
  $('#rs').onclick = safe(async () => { await api('phone/reset', 'POST'); toast('New link ready. Scan the new QR code.'); });
}

// ---- updates: another program looks on GitHub and downloads, this page only shows how it goes ----
let updating = false, wanted = false; // wanted: pressed Update here: install as soon as it is downloaded, if this page is still in front
async function update(u) {
  u ||= await api('update'); const box = $('#update'); if (tab !== 'setup' || !box) return;
  const n = u.new, busy = u.busy, days = Math.floor((Date.now() / 1e3 - u.checked) / 86400), ready = n?.ready;
  const size = n && `${Math.round(n.size / 1e6)} MB`;
  box.innerHTML = `<div class="row"><h2 class="grow">Updates</h2><span class="pill ${n ? 'warn' : u.checked ? 'good' : ''}">${n ? `Version ${esc(n.version)} is out` : u.checked ? 'Up to date' : 'Not checked yet'}</span></div>
   <p class="quiet">This is version ${esc(u.version)}.${u.checked ? ` Checked ${days < 1 ? 'today' : `${count(days, 'day')} ago`}.` : ''}</p>
   ${n?.notes ? `<p class="notes">${esc(n.notes.replace(/\*\*|`/g, ''))}</p>` : ''}
   ${u.error ? `<p class="pill bad" style="white-space:normal">${esc(u.error)}</p>` : ''}
   ${busy === 'get' ? `<progress max="1" value="${u.share}" aria-label="Download"></progress><p class="quiet">Downloading, ${Math.floor(u.share * 100)}% of ${size}. You can go on working.</p>`
    : n && !u.installed ? '<p>This copy runs from its source folder. Update it with <code>git pull</code>.</p>'
    : n ? `<p class="quiet">Bitaqa Desk closes, updates and opens again, locked. It takes about a minute. Customers stay as they are.</p><button class="main" id="ug">${icon('download')}${ready ? 'Install now' : `Update now (${size})`}</button>` : ''}
   ${busy !== 'get' && !ready ? `<button id="uc" ${busy ? 'disabled' : ''}>${icon('refresh-cw')}${busy ? 'Looking…' : 'Look for updates'}</button>` : ''}
   <label class="tick"><input type="checkbox" id="ua" ${u.auto ? 'checked' : ''}><span>Look once a day by itself. Only GitHub is asked, and nothing about you or the customers is sent.</span></label>`;
  const go = what => safe(async () => { await api('update', 'POST', { do: what }); await update(); });
  if ($('#uc')) $('#uc').onclick = go('check');
  if ($('#ug')) $('#ug').onclick = ready ? safe(install) : () => { wanted = true; go('get')(); };
  $('#ua').onchange = e => safe(() => api('update', 'POST', { do: 'auto', on: e.target.checked }))();
  if (busy) return void setTimeout(() => box.isConnected && safe(update)(), 1000);
  if (wanted && ready) { wanted = false; await install(); } else if (u.error) wanted = false;
}
async function install() {
  await api('update', 'POST', { do: 'install' });
  updating = true; $('#top').hidden = true; P = null; editing = null; back = null; tab = ''; // nothing on this page asks for anything until it is back
  app.innerHTML = `<div class="gate"><div class="panel pad stack" role="status" style="width:min(400px,92vw)"><div class="logo">${icon('id-card')}<span>Bitaqa Desk</span></div><p><b>Updating…</b></p><p class="quiet" id="wait">It opens again here by itself, in about a minute.</p></div></div>`;
  let gone = false, shut = 0; // shut: the new one answers already, but nobody is signed in there
  for (const start = Date.now(); ;) {
    await new Promise(r => setTimeout(r, 1000));
    try { const s = await (await fetch('/api/state?peek=1')).json(); if (gone || !s.open && ++shut > 2) return location.reload(); } catch { gone = true; }
    if (Date.now() - start > 240e3) $('#wait').textContent = 'This takes longer than it should. Open Bitaqa Desk from the Start menu; this page then comes back.';
  }
}
$('#news').onclick = () => $('[data-tab=setup]').click();

let linked = null; // is the phone app open? Its box on the Scan page follows by itself
async function follow(on) { if (on === linked) return; linked = on; if (tab !== 'scan' || !$('#phone') || !on && $('#phone img')) return; const ph = await api('phone'); if ($('#phone')) phone(ph, ph.seen > 0); }
let asked = ''; async function pairing() { // the extension wants to connect
  const bar = $('#pairbar'); if (!P) { bar.hidden = true; asked = ''; return; }
  let r; try { r = await api('pair'); } catch { return; }
  follow(r.app).catch(() => {});
  $('#news').hidden = !r.update; $('#news').lastElementChild.textContent = `Version ${r.update} is out`;
  if ((r.code || '') === asked) return; asked = r.code || ''; bar.hidden = !asked; if (!asked) return;
  bar.innerHTML = `<div class="row"><span class="grow">The browser extension wants to connect. Does it show <b>${esc(asked)}</b>?</span><button class="main" id="py">Yes, connect</button><button id="pn">No</button></div>`;
  const say = yes => safe(async () => { await api('pair', 'POST', { code: asked, yes }); bar.hidden = true; toast(yes ? 'Extension connected' : 'Refused'); });
  $('#py').onclick = say(true); $('#pn').onclick = say(false);
}
safe(boot)();
