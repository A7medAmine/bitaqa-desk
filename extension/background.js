chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });

// Information typed on a website goes from the page to Bitaqa Desk through here, so it works with the panel closed.
// What still needs a decision waits in session storage: memory only, never on disk, gone when the browser closes.
const waiting = async change => { // one change at a time
  const all = (await chrome.storage.session.get('ask')).ask || {};
  change(all);
  await chrome.storage.session.set({ ask: all });
  const n = Object.values(all).reduce((s, a) => s + Object.keys(a).length, 0);
  chrome.action.setBadgeText({ text: n ? String(n) : '' });
};
let line = Promise.resolve();
const queue = job => { const r = line.then(job); line = r.catch(() => {}); return r; };

async function send(pid, values, mode) { // mode: auto (fill empty boxes), ask (decide in the panel), force (decided)
  let saved = [], ask = {}, error = '';
  try {
    const { key } = await chrome.storage.local.get('key');
    const r = await fetch('http://127.0.0.1:8777/api/ext/person/' + encodeURIComponent(pid), {
      method: 'POST', headers: { 'X-Bitaqa-Key': key || '' }, body: JSON.stringify({ values, mode }) });
    const j = await r.json();
    if (r.status === 404 && j.error === 'Not found') throw Error('Bitaqa Desk was updated but is still running the old version. Close it, start it again, then press Save.');
    if (!r.ok) throw Error(j.error);
    ({ saved, ask } = j);
  } catch (e) { // closed or locked: keep it until it can be saved
    error = e.message;
    if (error !== 'This customer was deleted') ask = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, { new: v, old: null }])); // null: not compared yet
  }
  await waiting(all => {
    const mine = { ...all[pid] };
    for (const k of [...saved, ...Object.keys(values)]) delete mine[k];
    all[pid] = { ...mine, ...ask };
    if (!Object.keys(all[pid]).length) delete all[pid];
  });
  if (saved.length) await chrome.storage.session.set({ saved: { pid, keys: saved, at: Date.now() } });
  return { saved, ask, error };
}
// A password for the website in this tab, or one the person typed there. Which website it is comes from the browser, not
// from the page, and only the customer chosen for this tab is asked for.
async function account({ pid, ...asked }, sender) {
  const name = 'tab:' + sender.tab.id, tab = (await chrome.storage.session.get(name))[name];
  if (tab?.pid !== pid) throw Error('Press Fill this page again');
  const { key } = await chrome.storage.local.get('key');
  let r;
  try {
    r = await fetch('http://127.0.0.1:8777/api/ext/person/' + encodeURIComponent(pid) + '/account', {
      method: 'POST', headers: { 'X-Bitaqa-Key': key || '' }, body: JSON.stringify({ ...asked, site: new URL(sender.url).hostname }) });
  } catch { throw Error('Bitaqa Desk is not running on this PC'); }
  const j = await r.json();
  if (r.status === 404 && j.error === 'Not found') throw Error('Bitaqa Desk was updated but is still running the old version. Close it, start it again, then press Fill again');
  if (!r.ok) throw Error(j.error === 'Locked' ? 'Bitaqa Desk is locked. Unlock it first' : j.error);
  return j;
}
// Whose form is in this tab? And was the page reloaded by the site in the middle of filling?
async function whose(sender) {
  const id = sender.tab.id, url = new URL(sender.url), s = await chrome.storage.session.get(['tab:' + id, 'job:' + id]);
  const t = s['tab:' + id], job = s['job:' + id];
  if (job && sender.frameId === job.frame && url.origin + url.pathname === job.page && Date.now() - job.at < 180e3 && job.rounds < 8) {
    await chrome.storage.session.set({ ['job:' + id]: { ...job, rounds: job.rounds + 1 } });
    const { key } = await chrome.storage.local.get('key');
    const r = await fetch('http://127.0.0.1:8777/api/ext/person/' + encodeURIComponent(job.pid), { headers: { 'X-Bitaqa-Key': key || '' } });
    if (r.ok) return { pid: job.pid, job: { profile: await r.json(), map: job.map } };
  }
  return t && t.origin === url.origin && Date.now() - t.at < 3600e3 ? { pid: t.pid } : null;
}
chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (m.typed) queue(() => send(m.typed.pid, m.typed.values, m.typed.mode)).then(reply);
  else if (m.account && sender.tab) queue(() => account(m.account, sender)).then(reply, e => reply({ error: e.message }));
  else if (m.drop) queue(() => waiting(all => { delete all[m.drop]; })).then(() => reply(true));
  else if (m.whose && sender.tab) whose(sender).then(reply, () => reply(null));
  else if (m.filled && sender.tab) chrome.storage.session.remove('job:' + sender.tab.id)
    .then(() => chrome.storage.session.set({ ['done:' + sender.tab.id]: m.filled }));
  else return;
  return true;
});
chrome.tabs.onRemoved.addListener(id => chrome.storage.session.remove(['tab:' + id, 'job:' + id, 'done:' + id]));
