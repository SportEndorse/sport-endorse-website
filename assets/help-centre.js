/* =====================================================================
   Help centre (/help): user-type chooser, chat and browsable answers.

   Ported from the developer handoff prototype
   (sport-endorse-help-section/index.html, 11 Dec 2026). Changes for the site:
   - wrapped in its own scope, and only looks inside #se-help;
   - reads /help/knowledge-base.json, which build.py generates from
     content/help-knowledge-base.json without the internal review fields
     (note, tracker, clause) and without the entries on hold;
   - the "review notes" toggle and the in-Claude preview path are removed;
   - the chat posts to /api/support-chat only after that endpoint reports
     {"live": true}. Until then, and whenever a request fails, the chat shows
     the closest help article found by keyword search (no server call).
   Content changes belong in content/help-knowledge-base.json, not here.
   ===================================================================== */
(() => {
  'use strict';
  const root = document.getElementById('se-help');
  if (!root) return;

  const CONFIG = {
    kbUrl: '/help/knowledge-base.json',
    // Server endpoint. It receives {role, question, history} and returns {answer, sources:[entry ids]}.
    // Used only once a GET to it returns {"live": true} (see api/support-chat.py).
    chatUrl: '/api/support-chat',
    chatTimeoutMs: 30000,
    suggestions: {
      talent: ['How do I get verified?', 'There is no Apply button', 'How much commission do I pay?', 'When do I get paid?'],
      brand: ['How do I post an opportunity?', 'Why does the offer show a lower amount?', 'Can I message an athlete directly?', 'When do I pay?'],
      agency: ['How do agencies use Sport Endorse?', 'What is the Agent Partner Programme?', 'What commission applies to deals?'],
      university: ['How does NIL work for universities?', 'What is the Sport Endorse Academy?', 'How do our student-athletes join?']
    },
    // Each user type: display name, heading, how the assistant is told who it is talking to, and a line under the heading.
    // The "who" text is repeated in api/support-chat.py (ROLES); keep the two in step.
    roles: {
      talent: {name: 'Talent', title: 'Answers for Talent', who: 'Talent (an athlete or creator)', sub: 'How the website works today. Open a question to see the answer.'},
      brand: {name: 'Brand', title: 'Answers for Brands', who: 'a Brand (a company booking talent)', sub: 'How the website works today. Open a question to see the answer.'},
      agency: {name: 'Agency', title: 'Answers for Agencies', who: 'an agency (a marketing agency running client campaigns, or a sports agency or agent representing athletes)', sub: 'This section is new and still short. Marketing agencies will find step-by-step help under Brand.'},
      university: {name: 'University', title: 'Answers for Universities', who: 'a university or college running an NIL programme for student-athletes', sub: 'This section is new and still short. Step-by-step help for student-athletes is under Talent.'}
    }
  };

  const $ = s => root.querySelector(s);
  const store = {
    get(k){ try { return localStorage.getItem(k); } catch(e){ return null; } },
    set(k,v){ try { localStorage.setItem(k,v); } catch(e){} }
  };
  let KB = null, role = null, endpoint = '';
  let chatHistory = [], busy = false;

  /* ---------- text helpers ---------- */
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function md(src){                       // escape first, then a small safe subset: paragraphs, lists, **bold**
    const inline = t => t.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    let out = '', list = null;
    const close = () => { if (list){ out += '</' + list + '>'; list = null; } };
    for (const raw of esc(src).split('\n')){
      const l = raw.trim(); let m;
      if ((m = l.match(/^\d+[.)]\s+(.*)/))){ if (list !== 'ol'){ close(); out += '<ol>'; list = 'ol'; } out += '<li>' + inline(m[1]) + '</li>'; }
      else if ((m = l.match(/^[-*•]\s+(.*)/))){ if (list !== 'ul'){ close(); out += '<ul>'; list = 'ul'; } out += '<li>' + inline(m[1]) + '</li>'; }
      else if (!l){ close(); }
      else { close(); out += '<p>' + inline(l) + '</p>'; }
    }
    close(); return out;
  }

  /* ---------- simple keyword search (used for the search box and as the chat fallback) ---------- */
  const STOP = new Set('a an and are as at be but by can do does for from has have how i if in is it me my of on or so that the there this to was we what when where which who why will with you your im am not no get got'.split(' '));
  const ALIAS = {paid:'pay',payment:'pay',payments:'pay',payout:'pay',money:'pay',paying:'pay',verified:'verify',verification:'verify',verifying:'verify',
    cancelled:'cancel',cancelling:'cancel',cancellation:'cancel',canceled:'cancel',withdraw:'cancel',applied:'apply',applying:'apply',application:'apply',
    fees:'fee',athlete:'talent',athletes:'talent',talents:'talent',brands:'brand',company:'brand',sponsor:'brand',offers:'offer',deals:'deal',
    opportunities:'opportunity',opportunity:'opportunity',gig:'opportunity',job:'opportunity',subscription:'subscribe',subscriptions:'subscribe',
    invoice:'pay',invoices:'pay',price:'fee',prices:'fee',cost:'fee',costs:'fee',rate:'commission',percentage:'commission',cut:'commission',
    message:'messenger',messages:'messenger',chat:'messenger',contact:'messenger',id:'verify',passport:'verify',iban:'bank',account:'account',
    declined:'decline',confirmed:'confirm',confirming:'confirm',button:'button',missing:'no',gone:'no'};
  function tokens(s){
    return String(s).toLowerCase().replace(/[^a-z0-9 ]+/g,' ').split(/\s+/).filter(t => t && !STOP.has(t))
      .map(t => ALIAS[t] || (t.length > 4 ? t.replace(/(ing|ed|es|s)$/,'') : t));
  }
  function rank(query){
    const qt = [...new Set(tokens(query))];
    if (!qt.length) return [];
    return visible().map(e => {
      let s = 0;
      for (const t of qt){ if (e._q.has(t)) s += 3; if (e._a.has(t)) s += 1; if (e._s.has(t)) s += 1; }
      return {e, s};
    }).filter(x => x.s > 0).sort((a,b) => b.s - a.s);
  }

  /* ---------- data ---------- */
  // 'both' means Talent and Brand (the shared deal rules). Agency and University see only their own entries.
  const forRole = e => e.audience === role || (e.audience === 'both' && (role === 'talent' || role === 'brand'));
  const visible = () => KB.entries.filter(e => forRole(e) && e.status !== 'hold');
  const byId = id => KB.entries.find(e => e.id === id);
  const guideOf = e => e.guide ? KB.guides.find(g => g.id === e.guide) : null;
  const linkable = u => typeof u === 'string' && /^(https:\/\/|\/(?!\/))/.test(u);   // https or same-site path

  /* ---------- topics column ---------- */
  function guideCard(g){
    if (!linkable(g.url)) return '';      // a guide without a hosted video is not shown
    const inner = '<i aria-hidden="true">▶</i><div><b>Watch: ' + esc(g.title) + '</b><small>' + esc(g.seconds + ' sec · ' + g.platform) + '</small></div>';
    return '<a class="guide" href="' + esc(g.url) + '" target="_blank" rel="noopener">' + inner + '</a>';
  }
  function entryHtml(e){
    let h = '<details id="q-' + esc(e.id) + '"><summary>' + esc(e.q) + '</summary><div class="ans">' + md(e.a);
    const g = guideOf(e); if (g) h += guideCard(g);
    return h + '</div></details>';
  }
  function renderTopics(){
    if (!KB || !role) return;
    const query = $('#search').value.trim();
    const list = $('#list'), jump = $('#jump');
    if (query){
      const hits = rank(query);
      jump.innerHTML = '';
      list.innerHTML = hits.length ? hits.map(x => entryHtml(x.e)).join('')
        : '<p class="empty">No answers match that. Try different words, ask in the chat, or email ' + esc(KB.contact.general) + '.</p>';
      return;
    }
    const all = visible(); let html = '', chips = '', n = 0;
    for (const name of (KB.sections[role] || [])){
      const items = all.filter(e => e.section === name);
      if (!items.length) continue;
      n++;
      chips += '<button type="button" data-sec="sec-' + n + '">' + esc(name) + '</button>';
      html += '<div class="sec" id="sec-' + n + '"><h3><b>' + n + '</b>' + esc(name) + '</h3>' + items.map(entryHtml).join('') + '</div>';
    }
    jump.innerHTML = chips; list.innerHTML = html;
  }
  function openEntry(id){
    if ($('#search').value){ $('#search').value = ''; renderTopics(); }
    const el = document.getElementById('q-' + id);
    if (!el) return;
    el.open = true; el.scrollIntoView({behavior:'smooth', block:'center'});
  }

  /* ---------- chat column ---------- */
  function addMsg(who, html){
    const d = document.createElement('div');
    d.className = 'msg ' + who; d.innerHTML = html;
    $('#log').appendChild(d); $('#log').scrollTop = $('#log').scrollHeight;
    return d;
  }
  function sourcesHtml(ids){
    const es = ids.map(byId).filter(e => e && forRole(e) && e.status !== 'hold').slice(0,3);
    if (!es.length) return '';
    let h = '';
    const g = es.map(guideOf).find(x => x && linkable(x.url)); if (g) h += guideCard(g);
    h += '<div class="src"><span>From the help centre</span>' + es.map(e => '<button type="button" data-open="' + esc(e.id) + '">' + esc(e.q) + '</button>').join('') + '</div>';
    return h;
  }
  function resetChat(){
    chatHistory = []; $('#log').innerHTML = '';
    const who = CONFIG.roles[role].name;
    $('#chatRole').textContent = 'Answering for: ' + who;
    addMsg('bot', md('Hi. Ask me how to do something on Sport Endorse and I will answer from our ' + who + ' help content. Please do not share passwords, card or bank details here.'));
    $('#chips').innerHTML = CONFIG.suggestions[role].map(s => '<button type="button">' + esc(s) + '</button>').join('');
  }
  function setMode(){
    const m = $('#mode');
    if (endpoint){
      // Privacy note, shown only when questions are sent to the server (and logged there).
      m.innerHTML = 'Answers are written by an AI assistant from our help content, so check anything important with our team. ' +
        'Questions are logged to improve the help centre. <a href="/privacy-centre">Privacy centre</a>';
    } else {
      m.textContent = 'Answers show the closest matching help article.';
    }
  }

  function localAnswer(hits){               // no-AI answer: the closest article
    if (hits.length && hits[0].s >= 3){
      const e = hits[0].e;
      return {answer: '**' + e.q + '**\n\n' + e.a, sources: hits.slice(0,3).map(x => x.e.id)};
    }
    return {answer: 'I could not find that in our help content. Try different words, browse the topics, or email ' + KB.contact.general + ' and the team will help.', sources: []};
  }

  /* ===== BACKEND =================================================================
     1. Endpoint live (server said {"live": true}) -> POST to /api/support-chat.
     2. Otherwise, or if that request fails       -> closest help article by keyword. */
  async function getAnswer(question){
    const hits = rank(question);
    if (endpoint){
      const ctl = typeof AbortController === 'function' ? new AbortController() : null;
      const timer = ctl ? setTimeout(() => ctl.abort(), CONFIG.chatTimeoutMs) : 0;
      try {
        const r = await fetch(endpoint, {method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({role, question, history: chatHistory.slice(-6)}), signal: ctl ? ctl.signal : undefined});
        if (!r.ok) throw new Error('chat endpoint ' + r.status);
        const j = await r.json();
        const answer = String((j && j.answer) || '').trim();
        if (!answer) throw new Error('empty answer');
        return {answer, sources: Array.isArray(j.sources) ? j.sources.map(String) : []};
      } catch (err){
        const fb = localAnswer(hits);
        fb.answer = (fb.sources.length ? 'The assistant is not available right now, so here is the closest help article.\n\n'
                                       : 'The assistant is not available right now.\n\n') + fb.answer;
        return fb;
      } finally {
        if (timer) clearTimeout(timer);
      }
    }
    return localAnswer(hits);
  }

  async function ask(text){
    text = text.trim();
    if (!text || busy || !KB || !role) return;
    busy = true; $('#send').disabled = true; $('#chips').innerHTML = '';
    addMsg('user', esc(text));
    const bubble = addMsg('bot', '<span class="typing">Looking that up…</span>');
    let res;
    try { res = await getAnswer(text); }
    catch (e){ res = {answer: 'Sorry, something went wrong on our side. Please try again, or email ' + KB.contact.general + '.', sources: []}; }
    bubble.innerHTML = md(res.answer) + sourcesHtml(res.sources);
    $('#log').scrollTop = $('#log').scrollHeight;
    chatHistory.push({role:'user', content:text}, {role:'assistant', content:res.answer});
    busy = false; $('#send').disabled = false;
  }

  /* ---------- role routing: #talent, #brand, #agency, #university ---------- */
  function setRole(r){
    role = r;
    $('#chooser').hidden = !!r; $('#help').hidden = !r; $('#switch').hidden = !r;
    root.classList.toggle('has-role', !!r);
    $('#heroSub').textContent = r ? 'Ask a question or browse the answers. Switch below if we have you wrong.' : 'Tell us who you are, then ask a question or browse the answers.';
    root.querySelectorAll('.seg a').forEach(a => a.setAttribute('aria-current', String(a.dataset.role === r)));
    if (!r || !KB) return;
    store.set('se-help-role', r);
    $('#topicsTitle').textContent = CONFIG.roles[r].title;
    $('#topicsSub').textContent = CONFIG.roles[r].sub;
    $('#search').value = '';
    renderTopics(); resetChat(); setMode();
  }
  function route(){
    const h = location.hash.replace('#','');
    const saved = store.get('se-help-role');
    setRole(CONFIG.roles[h] ? h : (role || (CONFIG.roles[saved] ? saved : null)));
  }

  /* ---------- wiring ---------- */
  function submitAsk(){
    const v = $('#q').value;
    if (busy || !KB || !role || !v.trim()) return;   // keep the text if it cannot be sent yet
    $('#q').value = ''; ask(v);
  }
  $('#ask').addEventListener('submit', e => { e.preventDefault(); submitAsk(); });
  $('#q').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing){ e.preventDefault(); submitAsk(); } });
  $('#chips').addEventListener('click', e => { const b = e.target.closest('button'); if (b) ask(b.textContent); });
  $('#log').addEventListener('click', e => { const b = e.target.closest('[data-open]'); if (b) openEntry(b.dataset.open); });
  $('#jump').addEventListener('click', e => { const b = e.target.closest('[data-sec]'); if (b){ const el = document.getElementById(b.dataset.sec); if (el) el.scrollIntoView({behavior:'smooth', block:'start'}); } });
  $('#search').addEventListener('input', renderTopics);
  window.addEventListener('hashchange', route);

  route();                                  // show the right layout straight away; content fills in when loaded
  fetch(CONFIG.kbUrl).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(kb => {
    kb.entries.forEach(e => { e._q = new Set(tokens(e.q)); e._a = new Set(tokens(e.a)); e._s = new Set(tokens(e.section)); });
    KB = kb; route();
  }).catch(() => {
    $('#chooser').hidden = true; $('#help').hidden = false;
    $('#list').innerHTML = '<p class="empty">The help content could not be loaded. Please refresh the page, or email <a href="mailto:info@sportendorse.com">info@sportendorse.com</a>.</p>';
  });

  // Written chat answers are switched on from the server side only (api/support-chat.py).
  fetch(CONFIG.chatUrl, {headers:{'Accept':'application/json'}, cache:'no-store'})
    .then(r => r.ok ? r.json() : null)
    .then(j => { if (j && j.live === true){ endpoint = CONFIG.chatUrl; if (role && KB) setMode(); } })
    .catch(() => {});
})();
