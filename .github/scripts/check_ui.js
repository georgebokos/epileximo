/* Έλεγχος της σελίδας σε πραγματικό browser.
 *
 * Τρέχει στο workflow, πάνω στο ίδιο index.html που θα δει ο χρήστης, και
 * δεν διορθώνει τίποτα: ή όλα καθαρά, ή λέει τι έσπασε.
 *
 * Η είσοδος γίνεται με email και εξαψήφιο κωδικό, πάνω στον εικονικό
 * διακομιστή .github/scripts/mock_auth.py — όχι στον πραγματικό. Έτσι ο
 * έλεγχος δεν χρειάζεται κανένα μυστικό και δεν στέλνει email σε κανέναν:
 * το auth.json που βλέπει ο browser αντικαθίσταται εν πτήσει. Η πύλη
 * ελέγχεται κανονικά — δεν παρακάμπτεται.
 *
 *   python3 .github/scripts/mock_auth.py 8788 &
 *   node .github/scripts/check_ui.js http://127.0.0.1:8777/
 */
const { chromium } = require('playwright');
const BASE  = process.argv[2] || 'http://127.0.0.1:8777/';
const MOCK  = process.env.MOCK_AUTH || 'http://127.0.0.1:8788';
const EMAIL = 'elegxos@example.com';
const CODE  = '123456';          // ο κωδικός που δέχεται ο εικονικός διακομιστής

/* Σενάρια που ΠΡΕΠΕΙ να απαντούν: αντικείμενο, αντικείμενο+περιοχή,
   σκέτη περιοχή. Το «βρέθηκαν 0» δεν είναι σφάλμα — σφάλμα είναι να μην
   καταλάβει η αναζήτηση τι της ζητήθηκε. */
const SEARCHES = [
  { q: 'leader',                             theme: 1, area: 0 },
  { q: 'ψηφιακος μετασχηματισμος',           theme: 1, area: 0 },
  { q: 'τουρισμος Λαρισα',                   theme: 1, area: 1 },
  { q: 'μεταποιηση στην Κεντρικη Μακεδονια', theme: 1, area: 1 },
  { q: 'Θεσσαλονικη',                        theme: 0, area: 1 },
  { q: 'νεανικη επιχειρηματικοτητα',         theme: 1, area: 0 },
];
const SCREENS = ['pn','p0','p1','p2','p3','p4','p5','p6','p7','ps','psrc'];
const WIDTHS  = [[1920,1080],[1280,900],[390,844]];

const fail = [];
const add  = m => { fail.push(m); console.error('⛔ ' + m); };
const done = (ok, note, extra) =>
  console.log('__RESULT__' + JSON.stringify(Object.assign({ ok, note }, extra || {})));

(async () => {
  try {
    const r = await fetch(MOCK + '/auth/v1/otp', {
      method: 'POST',
      headers: { 'apikey': 'mock-anon-key', 'content-type': 'application/json' },
      body: JSON.stringify({ email: EMAIL }) });
    if (!r.ok) throw new Error('HTTP ' + r.status);
  } catch (e) {
    done(false, 'ο εικονικός διακομιστής εισόδου δεν απαντά στο ' + MOCK +
                ' (' + e.message + ') — ο έλεγχος στον browser δεν έτρεξε');
    process.exit(1);
  }
  const b = await chromium.launch();
  const p = await (await b.newContext({ viewport: { width: 1400, height: 950 } })).newPage();
  const errs = [];
  let quiet = true;    // όσο δοκιμάζουμε σκόπιμα αποτυχίες (είσοδος, πόρτα)
  const expected = t => quiet && /Failed to load resource/.test(t);
  p.on('pageerror', e => errs.push('σφάλμα κώδικα: ' + e.message));
  p.on('console',  m => {
    if (m.type() === 'error' && !expected(m.text())) errs.push('κονσόλα: ' + m.text());
  });
  p.on('response', r => {
    if (r.status() < 400) return;
    if (r.url().startsWith(MOCK)) return;      // τις κρίνει η ίδια η είσοδος
    if (quiet) return;                         // τις προκαλέσαμε εμείς
    errs.push('HTTP ' + r.status() + ' ' + r.url());
  });

  await p.route('**/auth.json', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ url: MOCK, anonKey: 'mock-anon-key' }) }));

  let ana = { n: 0, bad: [], ms: 0 };
  const rows = [];
  try {
    await p.goto(BASE, { waitUntil: 'networkidle', timeout: 60000 });

    /* 1. Είσοδος: email → εξαψήφιος κωδικός. Λάθος κωδικός δεν ανοίγει. */
    const shut = () => p.evaluate(
      () => document.getElementById('gate').classList.contains('off'));
    if (await shut()) add('η σελίδα δεν ξεκίνησε κλειδωμένη');

    await p.fill('#gateEmail', EMAIL);
    await p.click('#gateSend');
    await p.waitForSelector('#gateCodeForm:not([hidden])', { timeout: 20000 })
      .catch(() => add('δεν άνοιξε το βήμα του κωδικού μετά την αποστολή'));

    /* Η φόρμα υποβάλλεται μόνη της στο έκτο ψηφίο — γι' αυτό εδώ
       συμπληρώνουμε μόνο· ένα κλικ από πάνω θα ήταν δεύτερη υποβολή. */
    await p.fill('#gateCode', '000000');
    await p.waitForFunction(
      () => /\S/.test(document.getElementById('gateMsg').textContent),
      null, { timeout: 20000 }).catch(() => add('ο λάθος κωδικός δεν πήρε απάντηση'));
    if (await shut()) add('η πύλη άνοιξε με λάθος κωδικό');

    await p.fill('#gateCode', CODE);
    await p.waitForFunction(() => document.getElementById('gate').classList.contains('off'),
      null, { timeout: 20000 }).catch(() => add('η πύλη δεν άνοιξε με τον σωστό κωδικό'));

    /* Ο κωδικός μιας χρήσης δεν επιτρέπεται να μείνει πουθενά. */
    const kept = await p.evaluate(c => {
      const hit = [];
      for (const st of ['localStorage','sessionStorage']) {
        const s = window[st];
        for (let i = 0; i < s.length; i++) {
          const k = s.key(i);
          if (String(s.getItem(k)).includes(c)) hit.push(st + ':' + k);
        }
      }
      return hit;
    }, CODE);
    if (kept.length) add('ο κωδικός μιας χρήσης αποθηκεύτηκε: ' + kept.join(', '));
    quiet = false;
    await p.waitForTimeout(1800);

    /* 2. Τα δεδομένα φτάνουν στη σελίδα. */
    await p.waitForFunction(
      () => typeof LIB !== 'undefined' && LIB.feed && (LIB.feed.items || []).length > 0,
      null, { timeout: 40000 }).catch(() => add('δεν φόρτωσε η ροή προσκλήσεων'));
    for (const [name, expr] of [
      ['areas.json',  () => typeof AREAS  !== 'undefined' && !!AREAS && (AREAS.regions || []).length === 13],
      ['themes.json', () => typeof THEMES !== 'undefined' && THEMES.length > 10],
    ]) {
      if (!await p.evaluate(expr).catch(() => false)) add('δεν φόρτωσε το ' + name);
    }

    /* 3. Κάθε οθόνη ανοίγει — ή είναι κλειδωμένη για δηλωμένο λόγο. */
    for (const s of SCREENS) {
      await p.evaluate(x => go(x), s);
      await p.waitForTimeout(200);
      const r = await p.evaluate(x => ({
        on: PANES.find(y => document.getElementById(y).classList.contains('on')),
        lock: typeof locked === 'function' ? !!locked(x) : false
      }), s);
      if (r.on !== s && !r.lock) add(`η οθόνη ${s} δεν άνοιξε (άνοιξε ${r.on})`);
    }

    /* 4. Η αναζήτηση καταλαβαίνει τι της ζητήθηκε. */
    await p.evaluate(() => go('p0'));
    await p.waitForTimeout(400);
    for (const s of SEARCHES) {
      await p.fill('#qsQ', s.q);
      await p.waitForTimeout(350);
      const r = await p.evaluate(() => {
        const P = qsParse(document.getElementById('qsQ').value);
        const h = qsHits(P);
        const n = k => h.filter(x => x.st.k === k).length;
        return { th: P.themes.length, ar: P.areas.length,
                 open: n('open'), soon: n('soon'),
                 cards: document.querySelectorAll('#qsOut .qshit').length,
                 html: document.getElementById('qsOut').innerHTML };
      });
      if (s.theme && !r.th) add(`«${s.q}»: δεν αναγνωρίστηκε θέμα`);
      if (s.area  && !r.ar) add(`«${s.q}»: δεν αναγνωρίστηκε περιοχή`);
      if (/undefined|\[object |NaN/.test(r.html)) add(`«${s.q}»: ακατέργαστη τιμή στην οθόνη`);
      if ((r.open + r.soon) > 0 && !r.cards)
        add(`«${s.q}»: βρήκε ${r.open + r.soon} αλλά δεν έδειξε καμία`);
      rows.push(`${s.q} → ${r.open} τρέχουν / ${r.soon} αναμένονται`);
    }
    await p.fill('#qsQ', '');
    await p.waitForTimeout(250);

    /* 5. Κάθε κατεβασμένη πρόσκληση αναλύεται, με τον ίδιο κώδικα που
          τρέχει ο χρήστης — όχι με αντίγραφό του. */
    ana = await p.evaluate(async () => {
      const out = { n: 0, bad: [], ms: 0 };
      const items = ((LIB.feed || {}).items || []).filter(i => i.hasText);
      for (const it of items) {
        try {
          const r = await fetch('calls/' + encodeURIComponent(String(it.id).replace(/^dv:/, '')) + '.json');
          if (!r.ok) { out.bad.push(it.id + ': HTTP ' + r.status); continue; }
          const d = await r.json();
          S.titleHint = it.title || ''; S.dateHint = it.date || '';
          S.files = [{ name: 'p.pdf', kind: 'Πρόσκληση', text: d.text, chars: d.text.length }];
          S.call = { title:'',code:'',authority:'',program:'',fund:'',dateFrom:'',dateTo:'',
                     totalBudget:'',minBudget:'',maxBudget:'',intensity:'',regime:'',
                     duration:'',system:'',kad:[],costs:[],crits:[],docs:[],secs:[],
                     reqs:{},areas:[],regionRates:{} };
          const t0 = performance.now();
          analyze(d.text);
          out.ms += performance.now() - t0;
          out.n++;
          const c = S.call;
          if ((c.kad || []).some(k => !k || /undefined/.test(String(k.code || k))))
            out.bad.push(it.id + ': χαλασμένος ΚΑΔ');
          if ((c.secs || []).some(x => !x || !x.title))
            out.bad.push(it.id + ': ενότητα χωρίς τίτλο');
          if (c.dateTo && !/^\d{4}-\d{2}-\d{2}$/.test(c.dateTo))
            out.bad.push(it.id + ': άκυρη προθεσμία ' + c.dateTo);
        } catch (e) { out.bad.push(it.id + ': ' + (e.message || e)); }
      }
      return out;
    }).catch(e => ({ n: 0, bad: ['η ανάλυση δεν έτρεξε: ' + (e.message || e)], ms: 0 }));
    if (ana.bad.length)
      add(`${ana.bad.length} προσκλήσεις με πρόβλημα στην ανάλυση: ` + ana.bad.slice(0, 3).join(' | '));
    if (!ana.n) add('δεν αναλύθηκε καμία πρόσκληση');

    /* 6. Τίποτα δεν ξεφεύγει πλάγια σε κανένα πλάτος. */
    for (const [w, h] of WIDTHS) {
      await p.setViewportSize({ width: w, height: h });
      for (const s of ['pn', 'p0', 'p2', 'psrc']) {
        await p.evaluate(x => go(x), s);
        await p.waitForTimeout(220);
        const over = await p.evaluate(() =>
          document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (over > 2) add(`οριζόντια υπερχείλιση ${over}px στο ${s} σε πλάτος ${w}px`);
      }
    }

    /* 7. Η πόρτα των δεδομένων αντέχει όταν γυρίσει ο διακόπτης.
          Τελευταίο, γιατί πειράζει το DATA και τη συνεδρία. */
    await p.setViewportSize({ width: 1400, height: 950 });
    quiet = true;
    const door = await p.evaluate(() => typeof dataGet === 'function'
      && typeof DATA === 'object' && DATA.base === '' && DATA.authed === false);
    if (!door) add('η πόρτα των δεδομένων λείπει ή δεν είναι σε ελεύθερη κατάσταση');

    const hdr = [];
    const spy = r => { if (/feed\.json/.test(r.url())) hdr.push(r.headers()['authorization'] || ''); };
    p.on('request', spy);
    await p.evaluate(() => { DATA.authed = true; });
    const n = await p.evaluate(async () => {
      try { const d = await dataGet('feed.json', { bust: true }); return (d.items || []).length; }
      catch (e) { return 'σφάλμα: ' + e.message; }
    });
    p.off('request', spy);
    if (typeof n !== 'number' || !n)
      add('με διαπιστευτήριο δεν ήρθαν τα δεδομένα: ' + n);
    if (!hdr.length || !hdr.every(h => /^Bearer .+/.test(h)))
      add('το διαπιστευτήριο δεν έφυγε στην κεφαλίδα: ' + JSON.stringify(hdr));

    for (const [code, want] of [[403, 'plan'], [401, 'session']]) {
      await p.route('**/feed.json*', r => r.fulfill({ status: code, body: 'x' }));
      const got = await p.evaluate(async () => {
        dataBlock = '';
        try { await dataGet('feed.json', { bust: true }); return 'πέρασε'; }
        catch (e) { return dataBlock; }
      });
      await p.unroute('**/feed.json*');
      if (got !== want) add(`HTTP ${code} δεν κρίθηκε «${want}» αλλά «${got}»`);
    }

    /* 7β. Τα πλήρη κείμενα πίσω από την είσοδο.
           Η σελίδα ξαναστήνεται με callsBase στον εικονικό, ώστε να
           ελεγχθεί ότι φεύγει διαπιστευτήριο και ότι ο ασύνδετος
           δεν περνά. */
    const STORE = MOCK + '/storage/v1/object/calls';
    const hit = [];
    const spy2 = r => {
      if (/\/object\/calls\//.test(r.url()))
        hit.push({ a: r.headers()['authorization'] || '', k: r.headers()['apikey'] || '' });
    };
    await p.unroute('**/auth.json');
    await p.route('**/auth.json', r => r.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ url: MOCK, anonKey: 'mock-anon-key', callsBase: STORE }) }));
    p.on('request', spy2);
    // Η συσκευή θυμάται ήδη τον χρήστη από το βήμα 1· καθαρίζουμε ώστε
    // να ξαναπεράσουμε από την πύλη με τη νέα ρύθμιση.
    await p.evaluate(() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} });
    await p.goto(BASE, { waitUntil: 'networkidle' });
    await p.waitForSelector('#gateEmailForm:not([hidden])', { timeout: 20000 });
    await p.fill('#gateEmail', EMAIL);
    await p.click('#gateSend');
    await p.waitForSelector('#gateCodeForm:not([hidden])', { timeout: 20000 });
    await p.fill('#gateCode', CODE);
    await p.waitForFunction(() => document.getElementById('gate').classList.contains('off'),
      null, { timeout: 20000 });
    await p.waitForTimeout(2500);

    const doc = await p.evaluate(async () => {
      const it = ((LIB.feed || {}).items || []).find(i => i.hasText);
      if (!it) return { err: 'καμία ανάρτηση με κείμενο' };
      try { const d = await feedDoc(it); return { n: (d.text || '').length }; }
      catch (e) { return { err: e.message, block: dataBlock }; }
    });
    if (doc.err || !(doc.n > 1000))
      add('ο συνδεδεμένος δεν πήρε το κείμενο από την αποθήκη: ' + (doc.err || doc.n));
    if (!hit.length || !hit.every(h => /^Bearer .+/.test(h.a) && h.k))
      add('το κείμενο ζητήθηκε χωρίς διαπιστευτήριο ή χωρίς apikey');

    const shut2 = await p.evaluate(async () => {
      sessClear(); dataBlock = '';
      const it = ((LIB.feed || {}).items || []).find(i => i.hasText);
      try { await feedDoc(it); return 'πέρασε'; } catch (e) { return dataBlock; }
    });
    if (shut2 !== 'session') add('χωρίς συνεδρία το κείμενο δεν μπλοκαρίστηκε: ' + shut2);
    p.off('request', spy2);
    quiet = false;

    /* 8. Οι νομικές σελίδες υπάρχουν και φαίνονται πριν δοθεί email. */
    if (!await p.evaluate(() => !!document.querySelector('.gatefoot a[href="oroi.html"]')))
      add('οι όροι χρήσης δεν φαίνονται στην οθόνη εισόδου');
    if (!await p.evaluate(() => !!document.querySelector('footer.foot a[href="aporrito.html"]')))
      add('η πολιτική απορρήτου λείπει από το υποσέλιδο');
    for (const f of ['oroi.html', 'aporrito.html']) {
      const r = await p.request.get(BASE.replace(/\/+$/, '') + '/' + f);
      if (r.status() !== 200) add(`${f} → HTTP ${r.status()}`);
    }

    if (errs.length)
      add(`${errs.length} σφάλματα στον browser: ` + errs.slice(0, 3).join(' | '));
  } catch (e) {
    add('ο έλεγχος διακόπηκε: ' + (e.message || e));
  } finally {
    await b.close();
  }

  done(fail.length === 0,
    fail.length
      ? fail.slice(0, 3).join(' | ')
      : `${ana.n} προσκλήσεις αναλύθηκαν (μ.ό. ${Math.round(ana.ms / Math.max(ana.n, 1))} ms) · ` +
        `${SCREENS.length} οθόνες · ${SEARCHES.length} αναζητήσεις · 0 σφάλματα`,
    { searches: rows });
  process.exit(fail.length ? 1 : 0);
})();
