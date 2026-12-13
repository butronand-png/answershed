/* La decoración de la portada (spec §5.3), pasada de la maqueta portada-v8. Solo carga en "/".
   - Todo el texto ya está en el HTML: este archivo no agrega contenido que haga falta para leer la página.
   - Los títulos se ocultan letra por letra justo antes de animarlos, y se restauran al terminar.
   - La pantalla de carga solo existe si la página no terminó de cargar en LOADER_DELAY ms (una visita con caché
     no la ve). Se quita al cargar, tras al menos LOADER_MIN ms de animación, y nunca después de LOADER_MAX ms.
   - Con movimiento reducido no hay pantalla de carga, ni títulos animados, ni demostración automática: los canvas
     se dibujan quietos.
   - No guarda nada en el navegador y no pide nada a ningún servidor. */
(function () {
  'use strict';

  var LOADER_DELAY = 200, LOADER_MIN = 800, LOADER_MAX = 2300;
  var root = document.documentElement;
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var observe = 'IntersectionObserver' in window;
  var DPR = function () { return Math.min(window.devicePixelRatio || 1, 2); };
  root.classList.add('js');

  // Datos reales: la validación del 13 dic 2026 (Insightly; 200 corridas de base y 100 por fuente), los mismos del
  // reporte de la portada. `label` es la etiqueta del reporte: 'moves' (q < 0.10 tras ajustar por las 10 fuentes),
  // 'possible' (10 puntos o más sin llegar a q < 0.10) o 'none'. Solo 'moves' se resalta.
  var SOURCES = [
    { d: 'toolradar.com', eff: -28.5, ci: [-35.4, -20.7], label: 'moves' },
    { d: 'bestcrmforconsultants.com', eff: 17.5, ci: [5.8, 28.9], label: 'moves' },
    { d: 'productive.io', eff: 11.5, ci: [0.1, 23.0], label: 'possible' },
    { d: 'nethunt.com', eff: 7.5, ci: [-3.6, 19.0], label: 'none' },
    { d: 'g2.com', eff: 7.5, ci: [-3.6, 19.0], label: 'none' },
    { d: 'insightly.com', eff: -6.5, ci: [-16.4, 4.5], label: 'none' },
    { d: 'workspace369.com', eff: 5.5, ci: [-5.5, 16.9], label: 'none' },
    { d: 'crmcompared.com', eff: 1.5, ci: [-9.2, 12.9], label: 'none' },
    { d: 'salesflare.com', eff: -0.5, ci: [-11.0, 10.8], label: 'none' },
    { d: 'capterra.com', eff: -0.5, ci: [-11.0, 10.8], label: 'none' }
  ];
  var BASE = 30.5, TB = 0.15;
  var moved = function (s) { return s.label === 'moves'; };
  var fmt = function (v) { return v === 0 ? '±0' : (v < 0 ? '−' + Math.abs(v) : '+' + v); };
  // Una tasa con un decimal solo si lo tiene: 30.5%, 2%.
  var pct = function (v) { var r = Math.round(v * 10) / 10; return (r % 1 ? r.toFixed(1) : r.toFixed(0)) + '%'; };
  function bez(a, b, c, d, t) { var u = 1 - t; return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d; }

  /* Corre `draw` en cada cuadro mientras `box` está en pantalla (y nunca con movimiento reducido). */
  function loop(box, draw) {
    var visible = !observe, running = false;
    function tick() {
      if (!visible || reduce || document.hidden) { running = false; return; }
      draw();
      requestAnimationFrame(tick);
    }
    function kick() { if (!running && visible && !reduce) { running = true; requestAnimationFrame(tick); } }
    if (observe) {
      new IntersectionObserver(function (es) { visible = es[es.length - 1].isIntersecting; kick(); }).observe(box);
    }
    document.addEventListener('visibilitychange', kick);
    kick();
    return { get visible() { return visible; } };
  }

  /* El terreno de fondo. */
  function ridge() {
    var cv = document.getElementById('ridge');
    if (!cv || !cv.getContext) return;
    var ctx = cv.getContext('2d'), W = 0, H = 0, t = 0, dpr = 1, ROWS = 24, COLS = 64;
    function size() { dpr = DPR(); W = window.innerWidth; H = window.innerHeight; cv.width = W * dpr; cv.height = H * dpr; frame(); }
    function hgt(c, r) {
      return Math.sin(c * 0.31 + t) * 0.5 + Math.sin(r * 0.47 + c * 0.13 - t * 0.6) * 0.6 + Math.sin(c * 0.07 - r * 0.21 + t * 0.3) * 0.7;
    }
    function pt(c, r) {
      var z = r / (ROWS - 1), x = W / 2 + (c / (COLS - 1) - 0.5) * W * (0.8 + 2.6 * z), yb = H * (0.56 + 0.44 * z * z), amp = 22 + 64 * z;
      return [x, yb - amp * Math.max(0, hgt(c, r) + 0.6)];
    }
    function frame() {
      var r, c, p;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H); ctx.lineWidth = 1;
      for (r = 0; r < ROWS; r++) {
        ctx.strokeStyle = 'rgba(47,84,235,' + (0.04 + 0.11 * r / (ROWS - 1)) + ')'; ctx.beginPath();
        for (c = 0; c < COLS; c++) { p = pt(c, r); if (c) ctx.lineTo(p[0], p[1]); else ctx.moveTo(p[0], p[1]); }
        ctx.stroke();
      }
      ctx.strokeStyle = 'rgba(47,84,235,0.06)';
      for (c = 0; c < COLS; c += 2) {
        ctx.beginPath();
        for (r = 0; r < ROWS; r++) { p = pt(c, r); if (r) ctx.lineTo(p[0], p[1]); else ctx.moveTo(p[0], p[1]); }
        ctx.stroke();
      }
    }
    window.addEventListener('resize', size);
    size();
    loop(document.body, function () { t += 0.005; frame(); });
  }

  /* El flujo: puntos (respuestas) que salen de las fuentes, pasan por la respuesta de la IA y terminan recomendando a
     Insightly o no. Bloquear una fuente corta sus puntos y mueve la tasa de Insightly a la que se midió sin ella. */
  function makeFlow(box, o) {
    var cv = box.querySelector('canvas'), ctx = cv.getContext('2d'), W = 0, H = 0, dpr = 1;
    var n = SOURCES.length, outs = ['Insightly', 'Other brands'], OY = o.outY || [0.38, 0.62];
    var blocked = null, shown = BASE, parts = [], bits = [], labels = [], labelW = 0, i;
    var narrow = function () { return W < 560; };
    // El ancho de la etiqueta más larga se mide al cambiar de tamaño (no en cada cuadro): el flujo empieza después.
    var lp = function () { return o.leftPad(W, narrow(), labelW); }, rp = function () { return o.rightPad(W, narrow()); };
    var sy = function (k) { return H * (0.08 + 0.84 * k / (n - 1)); }, oy = function (k) { return H * OY[k]; };
    var brandP = function () { return (BASE + (blocked != null ? SOURCES[blocked].eff : 0)) / 100; };
    var font = getComputedStyle(document.body).fontFamily;
    function spawn(p, rand) {
      p.s = Math.floor(Math.random() * n); p.out = Math.random() < brandP() ? 0 : 1;
      p.t = rand ? Math.random() : 0; p.v = 0.0017 + Math.random() * 0.002; p.j = (Math.random() - 0.5) * 12; return p;
    }
    var count = window.innerWidth < 700 ? Math.round(o.count / 2) : o.count;
    for (i = 0; i < count; i++) parts.push(spawn({}, true));
    function pos(p) {
      var x0 = lp(), x1 = W - rp(), cx = x0 + (x1 - x0) * 0.5, cy = H / 2, y0 = sy(p.s) + p.j * 0.3, y1 = oy(p.out) + p.j * 0.4, t;
      if (p.t < 0.5) { t = p.t / 0.5; return [bez(x0, x0 + (cx - x0) * 0.45, cx - (cx - x0) * 0.25, cx, t), bez(y0, y0, cy + p.j * 0.2, cy, t)]; }
      t = (p.t - 0.5) / 0.5; return [bez(cx, cx + (x1 - cx) * 0.3, x1 - (x1 - cx) * 0.4, x1, t), bez(cy, cy + p.j * 0.2, y1, y1, t)];
    }
    var srcBox = document.createElement('div');
    srcBox.className = 'flow-srcs';
    SOURCES.forEach(function (s, k) {
      var el = document.createElement(o.interactive ? 'button' : 'span');
      el.className = 'flow-src'; el.textContent = s.d; el.title = s.d; el.style.top = (8 + 84 * k / (n - 1)) + '%';
      if (o.interactive) { el.type = 'button'; el.setAttribute('aria-pressed', 'false'); }
      srcBox.appendChild(el); labels.push(el);
    });
    box.appendChild(srcBox);
    function frame(advance) {
      var k, p, prev, xy, hot, sz, b, wx, y;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
      var target = BASE + (blocked != null ? SOURCES[blocked].eff : 0);
      shown = advance ? shown + (target - shown) * 0.05 : target;
      if (blocked != null) {
        y = sy(blocked); wx = pos({ s: blocked, out: 0, t: TB, j: 0 })[0];
        ctx.strokeStyle = '#e5484d'; ctx.lineWidth = 1.5; ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.moveTo(lp(), y); ctx.lineTo(wx, y); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = '#e5484d'; ctx.fillRect(wx - 1, y - 9, 3, 18);
      }
      for (k = 0; k < parts.length; k++) {
        p = parts[k]; prev = p.t; if (advance) p.t += p.v;
        if (blocked != null && p.s === blocked && ((advance && p.t >= TB && prev < TB) || (!advance && p.t >= TB))) {
          if (advance) { xy = pos(p); for (b = 0; b < 5; b++) bits.push({ x: xy[0], y: xy[1], vx: (Math.random() - 0.75) * 1.6, vy: (Math.random() - 0.5) * 1.8, life: 1 }); }
          spawn(p, !advance); continue;
        }
        if (p.t >= 1) { spawn(p, false); continue; }
        xy = pos(p); hot = p.out === 0;
        ctx.globalAlpha = hot ? 1 : 0.6; ctx.fillStyle = hot ? '#2f54eb' : '#a9b3d9'; sz = hot ? 2.6 : 2; ctx.fillRect(xy[0] | 0, xy[1] | 0, sz, sz);
      }
      for (k = bits.length - 1; k >= 0; k--) {
        b = bits[k]; b.x += b.vx; b.y += b.vy; b.life -= 0.035;
        if (b.life <= 0) { bits.splice(k, 1); continue; }
        ctx.globalAlpha = b.life; ctx.fillStyle = '#e5484d'; ctx.fillRect(b.x | 0, b.y | 0, 3, 3);
      }
      ctx.globalAlpha = 1;
      var x0 = lp(), x1 = W - rp(), cx = x0 + (x1 - x0) * 0.5, cy = H / 2, bw = narrow() ? 76 : 92;
      ctx.fillStyle = '#fff'; ctx.strokeStyle = '#111318'; ctx.lineWidth = 2; ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(cx - bw / 2, cy - 16, bw, 32, 5); else ctx.rect(cx - bw / 2, cy - 16, bw, 32);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#111318'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.font = '600 ' + (narrow() ? 12 : 13) + 'px ' + font; ctx.fillText('AI answer', cx, cy + 1);
      ctx.textAlign = 'left'; ctx.font = (narrow() ? 11 : 12) + 'px "Geist Mono", monospace';
      outs.forEach(function (t, q) {
        ctx.fillStyle = q === 0 ? '#2f54eb' : '#6b7080';
        ctx.fillText(q === 0 ? t + ' ' + pct(shown) : t, x1 + 8, oy(q));
      });
    }
    function size() {
      dpr = DPR(); W = cv.clientWidth; H = cv.clientHeight; cv.width = W * dpr; cv.height = H * dpr;
      // En pantallas angostas las etiquetas largas se cortan con puntos suspensivos (el nombre completo sale en la
      // tarjeta y en el title).
      srcBox.classList.toggle('flow-srcs-narrow', narrow());
      labelW = labels.reduce(function (m, el) { return Math.max(m, el.offsetWidth); }, 0);
      frame(false);
    }
    if ('ResizeObserver' in window) new ResizeObserver(size).observe(cv); else window.addEventListener('resize', size);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(size);
    size();
    var running = loop(box, function () { frame(true); });
    function setBlocked(k) {
      blocked = k;
      if (o.interactive) labels.forEach(function (el, q) { el.setAttribute('aria-pressed', String(q === k)); });
      if (o.onChange) o.onChange(k);
      if (reduce) frame(false);
    }
    return { setBlocked: setBlocked, labels: labels, get blocked() { return blocked; }, get visible() { return running.visible; } };
  }

  /* El hero: las diez fuentes de la validación, que se bloquean al pasar el cursor, al enfocarlas o al tocarlas, y la
     tarjeta con el efecto medido (aria-live; mientras corre la demostración sola no anuncia nada). */
  function heroFlow() {
    var wrap = document.getElementById('hero-flow');
    if (!wrap) return null;
    var box = wrap.querySelector('.flowbox');
    var card = document.createElement('div');
    card.className = 'effect'; card.dataset.on = 'false'; card.setAttribute('aria-live', 'off');
    card.innerHTML = '<p class="effect-tag">Real data · 13 Dec 2026</p><p class="fx-d">Blocked: <span class="fx-dom"></span></p>' +
      '<p class="fx-v"></p><p class="fx-ci"></p><p class="fx-verdict"></p>';
    var hint = document.createElement('p');
    hint.className = 'flow-hint';
    hint.innerHTML = '<b>Hover or tap a source to block it.</b> Watch where the answer goes.';
    wrap.appendChild(card); wrap.appendChild(hint);
    var edge = function () { return Math.max(16, (window.innerWidth - 1320) / 2); };
    var flow = makeFlow(box, {
      leftPad: function (W, nar, lw) { return edge() + Math.max(nar ? 118 : 150, lw + 18); },
      rightPad: function (W, nar) { return edge() + (nar ? 96 : 130); },
      count: 1300, interactive: true, outY: [0.74, 0.9],
      onChange: function (k) {
        if (k == null) { card.dataset.on = 'false'; return; }
        var s = SOURCES[k];
        card.querySelector('.fx-dom').textContent = s.d;
        card.querySelector('.fx-v').textContent = fmt(s.eff) + ' pts';
        card.querySelector('.fx-ci').textContent = '[' + fmt(s.ci[0]) + ', ' + fmt(s.ci[1]) + '] · 95% interval';
        card.querySelector('.fx-verdict').textContent = moved(s)
          ? (s.eff < 0 ? 'Helps Insightly: blocking it hurts' : 'Hurts Insightly: blocking it helps')
          : (s.label === 'possible' ? 'Possible effect, not confirmed' : 'No effect beyond noise');
        card.querySelector('.fx-v').classList.toggle('fx-moved', moved(s));
        card.dataset.on = 'true';
      }
    });
    var userActive = false, idle = null;
    function touch() {
      userActive = true; card.setAttribute('aria-live', 'polite');
      clearTimeout(idle); idle = setTimeout(function () { userActive = false; card.setAttribute('aria-live', 'off'); }, 5000);
    }
    // Pasar el cursor o enfocar con el teclado bloquea la fuente; el clic (o el toque) la bloquea o la libera. Un
    // toque no cuenta como "enfocar", y el primer clic tras pasar el cursor no la libera.
    var armed = null, pointer = false;
    flow.labels.forEach(function (b, k) {
      b.addEventListener('pointerenter', function (e) { if (e.pointerType === 'mouse') { touch(); armed = k; flow.setBlocked(k); } });
      b.addEventListener('pointerdown', function () { pointer = true; });
      b.addEventListener('focus', function () { if (!pointer) { touch(); armed = k; flow.setBlocked(k); } pointer = false; });
      b.addEventListener('click', function () {
        touch(); pointer = false;
        if (armed === k && flow.blocked === k) { armed = null; return; }
        armed = null; flow.setBlocked(flow.blocked === k ? null : k);
      });
    });
    wrap.addEventListener('mouseleave', function () { if (userActive) flow.setBlocked(null); });
    return {
      demo: function () {
        if (reduce) return;
        var DEMO = [0, null, 1, null, 4, null], idx = 0;  // toolradar.com, bestcrmforconsultants.com y g2.com
        setInterval(function () { if (!userActive && flow.visible) { flow.setBlocked(DEMO[idx % DEMO.length]); idx++; } }, 2200);
      }
    };
  }

  /* "How it works": el panel sigue al paso que está a la mitad de la pantalla. */
  function story() {
    var box = document.getElementById('story-flow'), wrap = document.querySelector('.story');
    if (!box || !wrap) return;
    var flow = makeFlow(box, {
      leftPad: function (W, nar, lw) { return Math.max(nar ? 116 : 140, lw + 24); },
      rightPad: function (W, nar) { return nar ? 112 : 132; },
      count: 700, interactive: false
    });
    var label = document.getElementById('story-label'), value = document.getElementById('story-value');
    var STEPS = [{ b: null, l: 'Runs 1–200 · baseline', v: '30.5%' }, { b: 0, l: 'Arm: toolradar.com blocked', v: '2%' },
                 { b: 0, l: 'Effect of toolradar.com · [−35.4, −20.7]', v: '−28.5 pts' }];
    var steps = [].slice.call(wrap.querySelectorAll('.step'));
    if (!reduce) wrap.classList.add('story-live');
    function show(el) {
      steps.forEach(function (s) { s.classList.toggle('on', s === el); });
      var st = STEPS[+el.dataset.step]; flow.setBlocked(st.b); label.textContent = st.l; value.textContent = st.v;
    }
    show(steps[0]);
    if (!observe) return;
    var io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) show(e.target); }); },
      { rootMargin: '-45% 0px -45% 0px' });
    steps.forEach(function (s) { io.observe(s); });
  }

  /* Títulos letra por letra: se parten y se ocultan justo antes de animarlos; al terminar vuelven a su HTML. */
  function dither(el) {
    var original = el.innerHTML, nodes = [], tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    while (tw.nextNode()) nodes.push(tw.currentNode);
    nodes.forEach(function (tn) {
      var frag = document.createDocumentFragment();
      tn.textContent.split(/(\s+)/).forEach(function (tok) {
        if (!tok) return;
        if (/^\s+$/.test(tok)) { frag.appendChild(document.createTextNode(tok)); return; }
        var w = document.createElement('span'); w.className = 'w';
        Array.from(tok).forEach(function (ch) { var c = document.createElement('span'); c.className = 'c hide'; c.textContent = ch; w.appendChild(c); });
        frag.appendChild(w);
      });
      tn.parentNode.replaceChild(frag, tn);
    });
    el.querySelectorAll('.c').forEach(function (c) {
      var d = Math.random() * 520;
      setTimeout(function () { c.classList.remove('hide'); c.classList.add('blk'); }, d);
      setTimeout(function () { c.classList.remove('blk'); }, d + 140 + Math.random() * 320);
    });
    setTimeout(function () { el.innerHTML = original; }, 1100);
  }
  function startDither() {
    if (reduce || !observe) return;
    var io = new IntersectionObserver(function (es, ob) {
      es.forEach(function (e) { if (e.isIntersecting) { ob.unobserve(e.target); dither(e.target); } });
    }, { threshold: 0.5 });
    document.querySelectorAll('.dither').forEach(function (h) { io.observe(h); });
  }

  /* La pantalla de carga: el símbolo de Answershed (la casita y luego sus dos barras azules) y el nombre. */
  var HOUSE = 'M28 8 C30 6 34 6 36 8 L52 24 C54 26 56 30.5 56 33.5 L56 46 C56 49.5 53.5 52 50 52 L20 52 L11 58 C9.5 59 8 58.5 8 57 L8 33.5 C8 30.5 10 26 12 24 Z M20 22 L44 22 L44 48 L20 48 Z';
  function buildLoader() {
    var el = document.createElement('div'), name = document.querySelector('.site-name');
    el.id = 'loader'; el.className = 'loader'; el.setAttribute('aria-hidden', 'true');
    el.innerHTML = '<svg viewBox="0 0 64 64" width="96" height="96">' +
      '<path class="l-house" fill-rule="evenodd" fill="#111318" d="' + HOUSE + '"/>' +
      '<g class="l-bar"><polygon points="24 26 30 29 30 45 24 48" fill="#2f54eb"/><polygon points="27 27.5 30 29 30 45 27 46.5" fill="#1d38a8"/></g>' +
      '<g class="l-bar l-bar-2"><polygon points="40 48 34 45 34 29 40 26" fill="#2f54eb"/><polygon points="37 46.5 34 45 34 29 37 27.5" fill="#1d38a8"/></g>' +
      '</svg><p class="loader-name"></p>';
    el.querySelector('.loader-name').textContent = name ? name.textContent.trim() : '';
    return el;
  }
  function loader(then) {
    if (reduce || document.readyState === 'complete') { then(); return; }
    var el = null, shownAt = 0, done = false, showTimer, capTimer;
    function finish() {
      if (done) return;
      done = true; clearTimeout(showTimer); clearTimeout(capTimer);
      if (el) {
        el.classList.add('done'); root.classList.remove('is-loading');
        var gone = el; setTimeout(function () { if (gone.parentNode) gone.parentNode.removeChild(gone); }, 700);
      }
      then();
    }
    function show() {
      // Si ya cargó, o si no alcanza a verse completa antes del tope, no aparece.
      if (done || document.readyState === 'complete' || performance.now() > LOADER_MAX - LOADER_MIN) return;
      el = buildLoader(); document.body.appendChild(el); root.classList.add('is-loading'); shownAt = performance.now();
      requestAnimationFrame(function () { requestAnimationFrame(function () { el.classList.add('play'); }); });
    }
    showTimer = setTimeout(show, Math.max(0, LOADER_DELAY - performance.now()));
    capTimer = setTimeout(finish, Math.max(0, LOADER_MAX - performance.now()));
    window.addEventListener('load', function () {
      if (!el) { finish(); return; }
      setTimeout(finish, Math.max(0, shownAt + LOADER_MIN - performance.now()));
    }, { once: true });
  }

  /* El hero cabe en una pantalla: si al diagrama le tocarían menos de 260px, se muestra solo el texto (centrado) y el
     diagrama queda completo justo debajo. En celular (900px o menos) el diagrama siempre va debajo del texto. */
  function fitHero() {
    var hero = document.querySelector('.home-hero'), head = hero && hero.querySelector('.home-hero-head');
    if (!hero || !head) return;
    function fit() {
      if (window.innerWidth <= 900) { root.classList.remove('hero-stack'); return; }
      var pad = parseFloat(getComputedStyle(hero).paddingTop) || 0;
      var room = window.innerHeight - 76 - pad - head.offsetHeight - 22;
      root.classList.toggle('hero-stack', room < 260);
    }
    fit();
    window.addEventListener('resize', fit);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
  }

  var hero = null;
  try { fitHero(); } catch (e) { /* si falla, el hero queda como está */ }
  try { ridge(); } catch (e) { /* el fondo es decoración */ }
  try { hero = heroFlow(); } catch (e) { hero = null; }
  try { story(); } catch (e) { /* el panel es decoración */ }
  loader(function () {
    startDither();
    if (hero) hero.demo();
  });
})();
