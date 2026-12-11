/* Έλεγχος της σελίδας σε πραγματικό browser.
 *
 * Τρέχει στο workflow, πάνω στο ίδιο index.html που θα δει ο χρήστης, και
 * δεν διορθώνει τίποτα: ή όλα καθαρά, ή λέει τι έσπασε.
 *
 * Ο κωδικός της πύλης ΔΕΝ γράφεται εδώ — έρχεται από τη μεταβλητή
 * GATE_PW, που ορίζεται ως secret του repository. Χωρίς αυτήν ο έλεγχος
 * σταματά και το λέει· δεν επιχειρεί να παρακάμψει την πύλη.
 *
 *   node .github/scripts/check_ui.js http://127.0.0.1:8777/
 */
const { chromium } = require('playwright');
const BASE = process.argv[2] || 'http://127.0.0.1:8777/';
const PW   = process.env.GATE_PW || '';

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
  if (!PW) {
    done(false, 'δεν ορίστηκε το secret GATE_PW — ο έλεγχος στον browser δεν έτρεξε');
    process.exit(1);
  }
  const b = await chromium.launch();
  const p = await (await b.newContext({ viewport: { width: 1400, height: 950 } })).newPage();
  const errs = [];
  p.on('pageerror', e => errs.push('σφάλμα κώδικα: ' + e.message));
  p.on('console',  m => { if (m.type() === 'error') errs.push('κονσόλα: ' + m.text()); });
  p.on('response', r => { if (r.status() >= 400) errs.push('HTTP ' + r.status() + ' ' + r.url()); });

  let ana = { n: 0, bad: [], ms: 0 };
  const rows = [];
  try {
    await p.goto(BASE, { waitUntil: 'networkidle', timeout: 60000 });

    /* 1. Η πύλη ανοίγει με τον κωδικό και μόνο με αυτόν. */
    await p.fill('#gatePass', 'λάθος-κωδικός-ελέγχου');
    await p.click('#gateForm button[type=submit]');
    await p.waitForTimeout(800);
    if (await p.evaluate(() => document.getElementById('gate').classList.contains('off')))
      add('η πύλη άνοιξε με λάθος κωδικό');
    await p.fill('#gatePass', PW);
    await p.click('#gateForm button[type=submit]');
    await p.waitForFunction(() => document.getElementById('gate').classList.contains('off'),
      null, { timeout: 20000 }).catch(() => add('η πύλη δεν άνοιξε με τον σωστό κωδικό'));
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
