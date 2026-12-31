// Runs inside the website's page. Finds fields, fills them, then reads each one back.
// It never presses Send, ticks a box or touches a CAPTCHA. A password box gets only this customer's password for this website.
(() => {
  // A tab opened before an update still runs the older copy of this file: take over from it. Same number as in manifest.json.
  const VERSION = '1.19', old = window.__bitaqa;
  if (old && old.version === VERSION && old.alive()) return;
  if (old && old.stop) old.stop();
  const life = new AbortController(), capture = { capture: true, signal: life.signal };
  const alive = () => { try { return !!chrome.runtime.id; } catch { return false; } }; // false once the extension was reloaded
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const norm = s => (s || '').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f\u064b-\u0655\u0640]/g, '')
    .replace(/ى/g, 'ي').replace(/ھ/g, 'ه').replace(/ة/g, 'ه').replace(/[^a-z0-9\u0600-\u06ff]+/g, ' ').replace(/(^| )ال(?=[\u0600-\u06ff]{2})/g, '$1').trim();

  // ---- which piece of information does this field want? ----
  const NEVER = /captcha|cpatcha|password|passe|\botp\b|\bpin\b|recherch|search|filter|filtre|utilisateur|username|\blogin\b|conjoint|epou|employeur|entreprise|societe|enfant|garant|jeune fille|marital|حساب|مرور|رمز|زوج|بحث|مستخدم|شركه|طفل/;
  function classify(text) {
    const t = norm(text), arabicText = /[\u0600-\u06ff]/.test(t);
    const has = r => r.test(t);
    if (!t || has(NEVER)) return null;
    if (has(/مفترض|presume/)) return null; // "is your birth date presumed?" is a yes/no question
    // The driving licence has its own number and dates. "Nom (comme sur le permis)" is still a name; "avez-vous un permis ?" is nothing.
    if (has(/\bpermis\b|driv\w+ (s )?licen[cs]e|(^| )رخصه (سياقه|قياده)/) && !has(/naiss|birth|ميلاد|ازدياد|\bnom\b|prenom|name|(^| )(اسم|لقب)( |$)/)) {
      if (has(/construi|demoli|loti|travail|sejour|habiter|exploit|chasse|\barme|bateau|international|obtention|photo|copie|scan|نسخه|صوره|حصول|دوليه/)) return null;
      if (has(/categorie|category|(^| )(صنف|اصناف|فيه)( |$)/)) return 'licence_categories';
      if (has(/expir|validite|valid|انتهاء|صلاحيه/)) return 'licence_expiry_date';
      if (has(/autorite|authority|issued by|delivre par|(^| )(سلطه|جهه)( |$)/)) return 'licence_authority';
      if (has(/date|تاريخ/)) return has(/deliv|emission|issue|اصدار|تسليم/) ? 'licence_issue_date' : null;
      return has(/\b(num|numero|number|no|n)\b|(^| )رقم( |$)/) && !has(/wilaya|commune|lieu|ولايه|بلديه|مكان/) ? 'licence_number' : null;
    }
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
  const visible = e => { const b = drawn(e) || e.closest('.ui-selectonemenu,mat-radio-button,.ui-radiobutton') || e, r = b.getBoundingClientRect(); return r.width > 2 && r.height > 2 && getComputedStyle(b).visibility !== 'hidden'; };
  const SKIP = 'input[type=hidden],input[type=password],input[type=checkbox],input[type=submit],input[type=button],input[type=image],input[type=file],input[type=reset],input[type=search],[id$=_focus],[id$=_filter]';
  const fields = () => all('input,select,textarea,mat-select,ng-select,[role=combobox]').filter(e =>
    !e.matches(SKIP) && (!e.disabled || calendarButton(e)) && visible(e) && !(e.matches('input') && e.closest('ng-select,mat-select')) && !(e.matches('[role=combobox]') && e.closest('.ui-selectonemenu')) && !(eccp() && e.closest('.select2-container')));
  // The same name can be used in several steps of one page, and only the step on screen counts.
  const at = sel => { const m = all(sel); return m.find(visible) || m[0] || null; };
  function want(e) {
    const rule = dgsn() ? dgsnKey(e) : tabioucom() ? tabioucomKey(e) : eccp() ? eccpKey(e) : nif() ? nifKey(e) : undefined;
    return rule !== undefined ? rule : byLabel(e);
  }
  function byLabel(e) {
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
    if (e.id && !/(^|[-_:])(mat|cdk|j_idt|react|radix|:r)|\d{3,}|-\d+$/i.test(e.id)) { const id = '#' + CSS.escape(e.id); return at(id)?.tagName === e.tagName ? id : e.tagName.toLowerCase() + id; } // NIF: the box around a list has the same id
    if (e.name) return `${e.tagName.toLowerCase()}[name="${CSS.escape(e.name)}"]`;
    const parts = [];
    for (let n = e; n && n !== document.body; n = n.parentElement) parts.unshift(n.tagName.toLowerCase() + ':nth-child(' + ([...n.parentElement.children].indexOf(n) + 1) + ')');
    return 'body>' + parts.join('>');
  }

  // ---- DGSN lost documents (dgsn.dz/e-declaration, the same page is on algeriepolice.dz): several people and places on one page ----
  // Step 1 is the declarer. When declaring for someone else, step 2 is the owner of the documents (minor, deceased,
  // company...). Then come the documents, then where it happened. By their labels alone the home address would become
  // the company's or the place of loss, so only the boxes about a person are filled, whatever the language.
  const dgsn = () => /(^|\.)(dgsn|algeriepolice)\.dz$/.test(location.hostname) && /^\/e-declaration(\/|$)/.test(location.pathname);
  const PERSON = /^(nin|lastName|firstName|birthDate|lieuNais|stateRes|municipalityRes|placeRes|phone|confirmPhone|mail|confirmMail)$/;
  const CARD = { docNumber: 'card_number', authority: 'issuing_authority', deliveryDate: 'issue_date' };
  const PERMIT = { docNumber: 'licence_number', authority: 'licence_authority', deliveryDate: 'licence_issue_date' };
  const control = e => e.getAttribute('formcontrolname') || '', step = e => e.closest('[role=tabpanel]') || document;
  // "Presumed" swaps the birth date for a box without a name that takes only a year.
  const yearOnly = e => dgsn() && !control(e) && e.matches('.mat-datepicker-input') && !!step(e).querySelector('[formcontrolname=lastName]');
  function dgsnKey(e) { // undefined: its label is right
    if (PERSON.test(control(e))) return undefined;
    if (yearOnly(e)) return 'birth_date';
    const type = CARD[control(e)] && step(e).querySelector('[formcontrolname=type]'), lost = type ? norm(chosen(type)) : ''; // the lost document itself
    return /^(بطاقه تعريف وطنيه|carte d identite nationale)$/.test(lost) ? CARD[control(e)] : /^(رخصه سياقه|permis de conduire)$/.test(lost) ? PERMIT[control(e)] : null;
  }
  function wrongPerson(p) { // the chosen customer is not the one this step is about
    const is = box => { const nin = step(box).querySelector('[formcontrolname=nin]')?.value, first = step(box).querySelector('[formcontrolname=firstName]')?.value;
      return nin && p.nin ? nin === p.nin : ['ar', 'fr'].some(l => p['last_name_' + l] && norm(p['last_name_' + l] + ' ' + p['first_name_' + l]) === norm(box.value + ' ' + first)); };
    const boxes = all('[formcontrolname=lastName]'), here = boxes.findIndex(visible), owner = boxes[boxes.length - 1];
    if (here > 0 && boxes.slice(0, here).some(is)) return { key: 'nin', why: 'this customer is already the declarer. Choose the owner of the documents, then press Fill' };
    if (here < 0 && owner?.value && !is(owner) && fields().some(e => CARD[control(e)] && want(e))) return { key: 'card_number', why: 'the documents belong to someone else. Choose that customer, then press Fill' };
    return null;
  }

  // ---- Tabioucom tax stamps (tabioucom.mf.gov.dz) ----
  // Its English labels are swapped ("First Name" is the surname box), so the boxes are known by their technical names.
  // The kind of stamp, a company, a vehicle and the payment are left to the person.
  const tabioucom = () => location.hostname === 'tabioucom.mf.gov.dz';
  const STAMP = { nin: 'nin', nom: 'last_name_', prenom: 'first_name_', DateNais: 'birth_date', Adresse: 'address', wilaya: 'res_wilaya', commune: 'res_commune', email: 'email', phone: 'phone' };
  const strict = () => tabioucom() || eccp(); // these two refuse signs, or a whole alphabet
  const cnas = () => /(^|\.)cnas\.dz$/.test(location.hostname); // El Hanaa takes the address in French only, whatever the language of its page
  // These send the finished document by e-mail: the shop's own address goes there (Setup page), so the shop can print it.
  const mailsDocument = () => dgsn() || /(^|\.)damancom\.casnos\.dz$/.test(location.hostname);
  const isArabic = s => /[\u0600-\u06ff]/.test(s || '');
  const arabicPage = e => eccp() ? /_ar$/.test(eccpKey(e) || '') : /[\u0600-\u06ff]/.test(labels(e)[0] || '');
  function tabioucomKey(e) {
    const n = control(e), k = !e.readOnly && (STAMP[n] || /^(NIN|Nom|Prenom)$/.test(n) && STAMP[n.toLowerCase()]) || null;
    return /_name_$/.test(k) ? k + (arabicPage(e) ? 'ar' : 'fr') : k;
  }
  // It deletes accents and the other alphabet while typing, and refuses all signs except a dot in the address.
  // As in a passport's code lines, an apostrophe is dropped from a name and a hyphen becomes a space.
  function plain(key, s) {
    if (!/_name_|_(last|first)_fr$|^address$/.test(key)) return s;
    s = s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').normalize('NFC').replace(/[\u064b-\u0652\u0640]/g, '');
    return (key === 'address' ? s.replace(eccp() ? /[^\p{L}\p{N}'\-,.()]+/gu : /[^\p{L}\p{N}.]+/gu, ' ') : s.replace(/['’`]/g, '').replace(/[^\p{L}]+/gu, ' ')).trim();
  }

  // ---- ECCP, Algérie Poste: the KYC form of a postal account (eccp.poste.dz/information-client) ----
  // Known by technical names: its labels are not tied to the boxes. Work, income, source of money, the American and
  // political questions and the consents are declarations: only the customer can answer them.
  const eccp = () => location.hostname === 'eccp.poste.dz' && location.pathname.startsWith('/information-client');
  const KYC = { nom: 'last_name_fr', prenom: 'first_name_fr', nom_arabe: 'last_name_ar', prenom_arabe: 'first_name_ar', date_n: 'birth_date', pays_n: 'birth_country', 'nat[]': 'nationality', nir: 'nin',
    mother_last_name: 'mother_last_fr', mother_first_name: 'mother_first_fr', father_first_name: 'father_first_fr', client_wilaya: 'res_wilaya', client_code_postal: 'res_office', adresse: 'address', phone: 'phone', mail: 'email' };
  const eccpKey = e => !e.readOnly && KYC[e.getAttribute('name')] || null;
  // Its lists are drawn by Select2 over the real <select>, which is hidden.
  const drawn = e => eccp() && e.matches('select.select2-hidden-accessible') ? e.nextElementSibling : null;
  function wrongAccount(p) {
    const nin = document.querySelector('input[name=nir]');
    if (!nin) return null;
    if (!visible(nin)) return { key: 'nin', why: 'the form is still closed. Press "تحديث KYC" on the page first, then Fill' };
    return p.nin && /^\d{18}$/.test(nin.value) && nin.value !== p.nin ? { key: 'nin', why: 'the one already on this page is not this customer\'s. Check whose account it is; if it is right, empty that box and press Fill again' } : null;
  }
  // "26005 - AIN BOUCIF - AIN BOUCIF": code, commune, post office. The office named like the commune, or the only one there.
  function office(e, commune) {
    const rows = [...e.options].map(o => ({ o, part: o.text.split(' - ').map(x => x.trim()) })).filter(x => x.part.length >= 3);
    const hit = best([...new Set(rows.map(x => x.part[1]))].map(text => ({ text, value: '' })), { fr: commune.fr, ar: commune.ar });
    const there = hit ? rows.filter(x => x.part[1] === hit.text) : [];
    return (there.length === 1 ? there[0] : there.find(x => tight(x.part.slice(2).join(' ')) === tight(hit.text)))?.o || null;
  }

  // ---- NIF, the tax number of a person (nifenligne.mf.gov.dz/PPH) ----
  // Only what the ID card says. The trade register or craftsman card, its number and date, the place of work and the
  // tax office are about the business: by their labels alone they would get the ID card's number and date.
  const nif = () => location.hostname === 'nifenligne.mf.gov.dz' && /^\/PPH\//i.test(location.pathname);
  const TAX = { NOM: 'last_name_fr', PR: 'first_name_fr', JR: 'birth_date', MS: 'birth_date', AN: 'birth_date', WN: 'birth_wilaya', CN: 'birth_commune' };
  const PART = { AN: 0, MS: 1, JR: 2 }; // the birth date is three boxes: year, month, day
  const datePart = e => nif() ? PART[e.name] : undefined;
  function nifKey(e) {
    if (e.readOnly) return null;
    const k = TAX[e.name] || byLabel(e);
    return /^(nin|sex|birth_(date|wilaya|commune)|(last|first|full)_name_..)$/.test(k)
      || /^(card_number|issue_date|expiry_date|issuing_authority)$/.test(k) && labels(e).some(l => /identite|\bcni\b/.test(norm(l))) ? k : null;
  }
  const MONTHS = ['janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet', 'aout', 'septembre', 'octobre', 'novembre', 'decembre'];
  function putDatePart(e, iso) {
    const part = datePart(e), n = +iso.split('-')[part];
    if (!e.matches('select')) { type(e, iso.split('-')[part]); return +e.value === n; }
    const real = [...e.options].filter(o => o.text.trim()), is = s => /^\d+$/.test(s.trim()) && +s === n;
    const o = real.find(o => is(o.text) || part === 1 && norm(o.text).split(' ').includes(MONTHS[n - 1])) || real.find(o => is(o.value));
    if (!o) return false;
    e.value = o.value; e.dispatchEvent(new Event('change', { bubbles: true }));
    return e.value === o.value;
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
  async function pickInCalendar(e, iso, year = false) { // year: the box takes only a year
    const [y, m, d] = iso.split('-').map(Number), open = () => document.querySelector('mat-calendar');
    const cells = view => all(view + ' .mat-calendar-body-cell'), number = c => +latinDigits(c.textContent).replace(/\D/g, '');
    const choose = c => c && !c.matches('.mat-calendar-body-disabled,[aria-disabled=true]') && (c.click(), true);
    const pressIn = sel => { const b = open()?.querySelector(sel); return !!b && !b.disabled && b.getAttribute('aria-disabled') !== 'true' && (b.click(), true); };
    const picked = async () => {
      if (!open()) (calendarButton(e) || e).click();
      if (!await until(() => cells('mat-calendar').length, 1500)) return false; // it exists a moment before its buttons do
      // The title button goes day view -> years, and from any other view back to days.
      for (let i = 0; i < 3 && !cells('mat-multi-year-view').length; i++) { if (!pressIn('.mat-calendar-period-button')) return false; await wait(60); }
      for (let page = 0; page < 12; page++) {
        const years = cells('mat-multi-year-view'), hit = years.find(c => number(c) === y);
        if (hit) { if (!choose(hit)) return false; if (year) return !!await until(() => !open() && e.value, 1500); break; }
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
    return ok && !e.classList.contains('ng-invalid') && (year || seen.includes(d)) && (seen.includes(y) || seen.includes(y % 100));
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
    if (yearOnly(e)) return pickInCalendar(e, iso, true);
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
  let settled = false; // ECCP: the wilaya was already the right one
  async function putChoice(sel, e, v) {
    if (eccp() && e.multiple) { // nationalities: add, never take one away
      const o = best([...e.options].map(o => ({ text: o.text, value: o.value, ref: o })), v);
      if (!o) return false;
      if (!o.ref.selected) { o.ref.selected = true; e.dispatchEvent(new Event('change', { bubbles: true })); await wait(100); }
      return o.ref.selected;
    }
    if (eccp() && e.name === 'client_wilaya') { // choosing it again would empty the list of post offices
      const o = best([...e.options].map(o => ({ text: o.text, value: o.value })), v);
      settled = !!o && e.value === o.value;
      if (settled) return true;
    }
    if (eccp() && e.name === 'client_code_postal') { // the site sends this list after the wilaya
      const list = () => at(sel) || e, commune = o => tight((o?.text || '').split(' - ')[1] || '');
      const before = list().innerHTML;
      if (!settled) await until(() => list().innerHTML !== before, 4000);
      const o = await until(() => office(list(), v), 2000);
      const mine = settled && list().selectedOptions[0], hit = mine && best([{ text: commune(mine), value: '' }], { fr: v.fr, ar: v.ar });
      if (hit) return true; // an office of this commune was already chosen
      if (!o) return false;
      list().value = o.value; list().dispatchEvent(new Event('change', { bubbles: true })); await wait(400);
      return list().value === o.value;
    }
    if (nif() && e.name === 'WN') { // choosing it again would load the communes again, over the one chosen meanwhile
      const o = best([...e.options].map(o => ({ text: o.text, value: o.value })), v);
      if (o && e.value === o.value) return true;
    }
    if (e.matches('select')) {
      // Tabioucom and NIF: the communes of the wilaya chosen before stay in the list for a moment, and some have the same name.
      const wilaya = tabioucom() && control(e) === 'commune' ? document.querySelector('select[formcontrolname=wilaya]')?.value
        : nif() && e.name === 'CN' && /^\d+$/.test(at('select[name=WN]')?.value) && at('select[name=WN]').value.padStart(2, '0');
      // Tabioucom's Arabic spellings are often too far from the official ones, but its commune numbers are the official ones.
      const find = l => best(l, v) || tabioucom() && wilaya && l.find(o => o.value === v.code);
      const o = await until(() => find([...(at(sel) || e).options].filter(o => !wilaya || o.value.startsWith(wilaya)).map(o => ({ text: o.text, value: o.value }))), 8000);
      const now = at(sel) || e;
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
      const now = at(sel) || e, trigger = now.querySelector('.mat-select-trigger,.mat-mdc-select-trigger,.ng-select-container') || now;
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
  const digits = (key, s) => { const n = s.replace(/\D/g, ''); return key === 'phone' ? n.replace(/^(00)?213(?=\d{8,9}$)/, '').replace(/^0/, '') : n; }; // 0555… is shown as +213 555…
  async function put(e, sel, key, v) {
    const isList = e.matches('select,mat-select,ng-select,[role=combobox]:not(input)') || !!e.closest('.el-select');
    if (key === 'sex') {
      if (e.type === 'radio') return putSex(e, v);
      if (e.matches('select')) { const o = [...e.options].find(o => new RegExp(v === 'M' ? 'homme|masc|^m$|^h$|^male|ذكر' : 'femme|femi|^f$|^female|انثي').test(norm(o.text))); if (!o) return false; e.value = o.value; e.dispatchEvent(new Event('change', { bubbles: true })); return true; }
      return isList && putChoice(sel, e, v === 'M' ? ['Homme', 'Masculin', 'ذكر', 'Male', 'M'] : ['Femme', 'Féminin', 'أنثى', 'Female', 'F']);
    }
    if (datePart(e) !== undefined && key === 'birth_date') return putDatePart(e, v);
    if (isList) return putChoice(sel, e, v);
    if (/_date$/.test(key)) return putDate(e, v);
    if (e.readOnly) return false; // text put here would show, but the site would never receive it
    let text = typeof v === 'object' ? (/[\u0600-\u06ff]/.test(labels(e)[0] || '') ? v.ar : v.fr) : v;
    if (strict()) text = plain(key, text);
    type(e, text); await wait(60);
    if (strict() && key !== 'phone' && (norm(e.value) !== norm(text) || e.matches('.ng-invalid'))) { type(e, ''); return false; } // never leave half of it
    return norm(e.value.replace(/_+/g, '')) === norm(text) || (key === 'phone' || key === 'nin') && digits(key, e.value) === digits(key, text);
  }

  // ---- passwords ----
  // Bitaqa Desk makes and keeps them, another one for each website, and a website is only ever given its own. A sign-up
  // form gets a new one, or the one it got last time; a sign-in form only one saved before. Codes and bank cards never.
  const PASSWORD = /pass|\bpwd\b|\bmdp\b|مرور|كلمه سر|رمز سري/, NOT_ONE = /passeport|passport|\botp\b|\bpin\b|cvv|cvc|captcha|\bcode\b|carte|\bcard\b|bancaire|edahabia|ذهبيه|بطاقه|تحقق/;
  const OLD = /\bold\b|ancien|actuel|current|قديم|حالي/, NEW = /\bnew\b|nouveau|جديد/, AGAIN = /conf|again|repe[at]|retap|ressais|resais|\bre (pass|enter|type)|encore|اعد|اعاده|تاكيد/;
  const USER = /utilisateur|user ?name|\blogin\b|pseudo|اسم مستخدم/, ABOUT = /_name_|_(last|first|full)_|^birth_(wilaya|commune|country)$|^sex$/;
  const SIGN_UP = /regist|inscri|sign-?up|enrol|(compte|account)[-_/]?creat|creat[^/]*(compte|account)/i, SIGN_IN = /log-?in|sign-?in|connexion/i;
  const says = (e, r) => { const l = labels(e); return (l.length ? l : names(e).map(n => n.split(/[:$.]/).pop())).some(x => r.test(norm(x))); }; // "login:code" is not a login
  const formOf = e => e.form || e.closest('form') || document.body;
  function passwordForm(taught) {
    const boxes = all('input[type=password]').filter(e => { const key = taught.get(selector(e));
      return !e.disabled && visible(e) && key !== 'skip' && (key === 'site_password' || [...labels(e), ...names(e)].some(l => PASSWORD.test(norm(l))) && !says(e, NOT_ONE)); });
    const forms = [...new Set(boxes.map(formOf))].map(form => {
      const mine = boxes.filter(e => formOf(e) === form), is = (e, r) => [...labels(e), ...names(e)].some(l => r.test(norm(l)));
      // The old password beside the new one: someone is changing it, and only they know which is which.
      if (mine.length > 1 && mine.some(e => is(e, OLD) || !is(e, NEW) && !is(e, AGAIN) && mine.some(x => is(x, NEW)))) return null;
      const here = location.pathname + location.hash;
      const make = mine.length > 1 || taught.get(selector(mine[0])) === 'site_password' || SIGN_UP.test(here) && !SIGN_IN.test(here)
        || fields().some(e => formOf(e) === form && ABOUT.test(taught.get(selector(e)) || want(e) || ''));
      return { form, make, sels: mine.map(selector), boxes: mine };
    }).filter(Boolean);
    return forms.find(f => f.make) || forms[0] || null;
  }
  // What the account is opened with, in the same form: a user name, an e-mail address, a phone number.
  function openedWith(form, taught) {
    const out = {};
    for (const e of fields()) {
      if (!e.matches('input:not([type=radio])') || formOf(e) !== form) continue;
      const key = taught.get(selector(e)) || want(e), k = key === 'email' || key === 'phone' ? key : !key && says(e, USER) && !says(e, /captcha/) ? 'username' : '';
      if (k && !out[k]) out[k] = e;
    }
    return out;
  }
  const written = boxes => Object.fromEntries(Object.entries(boxes).map(([k, e]) => [k, e.value.trim()]));
  const askPassword = async account => { try { return await chrome.runtime.sendMessage({ account }) || {}; } catch { return { error: 'the extension was updated. Reload this page, then press Fill again' }; } };
  let watched = null; // the sign-up form filled last: what the person corrects there is saved too
  async function putPassword(taught, pid, other) { // null: nothing to do here
    watched = null;
    const f = passwordForm(taught); if (!f) return null;
    const now = () => f.sels.map((s, i) => at(s) || f.boxes[i]), own = e => e.value && !other && !e.matches(':autofill');
    const typed = f.boxes.some(own), agreed = f.boxes.every(own) && new Set(f.boxes.map(e => e.value)).size === 1 ? f.boxes[0].value : '';
    if (typed && !f.make) return null;
    const watch = password => { watched = { pid, taught, form: f.form, sels: f.sels, password, last: JSON.stringify([password, written(openedWith(f.form, taught))]) }; };
    if (typed && !agreed) { watch(''); return { why: 'you started typing one. Finish it, and it is saved with the customer' }; }
    const longest = Math.min(...f.boxes.map(e => e.maxLength).filter(n => n > 0)), shortest = Math.max(0, ...f.boxes.map(e => e.minLength));
    const a = await askPassword({ pid, make: f.make, password: agreed, shortest, longest: isFinite(longest) ? longest : 0, ...written(openedWith(f.form, taught)) });
    if (a.error) { if (f.make) watch(''); return { why: a.error }; }
    if (!a.password) return null; // a sign-in form, and no account of this customer is known here
    if (!agreed) for (const e of now()) { type(e, a.password); await wait(60); }
    if (!f.make) { // the account may have been opened with another address than the customer's of today
      const { username, email } = openedWith(f.form, taught);
      if (username && (a.username || a.email) && !own(username)) type(username, a.username || a.email);
      if (email && a.email && email.value !== a.email) type(email, a.email);
    }
    await wait(60);
    const ok = now().every(e => e.value === a.password && e.validity.valid && !e.matches('.ng-invalid'));
    for (const e of now()) { mark(e, ok); if (ok) e.title = 'Saved in Bitaqa Desk'; }
    if (f.make) watch(a.password);
    return ok ? { ok } : { why: 'this website did not accept it. Type another one, and it is saved with the customer' };
  }
  // Only a change made in the password box itself counts: some sites replace the password with a code of it when the form is sent.
  function follow(box) {
    const w = watched, sel = selector(box); if (!w || !who || who.pid !== w.pid || formOf(box) !== w.form) return;
    if (who.proof.length && same()?.pid !== w.pid || w.sels.some(s => !at(s)?.value && !hands.has(s))) { watched = null; return; } // sent, or someone else's form
    if (w.sels.includes(sel)) { const v = new Set(w.sels.map(s => at(s)?.value || '')); if (v.size > 1 || v.has('')) return; w.password = [...v][0]; }
    const opened = written(openedWith(w.form, w.taught)), now = JSON.stringify([w.password, opened]);
    if (!w.password || now === w.last) return;
    w.last = now;
    askPassword({ pid: w.pid, password: w.password, ...opened }).then(a => {
      for (const s of w.sels) { const e = at(s); if (e) { mark(e, !a.error); e.title = a.error ? 'Not saved in Bitaqa Desk: ' + a.error : 'Saved in Bitaqa Desk'; } }
      if (a.error) w.last = '';
    });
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
  window.addEventListener('beforeunload', () => { leaving = true; }, capture);
  const FAMILY = { C: ['أعزب', 'عزباء', 'عازب', 'أعزب(ة)', 'Célibataire'], M: ['متزوج', 'متزوجة', 'متزوج(ة)', 'Marié', 'Mariée', 'Marié(e)'], D: ['مطلق', 'مطلقة', 'مطلق(ة)', 'Divorcé', 'Divorcée', 'Divorcé(e)'], V: ['أرمل', 'أرملة', 'أرمل(ة)', 'Veuf', 'Veuve', 'Veuf(ve)'] };
  const ORDER = k => /_wilaya$|_country$/.test(k) ? 1 : /_commune$|_office$/.test(k) ? 2 : 0;
  async function fill(profile, map, pid, resumed = false) {
    const wrong = dgsn() ? wrongPerson(profile) : eccp() ? wrongAccount(profile) : null;
    if (wrong) return { done: [], failed: [wrong], left: [] };
    const p = { ...profile }, other = who && who.sure && who.pid !== pid;
    who = null; // nothing is saved while we are filling
    for (const l of ['fr', 'ar']) p['full_name_' + l] = [p['last_name_' + l], p['first_name_' + l]].filter(Boolean).join(' ');
    for (const l of ['fr', 'ar']) p['mother_full_' + l] = p['mother_last_' + l] && p['mother_first_' + l] ? p['mother_last_' + l] + ' ' + p['mother_first_' + l] : '';
    if (eccp()) p.res_office = p.res_commune;
    if (p.shop_email && mailsDocument()) { p.email = p.shop_email; p.email_made = false; }
    if (p.nin) p.nationality = { fr: 'Algérienne', ar: 'جزائرية' }; // only citizens have a NIN
    if (p.family_status) p.family_status = FAMILY[p.family_status];
    if (tabioucom() && p.birth_presumed && p.birth_date) p.birth_date = p.birth_date.slice(0, 4) + '-01-01'; // "01/01/year in presumed case"
    if (nif() && p.birth_wilaya) p.birth_wilaya = p.birth_wilaya.of48 || p.birth_wilaya.old || p.birth_wilaya; // it only knows the 48 older ones
    if (p.birth_wilaya) p.birth_country = { fr: 'Algérie', ar: 'الجزائر' };
    const homes = [p.address_fr, p.address].filter(Boolean); // the one in the language of the box, or the only one there is
    const home = e => homes.find(a => isArabic(a) === (!cnas() && arabicPage(e))) || homes[0] || '';
    p.address = homes[0] || '';
    const taught = new Map(map.map(m => [m.sel, m.key])), done = [], failed = [], radios = new Set(), jobs = [], seen = new Set();
    // Bitaqa Desk made this address from the name. One already written on the page, by the person or the site, is worth more.
    if (p.email_made && !other && fields().some(e => (taught.get(selector(e)) || want(e)) === 'email' && e.value?.trim() && norm(e.value) !== norm(p.email))) p.email = '';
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
      const e = at(j.sel) || j.e, v = j.key === 'address' ? home(e) : p[j.key];
      // The previous customer's phone must not be sent with this one's form.
      if (!v && other && KEEP.has(j.key) && e.matches('input,textarea') && e.value) { type(e, ''); early.delete(j.sel); }
      if (!v) continue;
      if (j.key === 'address' && cnas() && isArabic(v)) { mark(e, false); failed.push({ key: j.key, why: 'this website takes it in French only. Type it here, it is kept for next time' }); continue; }
      if (j.key === 'birth_date' && p.birth_presumed && dgsn() && !yearOnly(e)) { mark(e, false); failed.push({ key: j.key, why: 'it is presumed on the card. Tick "مفترض / Présumé", then press Fill again' }); continue; }
      if (j.key === 'birth_date' && p.birth_presumed && datePart(e) !== undefined) { // only the year is known
        if (datePart(e)) continue;
        const ok = putDatePart(e, v), box = at('input[type=checkbox][name=PRES],input[type=checkbox]#PRES'); mark(e, ok); j.shown = e.value;
        if (ok) done.push(j.key);
        if (!ok || !box?.checked) failed.push({ key: j.key, why: ok ? 'it is presumed on the card, so only the year is filled. Tick "Présumé" yourself' : 'the site did not accept it' });
        continue;
      }
      if (/_date$/.test(j.key) && !/^\d{4}-\d\d-\d\d$/.test(v) && !yearOnly(e)) { mark(e, false); failed.push({ key: j.key, why: p.birth_presumed && j.key === 'birth_date' ? 'only a presumed date is saved. Type the full date this website expects' : 'the saved date is incomplete' }); continue; }
      let ok = false; try { ok = resumed && already(e, j.key, v) || await put(e, j.sel, j.key, v); } catch { ok = false; }
      if (!leaving) await wait(30);
      if (leaving) { await wait(45000); leaving = false; } // normally ends here, and the next page carries on
      const now = at(j.sel) || e; mark(now, ok); j.shown = now.value;
      const alphabet = strict() && j.key === 'address' && /[\u0600-\u06ff]/.test(v) !== arabicPage(e); // saved in the other one
      ok ? done.push(j.key) : failed.push({ key: j.key, why: j.key === 'res_office' ? 'choose the post office yourself' : alphabet ? `this ${eccp() ? 'box' : 'page'} takes only ${arabicPage(e) ? 'Arabic' : 'Latin'} letters. Type it${eccp() ? '' : ', or change the language of the website'}` : 'the site did not accept it' });
    }
      const lists = batch.some(j => ORDER(j.key));
      batch = await until(() => { const f = find(); return f.length ? f : null; }, lists ? 2500 : 300) || []; }
    for (const j of jobs.filter(j => done.includes(j.key) && j.e.matches('input:not([type=radio])'))) { // did a page update wipe it?
      const e = at(j.sel) || j.e;
      if (!e.value) { done.splice(done.indexOf(j.key), 1); failed.push({ key: j.key, why: 'the site cleared it' }); mark(e, false); }
    }
    // A site script may have changed something after we filled it: look once more at the dates.
    await wait(200);
    for (const j of jobs.filter(j => /_date$/.test(j.key) && done.includes(j.key) && j.shown !== undefined)) {
      const e = at(j.sel) || j.e, [y, m, d] = p[j.key].split('-'), s = e.value.replace(/\D/g, '');
      if (e.value !== j.shown && s !== d + m + y && s !== y + m + d) { done.splice(done.indexOf(j.key), 1); failed.push({ key: j.key, why: 'the site changed the date' }); mark(e, false); }
    }
    if (p.email_made && done.includes('email')) {
      failed.push({ key: 'email', why: 'made from the name. Open this account before you send the form, or nothing sent to it arrives' });
      for (const j of jobs.filter(j => j.key === 'email')) mark(at(j.sel) || j.e, false);
    }
    const secret = pid ? await putPassword(taught, pid, other) : null;
    if (secret) secret.ok ? done.push('site_password') : failed.push({ key: 'site_password', why: secret.why });
    const bad = new Set(jobs.filter(j => failed.some(f => f.key === j.key)).map(j => j.sel));
    const left = fields().filter(e => e.type !== 'radio' && !(tabioucom() && !control(e)) && !bad.has(selector(e)) && (e.matches('select') ? e.selectedIndex <= 0 : e.matches('mat-select') ? e.classList.contains('mat-select-empty') || e.classList.contains('mat-mdc-select-empty') : e.matches('input,textarea') && !e.value))
      .map(e => (labels(e)[0] || names(e)[0] || 'A field').replace(/\s+/g, ' ')).slice(0, 15);
    if (pid) {
      const proof = jobs.filter(j => PROOF.test(j.key) && done.includes(j.key) && j.shown).map(j => ({ sel: j.sel, shown: j.shown }));
      const before = Object.fromEntries([...early.values()].filter(x => !p[x.key]).map(x => [x.key, x.value]));
      early.clear(); base.clear(); hands.clear();
      who = { pid, taught, proof, sure: true }; people.unshift(who);
      look(false);
      if (!other && Object.keys(before).length) tell(before, 'ask');
    }
    return jobs.length || left.length || secret ? { done, failed, left } : null;
  }

  // ---- keeping what a person types: phone, parents, address... everything the card doesn't have ----
  // Only real typing or clicking counts, and only a value that changed, so the site's own defaults are never saved.
  const KEEP = new Set(['family_status', 'profession', 'mother_full_fr', 'mother_full_ar', 'phone', 'email', 'address', 'address_fr', 'birth_act', 'res_wilaya', 'res_commune', 'father_first_fr', 'mother_last_fr', 'mother_first_fr', 'father_first_ar', 'mother_last_ar', 'mother_first_ar']);
  const PROOF = /^(nin|card_number|licence_number|birth_date|(last|first|full)_name_..)$/;
  const base = new Map(), early = new Map(); // field -> value last seen; typed before we knew the customer
  const hands = new Set(); // fields the person went into: a site may change the others by itself
  let who = null;
  const people = []; // everyone filled on this page, newest first: a declarer and the owner of the documents
  const chosen = e => e.matches('select') ? (e.selectedIndex > 0 || e.value ? e.options[e.selectedIndex]?.text || '' : '')
    : e.matches('input,textarea') ? e.value : (e.querySelector('.mat-select-value-text,.mat-mdc-select-value-text,.ng-value-label') || { textContent: '' }).textContent;
  // Same customer still on the page? After sending, many sites empty the form and stay on the same page.
  const same = () => people.find(w => w.proof.length > 0 && w.proof.every(x => at(x.sel)?.value === x.shown));
  function look(tellAbout, midway = false) { // midway: a box being typed in is not finished, leave it for later
    const news = {};
    for (const e of fields()) {
      if (e.type === 'radio' || /^confirm/i.test(control(e))) continue; // "type it again" only repeats the first box
      if (midway && e === document.activeElement && e.matches('input,textarea')) continue;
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
    if (sure) who = sure;
    tell(Object.fromEntries(Object.entries(news).map(([k, n]) => [k, n.v])), sure ? 'auto' : 'ask').then(r => {
      for (const k in news) if (r?.saved.some(s => s === k || s === k + '_fr' || s.slice(0, -3) === k.slice(0, -3) || /^mother_full/.test(k) && /^mother_/.test(s))) { mark(news[k].e, true); news[k].e.title = 'Saved in Bitaqa Desk'; }
    });
  }
  async function tell(values, mode) { try { return await chrome.runtime.sendMessage({ typed: { pid: who.pid, values, mode } }); } catch { return null; } }
  let later;
  const soon = ev => { if (!ev.isTrusted) return; clearTimeout(later); later = setTimeout(() => look(true, ev.type === 'click'), 600); };
  window.addEventListener('focusin', ev => {
    if (!ev.isTrusted) return;
    const list = ev.target.closest?.('ng-select,mat-select,.el-select input'); if (list) hands.add(selector(list));
    for (const e of fields()) { const s = selector(e); if (!base.has(s) && e.type !== 'radio' && KEEP.has(who?.taught?.get(s) || want(e))) base.set(s, chosen(e).trim()); }
  }, capture);
  window.addEventListener('input', ev => { if (ev.isTrusted && ev.target.matches?.('input,select,textarea')) hands.add(selector(ev.target)); }, capture);
  window.addEventListener('change', ev => { if (!ev.isTrusted) return; look(true); if (ev.target.matches?.('input')) follow(ev.target); }, capture); // at once: the page may be leaving
  // A phone mask (DGSN) takes over the keys and writes the value itself: no real input or change event reaches us.
  const byHand = ev => { if (ev.isTrusted && ev.target.matches?.('input,textarea')) hands.add(selector(ev.target)); };
  window.addEventListener('keyup', ev => { if ((ev.key.length === 1 || /^(Backspace|Delete)$/.test(ev.key)) && !ev.ctrlKey && !ev.metaKey) byHand(ev); }, capture);
  window.addEventListener('paste', byHand, capture);
  window.addEventListener('focusout', ev => { if (ev.isTrusted && ev.target.matches?.('input,textarea') && hands.has(selector(ev.target))) look(true); }, capture);
  window.addEventListener('click', soon, capture); // lists that are not real <select>s
  window.addEventListener('keyup', ev => { if (ev.key === 'Enter' || ev.key.startsWith('Arrow')) soon(ev); }, capture);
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
  }, capture);
  // Some sites open the calendar on a click in the box, which gets in the way. Its button and Alt+Down still open it.
  window.addEventListener('click', ev => {
    const e = dateBox(ev); if (!e) return;
    ev.stopImmediatePropagation();
    const before = e.value; // select all, so typing replaces the old date; Chrome drops the selection just after a click
    setTimeout(() => { if (before && e.value === before && document.activeElement === e) e.select(); });
  }, capture);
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
  }, capture);

  let off = null;
  function pick(token, key) {
    stopPick();
    const h = ev => {
      let e = ev.target.closest('input,select,textarea,mat-select,ng-select,[role=combobox]') || ev.target.closest('.ui-selectonemenu')?.querySelector('select') || ev.target.closest('label')?.control || ev.target.closest('mat-form-field')?.querySelector('input,mat-select,textarea');
      if (!e) return;
      ev.preventDefault(); ev.stopImmediatePropagation();
      if (/^(checkbox|hidden|submit)$/.test(e.type) || key !== 'skip' && (e.type === 'password') !== (key === 'site_password')) return; // a password never goes where it can be read
      if (/_(focus|filter)$/.test(e.id)) e = e.closest('.ui-selectonemenu')?.querySelector('select') || e;
      chrome.runtime.sendMessage({ token, picked: { sel: selector(e), label: labels(e)[0] || '' } }); stopPick();
    };
    document.addEventListener('mousedown', h, true); document.documentElement.style.cursor = 'crosshair';
    off = () => { document.removeEventListener('mousedown', h, true); document.documentElement.style.cursor = ''; };
    return true;
  }
  function stopPick() { if (off) off(); off = null; }
  window.__bitaqa = { version: VERSION, alive, stop: () => life.abort(), fill, pick, stopPick, classify, best };
})();
