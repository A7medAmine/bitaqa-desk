// Runs inside the website's page. Finds fields, fills them, then reads each one back.
// It never presses Send, ticks a box or touches a CAPTCHA or password.
(() => {
  if (window.__bitaqa) return;
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const norm = s => (s || '').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f\u064b-\u0655\u0640]/g, '')
    .replace(/ى/g, 'ي').replace(/ة/g, 'ه').replace(/[^a-z0-9\u0600-\u06ff]+/g, ' ').replace(/(^| )ال(?=[\u0600-\u06ff]{2})/g, '$1').trim();

  // ---- which piece of information does this field want? ----
  const NEVER = /captcha|cpatcha|password|passe|\botp\b|\bpin\b|recherch|search|filter|filtre|utilisateur|username|\blogin\b|conjoint|epou|employeur|entreprise|societe|enfant|garant|jeune fille|marital|حساب|مرور|رمز|زوج|بحث|مستخدم|شركه|طفل/;
  function classify(text) {
    const t = norm(text), arabicText = /[\u0600-\u06ff]/.test(t);
    const has = r => r.test(t);
    if (!t || has(NEVER)) return null;
    if (has(/مفترض|presume/)) return null; // "is your birth date presumed?" is a yes/no question
    // "رقم بطاقة التعريف الوطنية" is the card's number and may stand beside the NIN, "رقم التعريف الوطني".
    if (has(/\bnin\b|identification national|identifiant national|national id|تعريفي? وطني/) && !has(/بطاقه|\bcarte\b|\bcard\b|date|تاريخ/)) return 'nin';
    const father = has(/\bpere\b|father|(^| )(اب|والد)( |$)/), mother = has(/\bmere\b|mother|(^| )(ام|والده)( |$)/);
    const ar = has(/arabe|arabic|عربي|\bar\b/) || (arabicText && !has(/لاتيني|فرنسي|latin|francais/)) ? 'ar' : 'fr';
    const first = has(/prenom|first name|given|(^| )اسم/), last = has(/\bnom\b|surname|last name|family|لقب/);
    if (has(/جنسيه|nationalit/)) return has(/مزدوج|double|اخري|autre/) ? null : 'nationality';
    if (has(/حاله (عا[يئ]ليه|مدنيه)|situation (de )?(familiale|matrimoniale)|etat civil/)) return 'family_status';
    if (has(/\bprofession\b|(^| )مهنه|(^| )وظيفه/) && !father && !mother) return 'profession';
    if (father) return first || last || !mother && has(/\bpere\b$/) ? (last && !first ? null : 'father_first_' + ar) : null;
    if (mother) return first && last ? 'mother_full_' + ar : last ? 'mother_last_' + ar : first ? 'mother_first_' + ar : null;
    if (has(/\bacte\b|عقد ميلاد|شهاده ميلاد/)) return has(/date|annee|تاريخ|سنه/) ? null : 'birth_act';
    const birth = has(/naiss|birth|\bnee?\b|ميلاد|ازدياد/), place = has(/commune|بلديه/) ? 'commune' : has(/wilaya|ولايه/) ? 'wilaya' : '';
    if (place) return has(/deliv|emission|اصدار|travail|عمل/) ? null : (birth ? 'birth_' : 'res_') + place;
    if (birth && has(/pays|country|بلد|دوله/)) return 'birth_country';
    if (birth && has(/lieu|place|مكان/)) return 'birth_commune';
    if (birth) return has(/date|\bne|تاريخ|birth/) ? 'birth_date' : null;
    if (has(/expir|validite|انتهاء|صلاحيه/)) return 'expiry_date';
    if (has(/date|تاريخ/)) return has(/deliv|emission|issue|اصدار/) ? 'issue_date' : null;
    if (has(/(num|no|n) .*(carte|cni|piece)|card number|رقم بطاقه/) && !has(/bancaire|chifa|edahabia|دهبيه|ذهبيه|شفاء/)) return 'card_number';
    if (has(/\bsexe?\b|genre|gender|جنس( |$)/) && !has(/جنسيه/)) return 'sex';
    if (has(/mail|courriel|بريد/)) return 'email';
    if (has(/tel\b|telephone|mobile|phone|portable|هاتف|جوال/)) return 'phone';
    if (has(/sanguin|blood|زمره|فصيله/)) return 'blood_type';
    if (has(/adresse|address|عنوان/) && !has(/\bip\b/)) return 'address';
    if (first && last) return 'full_name_' + ar;
    if (last) return 'last_name_' + ar;
    if (first) return 'first_name_' + ar;
    return null;
  }

  const all = (sel, root = document) => [...root.querySelectorAll(sel)];
  const byId = id => id && document.getElementById(id);
  function labels(e) { // best description first
    const out = [], add = x => { const s = (typeof x === 'string' ? x : x && x.textContent || '').trim(); if (s && s.length < 140) out.push(s); };
    const id = e.id || '', box = e.closest('.ui-selectonemenu,.ui-calendar,.ng-select,.select2-container');
    for (const i of [id, box && box.id, box && box.id + '_focus', id.replace(/_input$/, '_focus'), id.replace(/_input$/, '')]) if (i) all('label[for="' + CSS.escape(i) + '"]').forEach(add);
    if (!/radio|checkbox/.test(e.type)) add(e.closest('label'));
    (e.getAttribute('aria-labelledby') || '').split(/\s+/).forEach(i => add(byId(i)));
    add(e.getAttribute('aria-label')); add(e.closest('mat-form-field,.form-floating,.el-form-item')?.querySelector('label'));
    const hint = (e.placeholder || e.getAttribute('data-placeholder') || '').trim();
    if (!/^(ex\b|ex[ae]mple|jj|dd|aaaa|yyyy|[\d\W_]*$)/i.test(hint) || /[\u0600-\u06ff]/.test(hint)) add(hint); // "JJ/MM/AAAA" is an example, not a name
    let n = e; // the text just before the field, as in old table layouts
    for (let up = 0; up < 4 && n && !out.length; up++, n = n.parentElement) {
      for (let p = n.previousElementSibling; p; p = p.previousElementSibling) {
        const icon = p.matches('i,svg,.material-icons') ? p : p.querySelector('i,svg,.material-icons');
        if (icon && p.textContent.trim() === icon.textContent.trim() && !p.querySelector('input,select,textarea')) continue; // an icon's text is its name, "date_range"
        if (p.matches('legend')) break; // a title for the whole group, not for this field
        const dots = all('input[type=radio]', p); // "(o) born on  ( ) presumed in  [____]": the chosen one names the box
        if (dots.length && !p.querySelector('input:not([type=hidden]):not([type=radio]),select,textarea')) { add(dots.find(r => r.checked)?.nextElementSibling); break; }
        if (p.matches('input,select,textarea') || p.querySelector('input:not([type=hidden]),select,textarea')) break;
        if (p.textContent.trim()) { add(p); break; }
      }
    }
    return out;
  }
  const names = e => [e.getAttribute('formcontrolname'), e.name, e.id].filter(Boolean);
  const visible = e => { const b = e.closest('.ui-selectonemenu,mat-radio-button,.ui-radiobutton') || e, r = b.getBoundingClientRect(); return r.width > 2 && r.height > 2 && getComputedStyle(b).visibility !== 'hidden'; };
  const SKIP = 'input[type=hidden],input[type=password],input[type=checkbox],input[type=submit],input[type=button],input[type=image],input[type=file],input[type=reset],input[type=search],[id$=_focus],[id$=_filter]';
  const fields = () => all('input,select,textarea,mat-select,ng-select,[role=combobox]').filter(e =>
    !e.matches(SKIP) && (!e.disabled || calendarButton(e)) && visible(e) && !(e.matches('input') && e.closest('ng-select,mat-select')) && !(e.matches('[role=combobox]') && e.closest('.ui-selectonemenu')));
  function want(e) {
    const ls = labels(e);
    if (ls.some(l => NEVER.test(norm(l))) || names(e).some(n => NEVER.test(norm(n)))) return null;
    // One label can stand for two lists, "birth commune: [choose the wilaya] [choose the commune]": the list's own first line knows.
    const inside = e.matches('select') && e.options.length ? classify(e.options[0].text) : null, place = /_(wilaya|commune)$/;
    for (const l of ls) { const k = classify(l); if (k) return place.test(k) && place.test(inside || '') ? k.replace(place, inside.match(place)[0]) : refine(k, e); }
    if (inside) return inside;
    // Technical names only when there is no human label, so "nom_rue" can't win over "Adresse".
    if (!ls.length) for (const n of names(e)) { const k = classify(n); if (k) return refine(k, e); }
    return null;
  }
  const refine = (k, e) => /_fr$/.test(k) && names(e).some(n => /arab|(^|_)ar$/i.test(n)) ? k.replace(/_fr$/, '_ar') : k;
  function selector(e) {
    const fc = e.getAttribute('formcontrolname');
    if (fc) return `[formcontrolname="${CSS.escape(fc)}"]`;
    if (e.id && !/(^|[-_:])(mat|cdk|j_idt|react|radix|:r)|\d{3,}|-\d+$/i.test(e.id)) return '#' + CSS.escape(e.id);
    if (e.name) return `${e.tagName.toLowerCase()}[name="${CSS.escape(e.name)}"]`;
    const parts = [];
    for (let n = e; n && n !== document.body; n = n.parentElement) parts.unshift(n.tagName.toLowerCase() + ':nth-child(' + ([...n.parentElement.children].indexOf(n) + 1) + ')');
    return 'body>' + parts.join('>');
  }

  // ---- matching list options: sites spell places differently (OUM EL BOAUGHI, Tamanghasset, M'SILA) ----
  const tight = s => norm(s).replace(/^\d+ /, '').replace(/ /g, '');
  function alike(a, b) { // 0..1, shared letter pairs
    if (a === b) return 1; if (a.length < 3 || b.length < 3) return 0;
    const g = s => { const m = new Map(); for (let i = 0; i < s.length - 1; i++) m.set(s.slice(i, i + 2), (m.get(s.slice(i, i + 2)) || 0) + 1); return m; };
    const x = g(a), y = g(b); let n = 0; for (const [k, v] of x) n += Math.min(v, y.get(k) || 0);
    return 2 * n / (a.length + b.length - 2);
  }
  const ODD = { 34: 'برج بوعربرج', 55: 'توقرت' }; // spellings seen on dzds.dz that are too far from the official ones
  function best(options, v) { // options: [{text, value, ref}]
    return pickBest(options, v) || (v.old ? pickBest(options, v.old) : null); // sites that only know the 58 older wilayas
  }
  function pickBest(options, v) {
    const real = options.filter(o => o.text && !/choisi|select|^-+$|اختر/i.test(norm(o.text)) || /^[MFH]$/.test(o.value));
    const targets = Array.isArray(v) ? v.map(tight) : typeof v === 'object' ? [v.fr, v.ar, v.code && ODD[v.code]].filter(Boolean).map(tight) : [tight(v)];
    const exact = real.filter(o => targets.includes(tight(o.text)));
    if (exact.length === 1) return exact[0];
    if (v.code) { // same official number and a similar name
      const c = (exact.length ? exact : real).find(o => (o.value === v.code || norm(o.text).startsWith(v.code + ' ')) && (exact.length || targets.some(t => alike(t, tight(o.text)) > .4)));
      if (c) return c;
    }
    if (exact.length) return null;
    const ranked = real.map(o => [Math.max(...targets.map(t => alike(t, tight(o.text)))), o]).sort((a, b) => b[0] - a[0]);
    return ranked[0] && ranked[0][0] >= .7 && ranked[0][0] - (ranked[1]?.[0] || 0) > .08 ? ranked[0][1] : null;
  }

  // ---- writing values the way a person would, so the site notices ----
  function type(e, v) {
    e.focus();
    Object.getOwnPropertyDescriptor((e.matches('textarea') ? HTMLTextAreaElement : HTMLInputElement).prototype, 'value').set.call(e, v);
    e.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText' }));
    e.dispatchEvent(new Event('change', { bubbles: true })); e.blur();
    e.dispatchEvent(new FocusEvent('blur')); // some pages only tidy the value on blur, and a background tab sends none
  }
  const press = e => ['mouseover', 'mousedown', 'mouseup', 'click'].forEach(t => e.dispatchEvent(new MouseEvent(t, { bubbles: true, cancelable: true, view: window })));
  async function until(fn, ms) { for (const end = Date.now() + ms; ;) { const r = fn(); if (r || Date.now() > end) return r; await wait(150); } }

  const latinDigits = s => (s || '').replace(/[\u0660-\u0669\u06f0-\u06f9]/g, c => c.charCodeAt() & 15);
  const calendarButton = e => e.closest('mat-form-field')?.querySelector('mat-datepicker-toggle button:not([disabled])');
  // Angular Material calendar: pick year, month, day by clicking, as a person would. Typing depends on the
  // site's language settings (many refuse it or swap day and month); the calendar is the same everywhere.
  async function pickInCalendar(e, iso) {
    const [y, m, d] = iso.split('-').map(Number), open = () => document.querySelector('mat-calendar');
    const cells = view => all(view + ' .mat-calendar-body-cell'), number = c => +latinDigits(c.textContent).replace(/\D/g, '');
    const choose = c => c && !c.matches('.mat-calendar-body-disabled,[aria-disabled=true]') && (c.click(), true);
    const pressIn = sel => { const b = open()?.querySelector(sel); return !!b && !b.disabled && b.getAttribute('aria-disabled') !== 'true' && (b.click(), true); };
    const picked = async () => {
      if (!open()) (calendarButton(e) || e).click();
      if (!await until(open, 1500)) return false;
      // The title button goes day view -> years, and from any other view back to days.
      for (let i = 0; i < 3 && !cells('mat-multi-year-view').length; i++) { if (!pressIn('.mat-calendar-period-button')) return false; await wait(60); }
      for (let page = 0; page < 12; page++) {
        const years = cells('mat-multi-year-view'), hit = years.find(c => number(c) === y);
        if (hit) { if (!choose(hit)) return false; break; }
        if (!years.length || !pressIn(y < number(years[0]) ? '.mat-calendar-previous-button' : '.mat-calendar-next-button')) return false;
        await wait(60);
      }
      const months = await until(() => { const c = cells('mat-year-view'); return c.length === 12 && c; }, 1000);
      if (!months || !choose(months[m - 1])) return false;
      const days = await until(() => { const c = cells('mat-month-view'); return c.length > 27 && c; }, 1000);
      if (!days || number(days[d - 1] || days[0]) !== d || !choose(days[d - 1])) return false;
      return !!await until(() => !open() && e.value, 1500);
    };
    const hide = document.head.appendChild(document.createElement('style')); // no flashing while we click
    hide.textContent = '.cdk-overlay-container{opacity:0!important}';
    let ok = false;
    try { ok = await picked(); } finally { setTimeout(() => hide.remove(), 300); }
    if (open()) { document.querySelector('.cdk-overlay-backdrop')?.click(); await until(() => !open(), 1000); }
    const seen = (latinDigits(e.value).match(/\d+/g) || []).map(Number);
    return ok && !e.classList.contains('ng-invalid') && seen.includes(d) && (seen.includes(y) || seen.includes(y % 100));
  }
  // Element UI (Vue) date box: it keeps showing what was typed until its panel closes, then only what it accepted.
  async function putElementDate(e, iso) {
    const [y, m, d] = iso.split('-');
    // The site builds its calendar on the first focus and ignores dates until then. While the
    // extension panel has the keyboard, the browser sends the page no focus event, so send one.
    e.focus(); e.dispatchEvent(new FocusEvent('focus')); await wait(120);
    for (const v of [`${y}/${m}/${d}`, iso, `${d}/${m}/${y}`, `${d}-${m}-${y}`]) {
      type(e, v); await wait(60);
      e.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true })); await wait(200);
      if (e.value === v && !e.closest('.el-form-item.is-error')) return true;
    }
    type(e, ''); return false;
  }
  async function putDate(e, iso) {
    if (e.closest('.el-date-editor')) return putElementDate(e, iso);
    const [y, m, d] = iso.split('-'), dmy = `${d}/${m}/${y}`, shows = () => e.value.replace(/[.\- ]/g, '/').trim();
    if (calendarButton(e) || e.matches('.mat-datepicker-input')) { if (await pickInCalendar(e, iso)) return true; if (e.disabled) return false; }
    if (e.type === 'date') { type(e, iso); return e.value === iso; }
    // CASNOS reads 03/04 as March 4th without warning, so each try is read back before it counts.
    const isoFirst = e.getAttribute('aria-haspopup') === 'dialog' || /y{4}.?m|a{4}.?m/i.test(e.placeholder || '');
    for (const v of isoFirst ? [iso, dmy] : [dmy, iso, d + m + y]) {
      type(e, v); await wait(250);
      if ((shows() === dmy || shows() === `${y}/${m}/${d}`) && !e.classList.contains('ng-invalid')) { e.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); return true; }
    }
    type(e, ''); return false; // an empty date is safer than a wrong one
  }
  async function putChoice(sel, e, v) {
    if (e.matches('select')) {
      const o = await until(() => best([...(document.querySelector(sel) || e).options].map(o => ({ text: o.text, value: o.value })), v), 8000);
      const now = document.querySelector(sel) || e;
      if (!o) return false;
      now.value = o.value;
      now.dispatchEvent(new Event('input', { bubbles: true })); now.dispatchEvent(new Event('change', { bubbles: true }));
      await wait(100);
      const label = now.closest('.ui-selectonemenu')?.querySelector('.ui-selectonemenu-label'); // PrimeFaces shows its own copy
      if (label && label.textContent !== o.text) label.textContent = o.text;
      return now.value === o.value;
    }
    // Custom lists (Angular Material, ng-select, ...): open, then click the matching line.
    const list = '.el-select-dropdown__item:not(.is-disabled),[role=option],mat-option,.ng-option,.ant-select-item-option,.select2-results__option';
    const close = async () => { document.querySelector('.cdk-overlay-backdrop')?.click(); if (e.closest('.el-select')) press(document.body); e.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await wait(350); };
    for (const end = Date.now() + 8000; Date.now() < end;) {
      const now = document.querySelector(sel) || e, trigger = now.querySelector('.mat-select-trigger,.mat-mdc-select-trigger,.ng-select-container') || now;
      press(trigger); await wait(400);
      const o = best(all(list).filter(x => x.getBoundingClientRect().height).map(x => ({ text: x.textContent.trim(), value: x.getAttribute('data-value') || '', ref: x })), v);
      if (o) { o.ref.click(); await wait(350); return alike(tight(now.matches('input') ? now.value : now.innerText), tight(o.text)) > .9; }
      await close();
      await wait(500);
    }
    return false;
  }
  async function putSex(e, sex) {
    const mine = x => { const t = norm((all('label[for="' + CSS.escape(x.id || '-') + '"]')[0] || x.closest('label') || x.nextElementSibling || x).textContent || x.value), v = (x.value || '').toUpperCase();
      return /homme|masculin|\bmale\b|ذكر/.test(t) ? 'M' : /femme|feminin|female|انثي/.test(t) ? 'F' : v === 'F' ? 'F' : v === 'M' || v === 'H' ? 'M' : ''; };
    const r = all('input[type=radio]').filter(x => x.name === e.name).find(x => mine(x) === sex);
    if (!r) return false;
    r.click(); await wait(150);
    if (!r.checked) { press(r.closest('label') || r); await wait(150); }
    return r.checked;
  }
  async function put(e, sel, key, v) {
    const isList = e.matches('select,mat-select,ng-select,[role=combobox]:not(input)') || !!e.closest('.el-select');
    if (key === 'sex') {
      if (e.type === 'radio') return putSex(e, v);
      if (e.matches('select')) { const o = [...e.options].find(o => new RegExp(v === 'M' ? 'homme|masc|^m$|^h$|^male|ذكر' : 'femme|femi|^f$|^female|انثي').test(norm(o.text))); if (!o) return false; e.value = o.value; e.dispatchEvent(new Event('change', { bubbles: true })); return true; }
      return isList && putChoice(sel, e, v === 'M' ? ['Homme', 'Masculin', 'ذكر', 'Male', 'M'] : ['Femme', 'Féminin', 'أنثى', 'Female', 'F']);
    }
    if (isList) return putChoice(sel, e, v);
    if (/_date$/.test(key)) return putDate(e, v);
    if (e.readOnly) return false; // text put here would show, but the site would never receive it
    const text = typeof v === 'object' ? (/[\u0600-\u06ff]/.test(labels(e)[0] || '') ? v.ar : v.fr) : v;
    type(e, text); await wait(60);
    return norm(e.value.replace(/_+/g, '')) === norm(text) || (key === 'phone' || key === 'nin') && e.value.replace(/\D/g, '') === text.replace(/\D/g, '');
  }

  // After a page reload the site gives back what it kept: leave those alone, or choosing them again reloads again.
  function already(e, key, v) {
    if (e.type === 'radio' || e.matches('mat-select,ng-select')) return false;
    if (e.matches('select')) { const o = key === 'sex' ? null : best([...e.options].map(o => ({ text: o.text, value: o.value })), v);
      return key === 'sex' ? new RegExp(v === 'M' ? 'homme|masc|^m$|^h$|^male|ذكر' : 'femme|femi|^f$|^female|انثي').test(norm(e.selectedOptions[0]?.text)) : !!o && o.value === e.value; }
    if (e.closest('.el-select') || !e.value) return false;
    if (/_date$/.test(key)) { const [y, m, d] = v.split('-'), s = latinDigits(e.value).replace(/\D/g, ''); return s === d + m + y || s === y + m + d; }
    return norm(e.value) === norm(typeof v === 'object' ? (/[\u0600-\u06ff]/.test(labels(e)[0] || '') ? v.ar : v.fr) : v);
  }
  // Some sites (e-casier) send the whole form and reload when a list changes. This page is then about to vanish.
  let leaving = false;
  window.addEventListener('beforeunload', () => { leaving = true; });
  const FAMILY = { C: ['أعزب', 'عزباء', 'عازب', 'أعزب(ة)', 'Célibataire'], M: ['متزوج', 'متزوجة', 'متزوج(ة)', 'Marié', 'Mariée', 'Marié(e)'], D: ['مطلق', 'مطلقة', 'مطلق(ة)', 'Divorcé', 'Divorcée', 'Divorcé(e)'], V: ['أرمل', 'أرملة', 'أرمل(ة)', 'Veuf', 'Veuve', 'Veuf(ve)'] };
  const ORDER = k => /_wilaya$|_country$/.test(k) ? 1 : /_commune$/.test(k) ? 2 : 0;
  async function fill(profile, map, pid, resumed = false) {
    const p = { ...profile }, other = who && who.sure && who.pid !== pid;
    who = null; // nothing is saved while we are filling
    for (const l of ['fr', 'ar']) p['full_name_' + l] = [p['last_name_' + l], p['first_name_' + l]].filter(Boolean).join(' ');
    for (const l of ['fr', 'ar']) p['mother_full_' + l] = p['mother_last_' + l] && p['mother_first_' + l] ? p['mother_last_' + l] + ' ' + p['mother_first_' + l] : '';
    if (p.nin) p.nationality = { fr: 'Algérienne', ar: 'جزائرية' }; // only citizens have a NIN
    if (p.family_status) p.family_status = FAMILY[p.family_status];
    if (p.birth_wilaya) p.birth_country = { fr: 'Algérie', ar: 'الجزائر' };
    const taught = new Map(map.map(m => [m.sel, m.key])), done = [], failed = [], radios = new Set(), jobs = [], seen = new Set();
    const find = () => { const found = []; for (const e of fields()) {
      const sel = selector(e);
      if (seen.has(sel) && e.type !== 'radio') continue;
      seen.add(sel);
      let key = taught.get(sel);
      if (e.type === 'radio') {
        if (radios.has(e.name)) continue;
        radios.add(e.name);
        const texts = all('input[type=radio]').filter(x => x.name === e.name).map(x => norm((all('label[for="' + CSS.escape(x.id || '-') + '"]')[0] || x.closest('label') || x.nextElementSibling || {}).textContent)).join(' ');
        if (!key && /homme|masculin|\bmale\b|ذكر/.test(texts)) key = 'sex';
        if (!key) continue;
      }
      key = key || want(e);
      if (key && key !== 'skip') found.push({ e, sel, key });
    } return found.sort((a, b) => ORDER(a.key) - ORDER(b.key)); };
    // An answer can make new fields appear (CNAS: country = Algérie adds birth wilaya and commune), so look again.
    let batch = find();
    for (let round = 0; batch.length && round < 4; round++) { for (const j of batch) {
      jobs.push(j);
      const v = p[j.key], e = document.querySelector(j.sel) || j.e;
      // The previous customer's phone must not be sent with this one's form.
      if (!v && other && KEEP.has(j.key) && e.matches('input,textarea') && e.value) { type(e, ''); early.delete(j.sel); }
      if (!v) continue;
      if (/_date$/.test(j.key) && !/^\d{4}-\d\d-\d\d$/.test(v)) { mark(e, false); failed.push({ key: j.key, why: 'the saved date is incomplete' }); continue; }
      let ok = false; try { ok = resumed && already(e, j.key, v) || await put(e, j.sel, j.key, v); } catch { ok = false; }
      if (!leaving) await wait(30);
      if (leaving) { await wait(45000); leaving = false; } // normally ends here, and the next page carries on
      const now = document.querySelector(j.sel) || e; mark(now, ok); j.shown = now.value;
      ok ? done.push(j.key) : failed.push({ key: j.key, why: 'the site did not accept it' });
    }
      const lists = batch.some(j => ORDER(j.key));
      batch = await until(() => { const f = find(); return f.length ? f : null; }, lists ? 2500 : 300) || []; }
    for (const j of jobs.filter(j => done.includes(j.key) && j.e.matches('input:not([type=radio])'))) { // did a page update wipe it?
      const e = document.querySelector(j.sel) || j.e;
      if (!e.value) { done.splice(done.indexOf(j.key), 1); failed.push({ key: j.key, why: 'the site cleared it' }); mark(e, false); }
    }
    // A site script may have changed something after we filled it: look once more at the dates.
    await wait(200);
    for (const j of jobs.filter(j => /_date$/.test(j.key) && done.includes(j.key))) {
      const e = document.querySelector(j.sel) || j.e, [y, m, d] = p[j.key].split('-'), s = e.value.replace(/\D/g, '');
      if (e.value !== j.shown && s !== d + m + y && s !== y + m + d) { done.splice(done.indexOf(j.key), 1); failed.push({ key: j.key, why: 'the site changed the date' }); mark(e, false); }
    }
    const bad = new Set(jobs.filter(j => failed.some(f => f.key === j.key)).map(j => j.sel));
    const left = fields().filter(e => e.type !== 'radio' && !bad.has(selector(e)) && (e.matches('select') ? e.selectedIndex <= 0 : e.matches('mat-select') ? e.classList.contains('mat-select-empty') || e.classList.contains('mat-mdc-select-empty') : e.matches('input,textarea') && !e.value))
      .map(e => (labels(e)[0] || names(e)[0] || 'A field').replace(/\s+/g, ' ')).slice(0, 15);
    if (pid) {
      const proof = jobs.filter(j => PROOF.test(j.key) && done.includes(j.key) && j.shown).map(j => ({ sel: j.sel, shown: j.shown }));
      const before = Object.fromEntries([...early.values()].filter(x => !p[x.key]).map(x => [x.key, x.value]));
      early.clear(); base.clear(); hands.clear();
      who = { pid, taught, proof, sure: true };
      look(false);
      if (!other && Object.keys(before).length) tell(before, 'ask');
    }
    return jobs.length || left.length ? { done, failed, left } : null;
  }

  // ---- keeping what a person types: phone, parents, address... everything the card doesn't have ----
  // Only real typing or clicking counts, and only a value that changed, so the site's own defaults are never saved.
  const KEEP = new Set(['family_status', 'profession', 'mother_full_fr', 'mother_full_ar', 'phone', 'email', 'address', 'birth_act', 'res_wilaya', 'res_commune', 'father_first_fr', 'mother_last_fr', 'mother_first_fr', 'father_first_ar', 'mother_last_ar', 'mother_first_ar']);
  const PROOF = /^(nin|card_number|birth_date|(last|first|full)_name_..)$/;
  const base = new Map(), early = new Map(); // field -> value last seen; typed before we knew the customer
  const hands = new Set(); // fields the person went into: a site may change the others by itself
  let who = null;
  const chosen = e => e.matches('select') ? (e.selectedIndex > 0 || e.value ? e.options[e.selectedIndex]?.text || '' : '')
    : e.matches('input,textarea') ? e.value : (e.querySelector('.mat-select-value-text,.mat-mdc-select-value-text,.ng-value-label') || { textContent: '' }).textContent;
  // Same customer still on the page? After sending, many sites empty the form and stay on the same page.
  const same = () => who.sure && who.proof.length > 0 && who.proof.every(x => document.querySelector(x.sel)?.value === x.shown);
  function look(tellAbout) {
    const news = {};
    for (const e of fields()) {
      if (e.type === 'radio') continue;
      const sel = selector(e), key = who?.taught?.get(sel) || want(e);
      if (!KEEP.has(key)) continue;
      const v = chosen(e).trim(), old = base.get(sel);
      base.set(sel, v);
      if (!tellAbout || !hands.has(sel) || old === undefined || old === v || e.matches(':autofill')) continue;
      if (!who) { v ? early.set(sel, { key, value: v }) : early.delete(sel); continue; }
      if (v && !(key in news)) news[key] = { v, e };
    }
    if (!Object.keys(news).length) return;
    const sure = same();
    tell(Object.fromEntries(Object.entries(news).map(([k, n]) => [k, n.v])), sure ? 'auto' : 'ask').then(r => {
      for (const k in news) if (r?.saved.some(s => s === k || s.slice(0, -3) === k.slice(0, -3) || /^mother_full/.test(k) && /^mother_/.test(s))) { mark(news[k].e, true); news[k].e.title = 'Saved in Bitaqa Desk'; }
    });
  }
  async function tell(values, mode) { try { return await chrome.runtime.sendMessage({ typed: { pid: who.pid, values, mode } }); } catch { return null; } }
  let later;
  const soon = ev => { if (!ev.isTrusted) return; clearTimeout(later); later = setTimeout(() => look(true), 600); };
  window.addEventListener('focusin', ev => {
    if (!ev.isTrusted) return;
    const list = ev.target.closest?.('ng-select,mat-select,.el-select input'); if (list) hands.add(selector(list));
    for (const e of fields()) { const s = selector(e); if (!base.has(s) && e.type !== 'radio' && KEEP.has(who?.taught?.get(s) || want(e))) base.set(s, chosen(e).trim()); }
  }, true);
  window.addEventListener('input', ev => { if (ev.isTrusted && ev.target.matches?.('input,select,textarea')) hands.add(selector(ev.target)); }, true);
  window.addEventListener('change', ev => { if (ev.isTrusted) look(true); }, true); // at once: the page may be leaving
  window.addEventListener('click', soon, true); // lists that are not real <select>s
  window.addEventListener('keyup', ev => { if (ev.key === 'Enter' || ev.key.startsWith('Arrow')) soon(ev); }, true);
  // Next step of a form on a new page: we know whose form it was, but only suggest.
  try { chrome.runtime.sendMessage({ whose: true }).then(async r => {
    if (r?.job) { // the page reloaded in the middle of filling: carry on
      if (document.readyState !== 'complete') await new Promise(go => window.addEventListener('load', go, { once: true }));
      await wait(200);
      const result = await fill(r.job.profile, r.job.map, r.pid, true);
      chrome.runtime.sendMessage({ filled: result || { done: [], failed: [], left: [] } });
    } else if (r?.pid && !who) who = { pid: r.pid, sure: false, proof: [] };
  }, () => {}); } catch { /* the extension was reloaded */ }
  function mark(e, ok) { const b = e.closest('.ui-selectonemenu,mat-form-field,mat-radio-group') || e; b.style.outline = `2px solid ${ok ? '#1c9a6c' : '#e08a00'}`; b.style.outlineOffset = '1px'; }

  // ---- typing dates by hand: 04031998 in the site's own date box, instead of paging through its calendar ----
  // The site never sees the keystrokes (it may refuse them or swap day and month), only the finished date.
  const dateBox = ev => ev.isTrusted && ev.target.matches?.('input.mat-datepicker-input,.el-date-editor--date input') && !ev.target.disabled ? ev.target : null;
  let busy = false;
  window.addEventListener('focusin', ev => {
    const e = dateBox(ev); if (!e || busy) return;
    e.readOnly = false; e.placeholder = 'jj/mm/aaaa'; e.inputMode = 'numeric'; e.autocomplete = 'off';
  }, true);
  // Some sites open the calendar on a click in the box, which gets in the way. Its button and Alt+Down still open it.
  window.addEventListener('click', ev => {
    const e = dateBox(ev); if (!e) return;
    ev.stopImmediatePropagation();
    const before = e.value; // select all, so typing replaces the old date; Chrome drops the selection just after a click
    setTimeout(() => { if (before && e.value === before && document.activeElement === e) e.select(); });
  }, true);
  window.addEventListener('input', async ev => {
    const e = dateBox(ev); if (!e || !e.value) return; // emptied: let the site know
    ev.stopImmediatePropagation();
    if (busy) return;
    const n = latinDigits(e.value).replace(/^(\d)[^\d]/, '0$1').replace(/^(\d\d)[^\d]?(\d)[^\d]/, '$10$2').replace(/\D/g, '').slice(0, 8);
    e.value = [n.slice(0, 2), n.slice(2, 4), n.slice(4)].filter(Boolean).join('/');
    e.style.outline = ''; e.title = '';
    if (n.length < 8) return;
    const iso = `${n.slice(4)}-${n.slice(2, 4)}-${n.slice(0, 2)}`, t = new Date(iso + 'T00:00:00Z');
    let ok = false;
    if (!isNaN(t) && t.toISOString().startsWith(iso)) {
      busy = true; e.value = '';
      try { ok = await (e.closest('.el-date-editor') ? putElementDate : pickInCalendar)(e, iso); } finally { busy = false; }
    }
    mark(e, ok);
    if (ok && document.activeElement === e) e.select();
    if (!ok) { type(e, ''); e.focus(); e.title = `${n.slice(0, 2)}/${n.slice(2, 4)}/${n.slice(4)}: the site refused this date`; } // never show a date the site doesn't have
  }, true);

  let off = null;
  function pick(token) {
    stopPick();
    const h = ev => {
      let e = ev.target.closest('input,select,textarea,mat-select,ng-select,[role=combobox]') || ev.target.closest('.ui-selectonemenu')?.querySelector('select') || ev.target.closest('label')?.control || ev.target.closest('mat-form-field')?.querySelector('input,mat-select,textarea');
      if (!e) return;
      ev.preventDefault(); ev.stopImmediatePropagation();
      if (/^(password|checkbox|hidden|submit)$/.test(e.type)) return;
      if (/_(focus|filter)$/.test(e.id)) e = e.closest('.ui-selectonemenu')?.querySelector('select') || e;
      chrome.runtime.sendMessage({ token, picked: { sel: selector(e), label: labels(e)[0] || '' } }); stopPick();
    };
    document.addEventListener('mousedown', h, true); document.documentElement.style.cursor = 'crosshair';
    off = () => { document.removeEventListener('mousedown', h, true); document.documentElement.style.cursor = ''; };
    return true;
  }
  function stopPick() { if (off) off(); off = null; }
  window.__bitaqa = { fill, pick, stopPick, classify, best };
})();
