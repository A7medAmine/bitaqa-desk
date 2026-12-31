const DESK = 'http://127.0.0.1:8777/', API = DESK + 'api/ext/', $ = id => document.getElementById(id);
const LABELS = { last_name_fr: 'Nom', first_name_fr: 'Prénom', last_name_ar: 'اللقب', first_name_ar: 'الاسم', full_name_fr: 'Nom et prénom', full_name_ar: 'اللقب والاسم',
  nin: 'NIN', card_number: 'Card number', birth_date: 'Birth date', sex: 'Sex', birth_act: 'Birth act no.', birth_country: 'Birth country',
  birth_wilaya: 'Birth wilaya', birth_commune: 'Birth commune', issue_date: 'Issue date', expiry_date: 'Expiry date', issuing_authority: 'Issued by', blood_type: 'Blood type',
  licence_number: 'Driving licence no.', licence_categories: 'Licence categories', licence_issue_date: 'Licence issued on', licence_expiry_date: 'Licence expires on', licence_authority: 'Licence issued by',
  phone: 'Phone', email: 'Email', address_fr: 'Adresse', address: 'العنوان', res_wilaya: 'Home wilaya', res_commune: 'Home commune', res_office: 'Post office',
  father_first_fr: 'Prénom du père', mother_last_fr: 'Nom de la mère', mother_first_fr: 'Prénom de la mère', father_first_ar: 'اسم الأب', mother_last_ar: 'لقب الأم', mother_first_ar: 'اسم الأم',
  mother_full_fr: 'Nom et prénom de la mère', mother_full_ar: 'لقب واسم الأم', nationality: 'Nationality', family_status: 'Family situation', profession: 'Profession', site_password: 'Website password' };
// The websites this extension was checked on, each at the page where its form starts. The icons are kept in the
// extension (sites folder), so opening the panel asks nothing of the websites.
const SITES = [
  ['Criminal record', 'e-casier, Ministry of Justice', 'https://e-casier.mjustice.dz/', 'justice'],
  ['Birth certificate 12S', 'Sign-up, Ministry of the Interior', 'https://demande12s.interieur.gov.dz/Ar/WFInscription.aspx', 'interior'],
  ['Lost or stolen documents', 'e-declaration, DGSN police', 'https://www.dgsn.dz/e-declaration', 'police'],
  ['Tax number NIF', 'Personne physique, nifenligne', 'https://nifenligne.mf.gov.dz/PPH/FormulairePhysique.asp', 'dgi'],
  ['Tax stamps', 'Tabioucom', 'https://tabioucom.mf.gov.dz/', 'dgi'],
  ['CNAS non-affiliation certificate', 'El Hanaa', 'https://elhanaa.cnas.dz/attestation_no_affiliation.xhtml', 'cnas'],
  ['CNAS account', 'El Hanaa sign-up', 'https://elhanaa.cnas.dz/inscription.xhtml', 'cnas'],
  ['CASNOS non-affiliation certificate', 'Damancom', 'https://damancom.casnos.dz/non-affiliation', 'casnos'],
  ['CASNOS', 'Damancom', 'https://damancom.casnos.dz/', 'casnos'],
  ['Postal account KYC', 'ECCP, Algérie Poste. Sign in first', 'https://eccp.poste.dz/information-client', 'poste'],
  ['Auto-entrepreneur', 'ANAE sign-up', 'https://anae.dz/user/ae/register', 'anae'],
  ['Dzair Digital Services', 'DZDS', 'https://dzds.dz/', 'dzds']];
let key = '', chosen = null, latest = '';

function el(tag, text, props = {}) { const e = Object.assign(document.createElement(tag), props); if (text) e.textContent = text; return e; }
function msg(text) { $('msg').textContent = text || ''; $('msg').hidden = !text; }
const OFF = 'Bitaqa Desk is not running on this PC. Start it first.';
async function api(path, more = {}) {
  let r;
  try { r = await fetch(API + path, { ...more, headers: { 'X-Bitaqa-Key': key } }); } catch { throw Error(OFF); }
  const j = await r.json();
  if (!r.ok && j.error === 'Locked') { locked(); throw Object.assign(Error('Bitaqa Desk is locked. Unlock it first.'), { locked: true }); }
  if (!r.ok) throw Error(j.error);
  return j;
}
function screen(name) { for (const id of ['connect', 'locked', 'ready']) $(id).hidden = id !== name; }
function locked() { // and no customer stays on the screen
  if (!$('locked').hidden) return;
  screen('locked'); latest = ''; $('list').replaceChildren(); $('values').replaceChildren();
  if (document.hasFocus()) $('pw').focus();
}
$('locked').onsubmit = async e => {
  e.preventDefault(); msg('');
  const password = $('pw').value, buttons = $('locked').querySelectorAll('button'), open = e.submitter?.value === 'open';
  $('pw').value = ''; buttons.forEach(b => b.disabled = true);
  try { // include: the browser keeps the session, so the app's page is open too
    await api('unlock', { method: 'POST', credentials: 'include', body: JSON.stringify({ password }) });
    await refresh(); if (open) await openDesk();
  } catch (e) {
    msg(e.locked ? 'Bitaqa Desk was updated but is still running the old version. Close it, start it again, then unlock it.' : e.message); $('msg').dataset.kind = '';
  }
  buttons.forEach(b => b.disabled = false); if (!$('locked').hidden) $('pw').focus();
};

async function refresh() {
  if (!key) return screen('connect');
  try {
    const rows = await api('people?q=' + encodeURIComponent($('q').value));
    screen('ready'); if ($('msg').dataset.kind === 'conn') msg('');
    inbox();
    const sig = JSON.stringify(rows);
    if (sig === latest) return;
    latest = sig;
    if (!rows.some(p => p.id === chosen) && !$('q').value) chosen = rows[0]?.id || null; // newest customer
    draw(rows);
  } catch (e) {
    if (e.message === 'Wrong connection key') screen('connect');
    latest = '';
    if (!e.locked) { msg(e.message); $('msg').dataset.kind = 'conn'; } else if ($('msg').dataset.kind === 'conn') msg('');
  }
}
// Cards sent from the phone can't be filled in before a person has checked them on the PC.
async function inbox() {
  let n = 0; try { const s = await api('status'); n = s.waiting; await renew(s.extension); } catch { /* an older Bitaqa Desk doesn't say */ }
  $('inbox').hidden = !n; $('inbox').firstElementChild.textContent = `${n} scanned card${n === 1 ? '' : 's'} to check`;
}
// An update of Bitaqa Desk replaces the files of this extension; the browser takes them when the extension is restarted.
async function renew(there) {
  const old = !!there && there !== chrome.runtime.getManifest().version;
  if (old && $('old').hidden) {
    const tried = (await chrome.storage.local.get('restarted')).restarted === there; // restarted, and still not that one
    $('old').firstElementChild.textContent = tried ? 'Bitaqa Desk came with another version of this extension. In Bitaqa Desk, open Setup and load its folder again.'
      : 'Bitaqa Desk was updated, and this extension with it. Restart it, open it again, and reload the website you were on.';
    $('old').lastElementChild.hidden = tried;
  }
  $('old').hidden = !old;
}
$('old').lastElementChild.onclick = async () => {
  const { ask } = await chrome.storage.session.get('ask'); // kept in memory only, so a restart forgets it
  if (Object.keys(ask || {}).length) { msg('First save or drop what was typed on the website, it is waiting below.'); $('msg').dataset.kind = ''; return; }
  await chrome.storage.local.set({ restarted: (await api('status')).extension });
  chrome.runtime.reload();
};
async function openDesk() {
  try { await fetch(DESK); } catch { msg(OFF); $('msg').dataset.kind = 'conn'; return; }
  const [tab] = await chrome.tabs.query({ url: DESK });
  if (!tab) return chrome.tabs.create({ url: DESK });
  // Another title: the tab shows the browser's own error page, from when the app was closed.
  await chrome.tabs.update(tab.id, { active: true, ...(tab.title === 'Bitaqa Desk' ? {} : { url: DESK }) });
  await chrome.windows.update(tab.windowId, { focused: true });
}
$('open').onclick = $('desk').onclick = openDesk;
function draw(rows) {
  $('list').replaceChildren(...rows.slice(0, 6).map(p => {
    const b = el('button', p.name, { className: 'p' + (p.id === chosen ? ' on' : '') });
    b.append(el('small', [p.birth_date?.split('-').reverse().join('/'), 'NIN …' + p.nin_end].join('  ')));
    b.onclick = () => { chosen = p.id; $('result').hidden = true; draw(rows); };
    return b;
  }));
  if (!rows.length) $('list').append(el('p', 'No customer found.'));
  $('fill').disabled = !chosen;
  showValues(); showWaiting();
}
function flat(profile, k) {
  const v = profile[k];
  if (k.startsWith('full_name')) { const l = k.slice(-2); return [profile['last_name_' + l], profile['first_name_' + l]].filter(Boolean).join(' '); }
  if (k.endsWith('_date')) return (v || '').split('-').reverse().join('/');
  if (k === 'family_status') return { C: 'Célibataire', M: 'Marié(e)', D: 'Divorcé(e)', V: 'Veuf(ve)' }[v];
  return v && typeof v === 'object' ? v.fr : v;
}
// ---- typed on the website, waiting for a yes ----
async function showWaiting() {
  const { ask = {}, saved } = await chrome.storage.session.get(['ask', 'saved']), box = $('keep'), mine = ask[chosen];
  box.replaceChildren(); box.hidden = true;
  if (saved && saved.pid === chosen && Date.now() - saved.at < 60000) { box.append(el('p', 'Saved for next time: ' + saved.keys.map(k => LABELS[k]).join(', '))); box.hidden = false; }
  if (!mine) return;
  box.hidden = false;
  const name = $('list').querySelector('.on')?.firstChild.textContent || 'this customer', ul = el('ul');
  ul.append(...Object.entries(mine).map(([k, v]) => el('li', `${LABELS[k]}: ${v.new}` + (v.old ? ` (saved now: ${v.old})` : ''))));
  const yes = el('button', 'Save'), no = el('button', 'Ignore');
  yes.onclick = async () => {
    yes.disabled = true; msg('');
    const r = await chrome.runtime.sendMessage({ typed: { pid: chosen, mode: Object.values(mine).some(v => v.old === null) ? 'auto' : 'force', values: Object.fromEntries(Object.entries(mine).map(([k, v]) => [k, v.new])) } });
    if (r.error) { msg(r.error); $('msg').dataset.kind = ''; }
  };
  no.onclick = () => chrome.runtime.sendMessage({ drop: chosen });
  box.append(el('b', `Typed on the website. Save for ${name}?`), ul, yes, ' ', no);
}
chrome.storage.session.onChanged.addListener(showWaiting);
async function showValues() {
  const id = chosen; if (!id) return $('values').replaceChildren();
  try {
    const p = await api('person/' + id);
    // The e-mail password comes only while this list is open. An older Bitaqa Desk doesn't give it.
    const mail = $('copies').open ? await api(`person/${id}/mailbox`).catch(() => ({})) : {};
    if (id !== chosen) return; // another customer was chosen meanwhile
    const row = (label, text, name, act) => {
      const s = el('span'), b = el('button', name); s.append(el('small', label), text);
      b.onclick = async () => { try { await act(); } catch (e) { msg(e.message); $('msg').dataset.kind = ''; return; } if (name !== 'Copy') return showValues(); b.textContent = 'Copied'; setTimeout(() => b.textContent = 'Copy', 1200); };
      return [s, b];
    };
    // Through the app, so it stays out of the clipboard history and leaves the clipboard after a minute.
    const secret = async () => { if (!(await api(`person/${id}/clip`, { method: 'POST' })).ok) await navigator.clipboard.writeText(mail.email_password); };
    const rows = Object.keys(LABELS).filter(k => k !== 'email' && flat(p, k)).flatMap(k => row(LABELS[k], flat(p, k), 'Copy', () => navigator.clipboard.writeText(flat(p, k))));
    const first = p.email ? row(p.email_made ? 'Email, suggested from the name' : 'Email', p.email, 'Copy', () => navigator.clipboard.writeText(p.email))
      : 'email' in mail && !mail.email_password ? row('Email and password', 'None yet', 'Suggest', () => api(`person/${id}/mailbox`, { method: 'POST' })) : [];
    $('values').replaceChildren(...first, ...(mail.email_password ? row('Email password', mail.email_password, 'Copy', secret) : []), ...rows);
  } catch { /* shown by refresh */ }
}
$('copies').ontoggle = showValues;

// ---- the page ----
async function page() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  let url; try { url = new URL(tab.url || tab.pendingUrl); } catch { url = null; }
  if (!url || !/^https?:$/.test(url.protocol)) throw Error('Open the website form first, then press Fill.');
  return { tab, url, mapKey: 'map:' + url.origin + url.pathname };
}
async function allowed(url) {
  const origins = [url.origin + '/*'];
  return await chrome.permissions.contains({ origins }) || await chrome.permissions.request({ origins });
}
async function inject(tabId, func, args) {
  const target = { tabId, allFrames: true };
  await chrome.scripting.executeScript({ target, files: ['fill.js'] });
  return (await chrome.scripting.executeScript({ target, func, args })).map(r => r.result).filter(Boolean);
}
$('fill').onclick = async () => {
  msg(''); $('fill').disabled = true; $('fill').textContent = 'Filling…';
  try {
    const { tab, url, mapKey } = await page();
    if (!await allowed(url)) throw Error('The extension needs your permission for this website.');
    const map = (await chrome.storage.local.get(mapKey))[mapKey] || [];
    const profile = await api('person/' + chosen), job = 'job:' + tab.id, finished = 'done:' + tab.id;
    await chrome.storage.session.remove(finished);
    await chrome.storage.session.set({ ['tab:' + tab.id]: { pid: chosen, origin: url.origin, at: Date.now() },
      [job]: { pid: chosen, map, page: url.origin + url.pathname, frame: 0, at: Date.now(), rounds: 0 } });
    let res = null;
    try { res = await inject(tab.id, (p, m, id) => window.__bitaqa.fill(p, m, id), [profile, map, chosen]); } catch (e) { res = null; }
    // e-casier reloads itself while it is being filled; the new page carries on and tells us when it is done.
    await new Promise(r => setTimeout(r, 300));
    const now = await chrome.storage.session.get([job, finished]);
    if (now[job]?.rounds || now[finished] || !res?.length && (await chrome.tabs.get(tab.id)).status === 'loading') {
      $('fill').textContent = 'The site is reloading, still filling…';
      for (const end = Date.now() + 120e3; ;) {
        const got = (await chrome.storage.session.get(finished))[finished];
        if (got) { res = [got]; break; }
        if (Date.now() > end) { await chrome.storage.session.remove(job); throw Error('The site reloaded and did not come back in time. Press Fill again.'); }
        await new Promise(r => setTimeout(r, 300));
      }
    }
    await chrome.storage.session.remove([job, finished]);
    if (!res) throw Error('The page changed while it was being filled. Press Fill again.');
    report(url.hostname, res.flatMap(r => r.done), res.flatMap(r => r.failed), res.flatMap(r => r.left));
  } catch (e) { msg(e.message); $('msg').dataset.kind = ''; }
  $('fill').disabled = false; $('fill').textContent = 'Fill this page';
};
function report(host, done, failed, left) {
  const box = $('result'), items = (title, list) => { const d = el('div'); d.append(el('b', title)); const u = el('ul'); u.append(...list.map(x => el('li', x))); d.append(u); return d; };
  box.replaceChildren(el('p', `${done.length} field${done.length === 1 ? '' : 's'} filled on ${host}`)); box.hidden = false;
  box.classList.toggle('warn', failed.length > 0);
  if (failed.length) box.append(items('Check these yourself', failed.map(f => `${LABELS[f.key]}: ${f.why}`)));
  if (left.length) box.append(items('Still empty', left));
  if (done.includes('site_password')) box.append(el('p', "The password for this website is on the customer's page in Bitaqa Desk."));
  if (done.length) box.append(el('p', 'Read the form before you send it.'));
}
$('teach').onclick = async () => {
  msg('');
  try {
    const { tab, url, mapKey } = await page();
    if (!await allowed(url)) throw Error('The extension needs your permission for this website.');
    $('teach').textContent = 'Click the field on the page…';
    // Every frame listens; the one that gets the click wins and tells the others to stop.
    const token = crypto.randomUUID();
    const got = await new Promise((resolve, reject) => {
      const timer = setTimeout(() => finish(null), 30000);
      const on = (m, s) => { if (s.id === chrome.runtime.id && s.tab?.id === tab.id && m.picked && m.token === token) finish(m.picked); };
      const finish = v => { clearTimeout(timer); chrome.runtime.onMessage.removeListener(on); inject(tab.id, () => window.__bitaqa.stopPick(), []).catch(() => {}); resolve(v); };
      chrome.runtime.onMessage.addListener(on);
      inject(tab.id, (t, k) => window.__bitaqa.pick(t, k), [token, $('what').value]).catch(reject);
    });
    if (got) {
      const map = ((await chrome.storage.local.get(mapKey))[mapKey] || []).filter(m => m.sel !== got.sel);
      map.push({ sel: got.sel, key: $('what').value });
      await chrome.storage.local.set({ [mapKey]: map });
      msg(`Learned: "${got.label || 'this field'}" is ${$('what').selectedOptions[0].textContent}. Press Fill again.`);
    } else msg('No field was clicked.');
  } catch (e) { msg(e.message); }
  $('msg').dataset.kind = ''; $('teach').textContent = 'Now click the field on the page';
};
$('forget').onclick = async () => { try { await chrome.storage.local.remove((await page()).mapKey); msg('Forgotten.'); } catch (e) { msg(e.message); } $('msg').dataset.kind = ''; };
$('pair').onclick = async () => {
  msg(''); $('pair').disabled = true;
  try {
    const nonce = crypto.randomUUID() + crypto.randomUUID();
    for (const end = Date.now() + 110e3; ;) {
      let r; try { r = await fetch(API + 'pair', { method: 'POST', headers: { 'X-Bitaqa-Pair': nonce } }); } catch { throw Error('Bitaqa Desk is not running on this PC. Start it first.'); }
      const j = await r.json();
      if (!r.ok) throw Error(j.error === 'Locked' ? 'Unlock Bitaqa Desk first, then press Connect.' : j.error === 'Wrong connection key' ? 'Close Bitaqa Desk and start it again, it is an older version.' : j.error);
      if (j.key) { key = j.key; await chrome.storage.local.set({ key }); latest = ''; await refresh(); break; }
      $('how').textContent = `Now look at Bitaqa Desk: if it shows ${j.code}, press Yes there.`;
      if (Date.now() > end) throw Error('Nobody said yes in Bitaqa Desk. Press Connect to try again.');
      await new Promise(r => setTimeout(r, 1000));
    }
  } catch (e) { msg(e.message); $('msg').dataset.kind = ''; $('how').textContent = 'Open Bitaqa Desk on this PC, then press Connect and say yes there. Only once.'; }
  $('pair').disabled = false;
};
$('connect').onsubmit = async e => { e.preventDefault(); key = $('key').value.trim(); await chrome.storage.local.set({ key }); msg(''); refresh(); };
$('q').oninput = refresh;
$('sites').lastElementChild.append(...SITES.map(([name, what, href, icon]) => {
  const a = el('a', '', { href, title: new URL(href).hostname }), text = el('span', name);
  text.append(el('small', what));
  a.append(el('img', '', { src: `sites/${icon}.png`, alt: '', width: 32, height: 32 }), text);
  a.onclick = e => { e.preventDefault(); chrome.tabs.create({ url: href }); };
  return a;
}));
chrome.storage.local.get('sites_closed').then(s => { $('sites').open = !s.sites_closed; $('sites').ontoggle = () => chrome.storage.local.set({ sites_closed: !$('sites').open }); });
$('what').append(...Object.entries(LABELS).filter(([k]) => k !== 'nationality' && k !== 'res_office').map(([value, t]) => el('option', t, { value })), el('option', 'Leave this field alone', { value: 'skip' }));
chrome.storage.local.get('key').then(s => { key = s.key || ''; refresh(); setInterval(refresh, 2500); });
