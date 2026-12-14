# Copy final del sitio: ICP de la opción C con dos modelos (14-dic-2026)

Este documento junta en una sola lista de cambios:
- el copy del ICP de la opción C (`copy-sitio.md`, en esta carpeta);
- el texto público de dos modelos (`../2026-12-14-segundo-motor-design.md`, §6);
- las decisiones de André del 14-dic.

Sale en la rama `segundo-motor`, junto con el motor. Para las plantillas reemplaza el paso 3 de la Task 6 del plan `docs/superpowers/plans/2026-12-14-segundo-motor.md`. Ese paso usaba solo las líneas de §6 sobre el texto viejo.

Cómo leerlo:
- Cada archivo tiene una lista ordenada de cambios. Cada cambio da la ubicación (sección y línea actual), el texto actual exacto, el texto nuevo exacto y la razón.
- Los números de línea son los de la plantilla antes de cualquier cambio. Conviene aplicar los cambios de abajo hacia arriba, o buscar por el texto actual, que es único.
- El texto del sitio va en inglés; las notas, en español. Las variables de Jinja (`{{ product_name }}`, `~ product_name ~`) se quedan como están.

Regla de choque: cuando el texto del ICP y el de dos modelos chocan, el de dos modelos manda en qué modelos cubrimos y el del ICP en todo lo demás. El ejemplo de CRM, el reporte de muestra y el estudio público siguen diciendo Claude, porque sus datos son de Claude. La revisión gratis y los pilotos gratis corren en Claude, así que sus líneas nombran a Claude.

---

## 1. `app/web/templates/landing.html`

### L1. Meta description (línea 7)

Actual:
```html
{% block meta %}<meta name="description" content="Randomized experiments that show which of your sources change whether an AI recommends your brand, with placebo controls and an interval for every source.">{% endblock %}
```
Nuevo:
```html
{% block meta %}<meta name="description" content="Is G2 still worth it for AI answers? Test which sources change how often AI models recommend your brand, with placebo controls and a 95% interval for each.">{% endblock %}
```
Razón: es la descripción del ICP, pero dice "AI models" en vez de "Claude" porque el Experiment corre en los dos modelos (155 caracteres).

### L2. Hero, kicker (línea 16)

Actual:
```html
    <p class="label center">Source testing for AI recommendations</p>
```
Nuevo:
```html
    <p class="label center">For software brands Claude already recommends</p>
```
Razón: decisión 4 (kicker B). Dice la opción C a los 5 segundos.

### L3. Hero, lead (línea 19)

Actual:
```html
    <p class="lead">AI visibility tools tell you who got cited. We block each of your sources across more than a thousand runs, add placebo controls, and show which ones change whether the AI recommends you, with an interval you can defend to your CMO.</p>
```
Nuevo:
```html
    <p class="lead">We ask an AI model your buying question more than a thousand times and block each source you want to test in a random share of the runs. In our CRM test with Claude, blocking toolradar.com cut Insightly's recommendation rate from 30.5% to 2%. Insightly is not a client.</p>
```
Razón: es el lead del ICP, con el método y la prueba real. "We ask Claude" pasa a "We ask an AI model", porque el método es el mismo en los dos modelos. El dato sigue atado a Claude ("with Claude").

### L4. Hero, línea nueva bajo los botones (después de la línea 20)

Actual:
```html
    <div class="ctas"><a class="btn btn-primary" href="#waitlist">Reserve an experiment</a><a class="btn" href="/methodology">Read the methodology</a></div>
  </div>
```
Nuevo:
```html
    <div class="ctas"><a class="btn btn-primary" href="#waitlist">Reserve an experiment</a><a class="btn" href="/methodology">Read the methodology</a></div>
    <p class="hint">Not sure it recommends you? Before you pay, a free baseline check shows how often it does and which sites it reads.</p>
  </div>
```
Razón: decisión 4. Con el kicker B, la línea queda solo con esta frase. El "it" se refiere a Claude, que nombran el kicker y el final del lead. Los botones no cambian. El espacio arriba de la línea se ajusta en `style.css` (cambio CSS1).

### L5. The problem, H2 (línea 28)

Actual:
```html
    <h2 id="pains-title" class="dither">Sound familiar?</h2>
```
Nuevo:
```html
    <h2 id="pains-title" class="dither">Everyone has a theory about what the AI reads.</h2>
```
Razón: ICP. "Sound familiar?" no pasa la prueba de intercambio.

### L6. The problem, las cuatro tarjetas (líneas 30–37)

Actual:
```html
      <article class="box"><h3>Your AI visibility score moved eight points. Real, or the model being random?</h3>
        <p>Every result comes with a 95% interval and placebo runs, so you can tell an effect from noise.</p></article>
      <article class="box"><h3>Does G2 still matter? Did that press placement change anything?</h3>
        <p>We block each source in a random share of runs and measure how often the AI recommends you without it.</p></article>
      <article class="box"><h3>The AI keeps naming a competitor.</h3>
        <p>See which of your sources carry your recommendation share and which carry nothing, so the next dollar goes where it counts.</p></article>
      <article class="box"><h3>An agency pilot, a green dashboard, and nothing to show your boss.</h3>
        <p>Test whether a placement moves the answer before you renew the budget.</p></article>
```
Nuevo:
```html
      <article class="box"><h3>You pay for G2 because you heard AI reads it.</h3>
        <p>The free baseline check shows whether Claude reads G2 for your buying question. If it does, an experiment measures how your rate changes without G2.</p></article>
      <article class="box"><h3>You tried press, Reddit and a new directory in one month. Which one counted?</h3>
        <p>For the sources Claude reads, we block each one in a separate random share of runs. Each gets its own effect and 95% interval, even if they all went live the same month.</p></article>
      <article class="box"><h3>Two tools gave the same prompt two different scores.</h3>
        <p>AI answers change from run to run. We report every effect with a 95% interval, next to placebo blocks that show how much the rate moves by chance.</p></article>
      <article class="box"><h3>An agency is pitching AEO work.</h3>
        <p>Before you sign, find out which sources your rate depends on today. After the work, the Re-test shows whether the new sources carry weight in the answer.</p></article>
```
Razón: las cuatro tarjetas del ICP. En la cuarta, "in Claude's answer" pasa a "in the answer", porque el Re-test corre en los dos modelos.

### L7. How it works, H2 (línea 45)

Actual:
```html
    <h2 id="how-title" class="dither">One question. Over 1,000 runs. One source <em>missing</em> at a time.</h2>
```
Nuevo:
```html
    <h2 id="how-title" class="dither">Your buying question, asked over 1,000 times, with one source <em>missing</em> at a time.</h2>
```
Razón: ICP. Quita el tic de tres fragmentos seguidos. El `<em>` sigue en "missing".

### L8. How it works, paso 01 (línea 53)

Actual:
```html
          <p>With web search on, the AI reads a handful of sites, then answers, and we record how often it recommends you. In our CRM test, Claude read review sites, comparison blogs and vendor guides, and recommended Insightly in 30.5% of 200 runs.</p></li>
```
Nuevo:
```html
          <p>With web search on, Claude reads a set of pages and then answers. We record whether it recommends you. In our CRM test, almost every page it read was a “best CRM” list, several of them on software vendors' own blogs. The same ten lists came up in 196 of 200 runs, and Claude recommended Insightly in 61 of those 200 baseline runs (30.5%).</p></li>
```
Razón: ICP, con datos verificados. Habla del ejemplo de CRM, que es de Claude, así que se queda "Claude". Las comillas de "best CRM" van tipográficas, como en el resto de la página.

### L9. How it works, paso 02 (línea 55)

Actual:
```html
          <p>In some runs Claude can't read toolradar.com. In others we block placebo sites that should change nothing, which tells us what noise looks like.</p></li>
```
Nuevo:
```html
          <p>In a random share of runs, Claude's web search can't return toolradar.com. We use the search tool's own blocked-domains filter and check every run for leaks. Other runs block placebo sites that Claude didn't read in the baseline, so their results show what noise looks like.</p></li>
```
Razón: ICP. Explica el mecanismo y precisa los placebos: saasprobe.com salió una vez fuera de la línea base.

### L10. How it works, paso 03 (línea 57)

Actual:
```html
          <p>Without toolradar.com, Insightly dropped from 30.5% to 2%. That 28.5-point gap, with its interval, is how much of Insightly's recommendation rests on toolradar.com.</p></li>
```
Nuevo:
```html
          <p>With toolradar.com blocked, Claude recommended Insightly in 2% of runs instead of 30.5%. That 28.5-point drop (95% interval: 20.7 to 35.4) is how much of Insightly's recommendation rested on toolradar.com that day.</p></li>
```
Razón: ICP. Da el efecto como medición, con su intervalo y su fecha.

### L11. Sample report, tercer KPI (línea 96)

Actual:
```html
        <div><b>toolradar.com</b>largest effect</div>
```
Nuevo:
```html
        <div><b>0 of 1,920</b>runs retrieved a blocked page</div>
```
Razón: ICP. Prueba que el bloqueo sí quita la fuente. Lo verifiqué hoy contra `data/replay/demo.jsonl`: 1,920 corridas y 0 con un dominio bloqueado o un subdominio suyo, ni en `results` ni en `cited`. El KPI "2 of 10" no cambia.

### L12. Compare, nota de nuestra fila en la tabla (línea 132)

Actual:
```html
          <tr class="home-us"><th scope="row">{{ product_name }}<span class="cell-note">today tests Claude</span></th>
```
Nuevo:
```html
          <tr class="home-us"><th scope="row">{{ product_name }}<span class="cell-note">tests 2 AI models</span></th>
```
Razón: §6, dos modelos. El resto de la sección Compare no cambia (ICP).

### L13. Pricing, lead (línea 150)

Actual:
```html
    <p class="section-lead">Early-access pricing, in US dollars. One experiment is one buying question, on one AI model, on one date. We test one engine today and have no published case studies yet, which is why prices are low. If prices go up, we'll post the new ones here 30 days before they take effect.</p>
```
Nuevo:
```html
    <p class="section-lead">Early-access pricing, in US dollars. One experiment is one buying question on one date. A Pilot tests one AI model. An Experiment and a Re-test run on both models we test, with separate results for each. We have no published case studies yet, which is why prices are low. If prices go up, we'll post the new ones here 30 days before they take effect.</p>
```
Razón: §6, precios con la opción B.

### L14. Pricing, revisión gratis (línea 152)

Actual:
```html
      <p><strong>Free baseline check.</strong> We run your question 60 times and tell you how often the AI recommends you, with its interval, and which sites it reads. If your rate is too low to test, or the AI doesn't read the sources you care about, we tell you not to buy. One question per company, for up to 5 companies a week.</p>
```
Nuevo:
```html
      <p><strong>Free baseline check.</strong> We run your question on Claude 60 times, set up like an experiment's baseline. Within 3 business days, we email you how often Claude recommended you, with its interval, the sites it read, and whether an experiment is worth it. Experiments are for brands Claude already recommends. If your rate is too low to test, or Claude doesn't read the sources you care about, we tell you not to buy. The check and its list of sites are yours either way. One question per company, for up to 5 companies a week.</p>
```
Razón: el texto del ICP con la decisión 3 (plazo, correo y contenido) y "on Claude", porque la revisión corre en Claude (§6).

### L15. Pricing, pilotos gratis (línea 153)

Actual:
```html
      <p><strong>10 founding pilots, free.</strong> The first 10 companies we accept get a Pilot at no cost. In return, we publish the result as a case study, and you approve the text before it goes out.</p>
```
Nuevo:
```html
      <p><strong>10 founding pilots, free.</strong> Of the companies Claude already recommends, the first 10 we accept get a free Pilot on Claude. In return, we publish the result as a case study, and you approve the text before it goes out.</p>
```
Razón: decisión 2. Los pilotos gratis son solo para marcas que Claude ya recomienda y corren en Claude (§6). La condición va al principio de la frase para que no quede como inciso.

### L15b. Pricing, tarjeta Pilot (línea 157, solo la primera oración)

Actual (fragmento único dentro de la línea):
```
Free for our first 10 companies, in exchange for a case study.
```
Nuevo:
```
Of the companies Claude already recommends, the first 10 we accept get it free on Claude, in exchange for a case study.
```
Razón: decisión 2. La tarjeta tiene que decir lo mismo que el bloque gratis (L15) y los términos (T2). El resto de la tarjeta no cambia.

### L16. Pricing, tarjeta Experiment + Re-test (línea 163)

Actual:
```html
        <p>Everything in Experiment, plus a second experiment on the same question within 6 months, after you act. It tests whether the new source carries weight in the answer, on the model live that day. $490 now and $300 when the re-test runs: two experiments for $790 instead of $980.</p>
```
Nuevo:
```html
        <p>Everything in Experiment, plus a second experiment on the same question within 6 months, after you act. It tests whether the new source carries weight in the answer, on the models live that day. $490 now and $300 when the re-test runs: two experiments for $790 instead of $980.</p>
```
Razón: dos modelos. El Re-test corre en los dos, así que "model" pasa a plural. Es la única palabra que cambia.

### L17. Pricing, línea nueva bajo la garantía (después de la línea 166)

Actual:
```html
    <p class="promise">We measure. We never promise that an AI will recommend you.</p>
```
Nuevo:
```html
    <p class="hint">The experiment in our sample report passed all three checks.</p>
    <p class="promise">We measure. We never promise that an AI will recommend you.</p>
```
Razón: ICP. La línea va justo después de `.pguarantee` y la garantía no cambia. Está verificada: los placebos dieron p de Fisher de 0.434, 0.361 y 0.361, hubo 0 fugas y terminaron 1,920 de 1,920 corridas.

### L18. Pricing, nota del modelo (línea 169)

Actual:
```html
    <p class="hint">Model tested today: Claude Haiku 5.5 through the API, with web search.</p>
```
Nuevo:
```html
    <p class="hint">Models tested today: Claude Haiku 5.5 and a second model from another AI developer, both through their APIs with web search. Each report names the model it tested.</p>
```
Razón: §6, dos modelos.

### L19. FAQ, de 6 a 8 preguntas (líneas 178–183, todo el bloque)

Actual:
```html
      <details><summary>Isn't GEO snake oil?</summary><p>A lot of advice in this space is untested. Our method is public: randomized blocking, placebo controls, a fixed sample and intervals. <a href="/methodology">Read the methodology</a> and judge it yourself.</p></details>
      <details><summary>Which AI do you test?</summary><p>Today, Claude Haiku 5.5 through the API with web search. Answers in consumer apps can differ.</p></details>
      <details><summary>What if the AI never recommends us?</summary><p>Then there is nothing to remove yet, and an experiment would show zero everywhere. We check your baseline before you pay.</p></details>
      <details><summary>How many runs is enough?</summary><p>About 1,920 for an Experiment with 10 sources and 1,220 for a Pilot with 3: 200 baseline runs, 20 without search, and 100 for each source and for each of 7 control arms (placebos and the dose curve). That gives each source's effect a 95% interval of about ±12 points or narrower.</p></details>
      <details><summary>What if the AI doesn't read G2, or the site I pay for?</summary><p>Then blocking it changes little or nothing, and we tell you that from the baseline check, before you pay. An experiment is for the sites the AI does read: it shows which of them carry your recommendation. In our CRM test, Claude never read g2.com or capterra.com, and blocking them changed nothing.</p></details>
      <details><summary>Do you sell placements or content?</summary><p>No. We measure.</p></details>
```
Nuevo:
```html
      <details><summary>Isn't GEO snake oil?</summary><p>A lot of advice in this space is untested. Our method is public: randomized blocking, placebo controls, a fixed sample and intervals. In our sample report, blocking placebo sites moved Insightly's rate by 5.5 points or less, and blocking toolradar.com moved it by 28.5. <a href="/methodology">Read the methodology</a> and judge it yourself.</p></details>
      <details><summary>Which AI do you test?</summary><p>Two models today, through their APIs with web search: Claude Haiku 5.5 and a second model from another AI developer. Each report names the model it tested. Each model runs the full experiment and gets its own results. They search the web with different tools, so a site that moves one can leave the other unchanged. Answers in consumer apps can differ.</p></details>
      <details><summary>What if Claude doesn't recommend us yet?</summary><p>An experiment measures how your rate changes when the model can't read each source. With no rate yet, there's little to measure, so we won't sell you one. Your free baseline check still shows which sites Claude reads for your buying question.</p></details>
      <details><summary>How many runs is enough?</summary><p>About 1,920 per model for an Experiment with 10 sources and 1,220 for a Pilot with 3: 200 baseline runs, 20 without search, and 100 for each source and for each of 7 control arms (placebos and the dose curve). That gives each source's effect a 95% interval of about ±12 points or narrower.</p></details>
      <details><summary>Can you tell whether G2, or our latest press coverage, changes Claude's answer?</summary><p>Only if Claude reads it for your buying question, and the free baseline check shows that before you pay. If it does, we block it in a random share of runs and measure how your rate changes without it, with a 95% interval. A small effect can be real and still not show. In our CRM test, Claude didn't read g2.com or capterra.com in any of 200 baseline runs. That was one question on one date, so your category may look different.</p></details>
      <details><summary>If Claude doesn't read G2, should we drop it?</summary><p>That depends on more than Claude. We measure whether G2 changes how often the models we test recommend you for your buying question. Buyers may still read your G2 profile on their own, and we don't measure that.</p></details>
      <details><summary>How is this different from the AEO audits and dashboards we've seen?</summary><p>Audits and dashboards report what shows up in AI answers, such as mentions and citations. We change one thing, whether the model can read a source, and measure what happens to your rate. Placebo blocks show the noise, and every run comes as a CSV so you can recount the rates yourself.</p></details>
      <details><summary>Do you sell placements or content?</summary><p>No. We measure.</p></details>
```
Razones, pregunta por pregunta:
- 1. ICP: contesta con un dato propio.
- 2. §6, dos modelos. Gana sobre el texto del ICP.
- 3. ICP (opción C). "when Claude can't read" pasa a "when the model can't read", porque el experimento corre en los dos.
- 4. Opción B de precios: el Experiment corre completo en los dos modelos, así que la cifra va "per model". El Pilot prueba un modelo, así que 1,220 sigue siendo el total. Las cuentas salen de `data/replay/demo.json`: 200 + 20 + 10 × 100 + 7 × 100 = 1,920 y 200 + 20 + 3 × 100 + 7 × 100 = 1,220.
- 5. ICP. Se queda "Claude's answer": habla de lo que muestra la revisión gratis, que corre en Claude.
- 6. ICP. "how often Claude recommends you" pasa a "how often the models we test recommend you".
- 7. ICP. "whether Claude can read" pasa a "whether the model can read".
- 8. Sin cambio.

### L20. Waitlist, H2 (línea 190)

Actual:
```html
    <h2 id="waitlist-title" class="dither">Know what moves AI answers before you spend.</h2>
```
Nuevo:
```html
    <h2 id="waitlist-title" class="dither">Know which sources move your recommendation before you spend.</h2>
```
Razón: es el H2 de la sección del ICP. La tabla de cambios del ICP trae otra versión ("which source carries…"); manda el texto de la sección.

### L21. Waitlist, microcopy (línea 213)

Actual:
```html
    <p class="join-fine">No payment now. We'll email you when we open.</p>
```
Nuevo:
```html
    <p class="join-fine">No payment now. When we open, we'll email you to set up your free baseline check. We run up to 5 a week.</p>
```
Razón: ICP. Dice que el primer paso es la revisión gratis. El plazo de 3 días hábiles ya aparece en Pricing y en la confirmación.

---

## 2. `app/web/static/style.css` (opcional, para la línea L4)

### CSS1. Espacio de la línea nueva del hero (después de la línea 693)

Actual:
```css
.ctas { display: flex; flex-wrap: wrap; justify-content: center; gap: 14px; margin-top: 28px; }
```
Nuevo:
```css
.ctas { display: flex; flex-wrap: wrap; justify-content: center; gap: 14px; margin-top: 28px; }
/* La línea de la revisión gratis bajo los botones del hero: .hint trae solo 6px de margen arriba */
.home-hero-head .hint { margin-top: 14px; }
```
Razón: es un pendiente del ICP. `.hint` trae 6px de margen y bajo los botones queda pegada. El centrado ya lo da `.home-hero-head`.

---

## 3. `app/web/templates/why.html`

### W1. Comentario de la cabecera (líneas 4–5)

Actual:
```
    Dos líneas del copy van corregidas (spec §5.5): la respuesta sobre G2 ("Being cited and changing the answer can
    differ") y la fila de la tabla ("…actually change the AI's answer?"). Los datos de los competidores salen de sus
```
Nuevo:
```
    Desde el 14 dic el copy sigue el ICP de la opción C con el texto de dos modelos
    (docs/superpowers/specs/2026-12-14-copy-icp/copy-final.md). Los datos de los competidores salen de sus
```
Razón: el comentario describía dos frases que ya no están.

### W2. Tabla de preguntas, fila 4 (línea 31)

Actual:
```
  ("Does G2, or that press placement, actually change the AI's answer?", "A source experiment", product_name, true),
```
Nuevo:
```
  ("Does G2, or that press coverage, actually change the AI's answer?", "A source experiment", product_name, true),
```
Razón: ICP. "Placement" se puede leer como comprar colocaciones.

### W3. Lista `faq`, de 5 a 6 tuplas (líneas 44–50, todo el bloque)

Actual:
```
{% set faq = [
  ("Does G2 affect AI recommendations?", "It depends on your category and the AI. Being cited and changing the answer can differ. The only way to know for your brand is to test it."),
  ("How do I measure whether PR changes AI answers?", "Block the outlets that covered you in a random share of runs and compare how often you're recommended with and without them. That's what an " ~ product_name ~ " experiment does."),
  ("Is " ~ product_name ~ " a Profound or Peec alternative?", "For daily tracking, no. Use them. For deciding which sources deserve budget, yes, and you can use both."),
  ("Which AI do you test?", "Today, Claude Haiku 5.5 through the API with web search. Results in consumer apps can differ."),
  ("How is this different from a citation report?", "A citation report counts which sites appear in answers. We remove a site and measure whether the answer changes."),
] %}
```
Nuevo:
```
{% set faq = [
  ("Does G2 affect AI recommendations?", "It depends on the question and the AI. In our CRM test, Claude didn't read g2.com in any of 200 baseline runs, and blocking it didn't change Insightly's rate beyond noise. In another category, G2 could carry real weight. The free baseline check shows whether Claude reads G2 for your buying question, and an experiment shows whether it changes the answer."),
  ("How do I measure whether PR changes AI answers?", "First check whether Claude reads the outlets that covered you when buyers ask your question. If it does, block them in a random share of runs and compare how often you're recommended with and without them. That's what an " ~ product_name ~ " experiment does."),
  ("Why does AI recommend a competitor with fewer reviews?", "We can't say for your category without looking. In our CRM test, almost every page Claude read was a “best CRM” list, and the same ten lists came up in 196 of 200 baseline runs. The free baseline check shows which sites Claude reads for your buying question. An experiment's report also shows how blocking each tested source changes your competitors' rates."),
  ("Is " ~ product_name ~ " a Profound or Peec alternative?", "For daily tracking, no. Use them. For deciding which sources deserve budget, yes, and you can use both."),
  ("Which AI do you test?", "Two models today, through their APIs with web search: Claude Haiku 5.5 and a second model from another AI developer. Each report names the model it tested. Each model runs the full experiment and gets its own results. They search the web with different tools, so a site that moves one can leave the other unchanged. Answers in consumer apps can differ."),
  ("How is this different from a citation report?", "A citation report counts which sites appear in answers. We remove a site and measure whether the answer changes."),
] %}
```
Razones:
- G2, PR y la pregunta de rivales: ICP.
- "Which AI do you test?": §6, igual que en la portada.
- Profound/Peec y el reporte de citas: sin cambio.
- Las comillas de "best CRM" van tipográficas (“ ”) porque el texto está dentro de una cadena de Jinja entre comillas dobles.
- La primera tupla sigue abierta por omisión (`loop.first`).

### W4. Hero, lead (línea 55)

Actual:
```html
  <p class="lead">AI visibility tools answer different questions. Some track how often AI mentions you. Some audit where you stand. We test which of your sources changes the recommendation. Here's how to tell which one you need, including when it isn't us.</p>
```
Nuevo:
```html
  <p class="lead">AI visibility tools answer different questions. Some track how often AI mentions you. Some audit where you stand. We test whether a specific source, like G2 or last quarter's press coverage, changes how often an AI model recommends you. Here's how to tell which one you need, including when it isn't us.</p>
```
Razón: el ejemplo concreto es del ICP. "how often Claude recommends you" pasa a "how often an AI model recommends you" (dos modelos).

### W5. Why it pays, puntos 2 y 3 (líneas 71–78)

Actual:
```html
      <div>
        <h3>Your budget is spread across sources you can't rank.</h3>
        <p>Review profiles, press, comparison articles and communities all cost money or time. Knowing that one source carries most of your recommendation and another carries none tells you where the next dollar goes.</p>
      </div>
      <div>
        <h3>A site can be cited everywhere and change nothing.</h3>
        <p>Citation counts show which sites appear next to your name. They can't show what happens when a site is gone. A test can.</p>
      </div>
```
Nuevo:
```html
      <div>
        <h3>The advice on G2 points both ways.</h3>
        <p>You've heard that review sites feed AI answers, and you've heard that G2 barely shows up. In our CRM test, Claude didn't read g2.com, capterra.com or reddit.com in any of 200 baseline runs. Another category could look different. The free baseline check shows what Claude reads for yours before you pay.</p>
      </div>
      <div>
        <h3>A site can show up in every run and still not move your rate.</h3>
        <p>Claude read nethunt.com and workspace369.com in all 200 baseline runs, so a report of pages read would put both at the top. When we blocked either one, Insightly's rate stayed within noise.</p>
      </div>
```
Razón: ICP, con el H3 corregido por el verificador ("your rate"). Lo verifiqué hoy contra la línea base de `demo.jsonl`:
- g2.com, capterra.com y reddit.com aparecen en 0 de 200 corridas;
- nethunt.com y workspace369.com, en 200 de 200.

### W6. Pie de la gráfica (línea 102)

Actual (fragmento único dentro de la línea):
```
The placebo blocks 16 sites that never appeared, so it shows ordinary run-to-run noise.
```
Nuevo:
```
The placebo blocks 16 sites that didn't appear in the baseline, so it shows ordinary run-to-run noise.
```
Razón: ICP. saasprobe.com, de P16, salió una vez fuera de la línea base. El resto del `figcaption` no cambia.

### W7. Use {{ product_name }} when (líneas 134–141)

Actual:
```html
        <dt>You're about to renew review-site or PR budget.</dt>
        <dd>Test whether G2, Capterra or last quarter's press coverage changes how often the AI recommends you, then decide.</dd>
        <dt>Your dashboard says G2 is your top-cited source.</dt>
        <dd>Being cited a lot and moving the answer are different things. We block the source in a random share of runs and measure the gap.</dd>
        <dt>Your visibility score jumped and your boss wants to know why.</dt>
        <dd>Every effect comes with a 95% interval and placebo controls, so you can tell a real change from the model being random.</dd>
        <dt>An agency is pitching placements.</dt>
        <dd>Test the outlets they already got you before you sign for more.</dd>
```
Nuevo:
```html
        <dt>Claude already recommends you for your buying question.</dt>
        <dd>Then there's a rate to measure, and the free baseline check confirms it before you pay. We block up to 10 of the sites Claude reads, each in its own share of runs, and measure how your rate changes without each one.</dd>
        <dt>You're about to renew review-site or PR budget.</dt>
        <dd>Check whether Claude reads G2, Capterra or last quarter's coverage for your buying question at all. Then test the ones it does.</dd>
        <dt>An agency or consultant is pitching AEO or GEO work.</dt>
        <dd>Before you sign, find out which sites your rate depends on today. After their work, the Re-test measures again.</dd>
        <dt>You made a change and want to know if it worked.</dt>
        <dd>If Claude reads the new page or coverage, an experiment measures how your rate changes without it today. If you plan more changes, the Re-test measures again within six months.</dd>
```
Razón: ICP. La opción C va primero y siguen los tres momentos del ICP. Se queda "Claude" porque la condición y la selección de sitios salen de la revisión gratis, que corre en Claude.

### W8. Pick something else when, puntos 2 y 3 (líneas 149–152)

Actual:
```html
        <dt>You need ChatGPT, Gemini and Google AI Mode covered today.</dt>
        <dd>We test Claude today. Monitoring tools cover 2 to 11 engines.</dd>
        <dt>AI never mentions you yet.</dt>
        <dd>An experiment would show zero everywhere. Start with an audit or with content. We check your baseline before you pay.</dd>
```
Nuevo:
```html
        <dt>You need many AI assistants covered today.</dt>
        <dd>We test two AI models through their APIs. Monitoring tools cover many more.</dd>
        <dt>Claude doesn't recommend you yet.</dt>
        <dd>With no rate yet, an experiment has little to measure, so we won't sell you one. Your free baseline check still shows which sites Claude reads for your question, and an audit can show where you stand across your category.</dd>
```
Razón: el punto de los motores es el texto de §6. Quita un producto de otra empresa y la cifra "2 to 11", que contradecía a compare.html. El punto de "Claude doesn't recommend you yet" es del ICP (opción C).

### W9. Track with one, paso 2 (línea 177)

Actual:
```html
    <li><h3>Test</h3><p>Pick up to 10 of those sites. We block each one in a random share of runs and measure how your recommendation rate changes.</p></li>
```
Nuevo:
```html
    <li><h3>Test</h3><p>Start with the free baseline check. If Claude recommends you, pick up to 10 sites from your tracking tool's list or from the check. We block each one in a random share of runs and measure how your recommendation rate changes.</p></li>
```
Razón: ICP. Pone el camino de la opción C dentro del flujo, solo con texto.

### W10. Cierre, lead (línea 196)

Actual:
```html
  <p class="section-lead">One question, an interval for every source. 3 sources for $190, or 10 for $490.</p>
```
Nuevo:
```html
  <p class="section-lead">Start with a free baseline check of your buying question. Then test up to 3 sources for $190, or up to 10 for $490.</p>
```
Razón: ICP. La revisión gratis va como primer paso. No hay botón nuevo (opción B).

---

## 4. `app/web/templates/compare.html`

### C1. Matriz, motores cubiertos (línea 41)

Actual:
```
     ["#1|Claude", "#11|Enterprise", "#3 of 10|26 on Ent.", "#11", "#2", "#6", "#11|Starter", "#8|Core", "#5–11",
```
Nuevo:
```
     ["#2|via API", "#11|Enterprise", "#3 of 10|26 on Ent.", "#11", "#2", "#6", "#11|Starter", "#8|Core", "#5–11",
```
Razón: §6, dos modelos.

### C2. Matriz, "Free plan or free trial" (línea 47)

Actual:
```
    ("Free plan or free trial", "", ["n", "n", "n", "y", "n", "p|free checker", "y", "y|7 days", "n", "n", "n"]),
```
Nuevo:
```
    ("Free plan or free trial", "", ["p|free baseline check", "n", "n", "y", "n", "p|free checker", "y", "y|7 days", "n", "n", "n"]),
```
Razón: es el arreglo grave del verificador del ICP. Nuestra celda decía ✕ ("Not offered on public pages") aunque ofrecemos una revisión gratis. Va como ◐ con nota, igual que AthenaHQ con su "free checker".

### C3. Tabla lado a lado, nota de nuestra fila (línea 129)

Actual:
```html
          <th scope="row">{{ product_name }}<span class="cell-note">source testing · today: Claude</span></th>
```
Nuevo:
```html
          <th scope="row">{{ product_name }}<span class="cell-note">source testing · 2 AI models</span></th>
```
Razón: §6, dos modelos.

### C4. Caja "Pick {{ product_name }} if you need" (líneas 173–175)

Actual:
```html
        <li>One payment per decision. You can use both.</li>
      </ul>
    </div>
```
Nuevo:
```html
        <li>One payment per decision. You can use both.</li>
      </ul>
      <p class="hint">Experiments are for brands Claude already recommends for their buying question. A free baseline check tells you whether it does.</p>
    </div>
```
Razón: es un pendiente del ICP, la condición de la opción C. Va como línea aparte bajo la lista, porque como viñeta no se lee bien después de "if you need". El botón no cambia (opción B).

---

## 5. `app/web/templates/terms.html`

### T1. What the service measures (línea 7)

Actual:
```html
  <p>{{ product_name }} runs experiments on Claude Haiku 5.5 through the API with web search. For each source you give us, it measures how Claude's recommendation rate for your brand changes when that source is blocked.</p>
```
Nuevo:
```html
  <p>{{ product_name }} runs experiments on AI models through their APIs with web search: today, Claude Haiku 5.5 and a second model from another AI developer. Each report names the model it tested. For each source you give us, it measures how that model's recommendation rate for your brand changes when the source is blocked.</p>
```
Razón: §6, apertura de los términos.

### T2. Payments, pilotos (línea 19)

Actual:
```html
    <li>Founding pilots: the first 10 companies we accept get a Pilot free, one per company, and we ask for no payment details. In return, we publish the result as a case study, and the company approves the text before it goes out.</li>
```
Nuevo:
```html
    <li>Founding pilots: of the companies Claude already recommends, the first 10 we accept get a free Pilot on Claude, one per company, and we ask for no payment details. In return, we publish the result as a case study, and the company approves the text before it goes out.</li>
```
Razón: decisión 2. Solo marcas que Claude ya recomienda; el piloto corre en Claude (§6). Misma estructura que L15.

### T3. Payments, revisión gratis (línea 20)

Actual:
```html
    <li>Free baseline check: one question per company, for up to 5 companies a week. It is a measurement, not an offer to buy.</li>
```
Nuevo:
```html
    <li>Free baseline check: one question per company, for up to 5 companies a week. It runs on Claude. Within 3 business days of the confirmed question, we email you the recommendation rate with its interval, the sites Claude reads and whether an experiment is worth it. It is a measurement, not an offer to buy. Experiments are for brands Claude already recommends.</li>
```
Razón: la decisión 3 (plazo, correo y contenido), el pendiente del ICP ("Experiments are for brands Claude already recommends") y "It runs on Claude" de §6.

### T4. No affiliation (línea 30)

Actual:
```html
  <p>Not affiliated with or endorsed by Anthropic. Claude is a product of Anthropic, and we only measure it.</p>
```
Nuevo:
```html
  <p>Not affiliated with or endorsed by Anthropic or any other AI developer. Claude is a product of Anthropic. We only measure the models we test.</p>
```
Razón: §6, el cierre de los términos con la misma frase del pie.

---

## 6. `app/web/templates/methodology.html`

Regla de §6 y del plan: donde se describe el método, "Claude" pasa a "the model". Donde una frase da un resultado medido con Claude (la prueba y la validación del 13-dic) o habla del estudio público, se queda "Claude".

### M1. Apertura (línea 8)

Actual:
```html
  <p>An experiment asks Claude one buying question many times with web search, and records which brands it recommends and which pages it retrieves. It then repeats the question while blocking one source at a time and compares the recommendation rate with the baseline.</p>
```
Nuevo:
```html
  <p>An experiment asks an AI model one buying question many times with web search, and records which brands it recommends and which pages it retrieves. It then repeats the question while blocking one source at a time and compares the recommendation rate with the baseline. When an experiment covers two models, each runs the full design on its own and gets its own results. We never average across models.</p>
```
Razón: §6, apertura de la metodología.

### M2. Tabla de brazos, SB (línea 21)

Actual:
```html
        <tr><th scope="row">SB</th><td>The search tool is off, so Claude answers from memory.</td><td class="num">{{ n_sb }}</td></tr>
```
Nuevo:
```html
        <tr><th scope="row">SB</th><td>The search tool is off, so the model answers from memory.</td><td class="num">{{ n_sb }}</td></tr>
```
Razón: describe el método, así que va "the model".

### M3. Tabla de brazos, curva de dosis (línea 23)

Actual:
```html
        <tr><th scope="row">D2, D4, D8, D16</th><td>The 2, 4, 8 and 16 domains Claude retrieved in the most B0 runs.
```
Nuevo:
```html
        <tr><th scope="row">D2, D4, D8, D16</th><td>The 2, 4, 8 and 16 domains the model retrieved in the most B0 runs.
```
Razón: describe el método. El resto de la línea no cambia. La fila SRC (línea 22) sigue diciendo "Claude" porque habla del estudio público.

### M4. Por qué la línea base bloquea example.com (línea 29)

Actual:
```html
  <p>Why the baseline blocks example.com: in a test on 13 December 2026, sending a block list changed Claude's answers even when nothing on the list was retrieved. Claude mentioned the brand we were testing in 3 of 40 answers with no block list and in 20 of 40 when the list held only example.com. So every arm with web search sends a block list, and the arms differ only in what the list holds.</p>
```
Nuevo:
```html
  <p>Why the baseline blocks example.com: in a test with Claude on 13 December 2026, sending a block list changed its answers even when nothing on the list was retrieved. Claude mentioned the brand we were testing in 3 of 40 answers with no block list and in 20 of 40 when the list held only example.com. So every arm with web search sends a block list, and the arms differ only in what the list holds. We do this for every model we test.</p>
```
Razón: §6 ("in a test with Claude…" y la regla de que vale "for every model we test"). La última oración conserva el orden lógico del texto actual (el hallazgo lleva a mandar la lista en todos los brazos) y pone lo de los modelos en una oración aparte.

### M5. Qué cuenta como "retrieved" (línea 31, más una línea nueva después)

Actual:
```html
  <p>How often Claude retrieved a domain is the number of successful B0 runs with a search result from it, its subdomains included. Domains retrieved in the same number of runs are taken in alphabetical order, so in the public study a domain that was not tested may have been retrieved as often as one that was.</p>
```
Nuevo:
```html
  <p>How often the model retrieved a domain is the number of successful B0 runs with a search result from it, its subdomains included. Domains retrieved in the same number of runs are taken in alphabetical order, so in the public study a domain that was not tested may have been retrieved as often as one that was.</p>
  <p>Retrieved means every page the model's search returned or opened, cited or not. Models read different numbers of pages per answer, so retrieval counts are not comparable across models.</p>
```
Razón: describe el método. La línea nueva es la del plan del segundo motor (Task 6). Sale de la decisión de la spec §1: "leído en B0" cuenta las fuentes de la búsqueda, no solo las citadas. La línea 32 (estudio público) no cambia.

### M6. Placebos (línea 37, solo la primera oración)

Actual (fragmento único):
```
A placebo arm blocks domains that Claude did not retrieve for this question, so blocking them should change nothing.
```
Nuevo:
```
A placebo arm blocks domains that the model did not retrieve in the baseline, so blocking them should change nothing.
```
Razón: el pendiente del ICP ("in the baseline": saasprobe.com salió una vez en otro brazo) y "the model" (método). El resto del párrafo no cambia.

### M7. Statistics, tasas (línea 43)

Actual:
```html
    <li><strong>Rates</strong> are the share of runs in which Claude recommended a brand, with Wilson 95% intervals.</li>
```
Nuevo:
```html
    <li><strong>Rates</strong> are the share of runs in which the model recommended a brand, with Wilson 95% intervals.</li>
```
Razón: describe el método.

### M8. Quality checks, línea nueva de enlaces (después de la línea 71)

Actual:
```html
    <li>an alert when more than 5% of the answers were cut off by the length limit.</li>
  </ul>
</section>
```
Nuevo:
```html
    <li>an alert when more than 5% of the answers were cut off by the length limit.</li>
  </ul>
  <p>Sources in a report link to the page the model read.</p>
</section>
```
Razón: §6, línea nueva. La puse en Quality checks porque sirve para revisar un reporte. No cambio el umbral de la alerta de fugas (ver "No cambia").

### M9. Limits, modelos medidos (línea 77)

Actual:
```html
    <li>We measure Claude Haiku 5.5 through the API with web search. We do not measure the Claude apps or other AI assistants, and a result for one model says little about another.</li>
```
Nuevo:
```html
    <li>We measure AI models through their APIs with web search: Claude Haiku 5.5 and a second model from another AI developer, named in each report. We do not measure consumer AI apps, and a result for one model says little about another.</li>
```
Razón: §6, Limits.

### M10. Limits, la lista de bloqueo cambia las tasas (línea 87)

Actual:
```html
    <li>Rates describe Claude with a block list. Every arm with web search sends one, so effects compare like with like, but the list itself changes the answers: in our validation on 13 December 2026, answers recommended 7.3 brands on average when the list blocked only example.com and 5.3 with no list, and the brand we tested appeared in 61 of 200 answers against 6 of 200. Read a report's rates against its baseline, not as how often Claude recommends a brand by default.</li>
```
Nuevo:
```html
    <li>Rates describe the model with a block list. Every arm with web search sends one, so effects compare like with like, but the list itself changes the answers: in our validation with Claude on 13 December 2026, answers recommended 7.3 brands on average when the list blocked only example.com and 5.3 with no list, and the brand we tested appeared in 61 of 200 answers against 6 of 200. Read a report's rates against its baseline, not as how often the model recommends a brand by default.</li>
```
Razón: el método dice "the model" y la validación queda como "with Claude" (regla del plan).

### M11. How blocking works (líneas 94–95)

Actual:
```html
  <p>We block a domain by giving the search tool the domain and its <code>www.</code> variant. The tool's documentation says a domain also covers its subdomains.</p>
  <p>A source given as a path, for example <code>g2.com/categories/crm</code>, is sent to the search tool as a path. A dedicated test is still verifying that the tool honors paths.
```
Nuevo:
```html
  <p>We block a domain by giving the model's own search tool the domain in a block list. For Claude we also send its <code>www.</code> variant, and Claude's search tool documentation says a domain also covers its subdomains. In the experiment in our sample report (Claude, 13 December 2026), none of its 1,920 runs retrieved a blocked page.</p>
  <p>A source given as a path, for example <code>g2.com/categories/crm</code>, is sent to Claude's search tool as a path. The second model we test blocks whole domains only, so for it a source must be a domain. A dedicated test is still verifying that Claude's tool honors paths.
```
Razones:
- La línea de la validación es el opcional del ICP. La verifiqué hoy contra `demo.jsonl`: 0 fugas en 1,920 corridas, contando dominios y subdominios, en `results` y en `cited`. Nombra el experimento del reporte de muestra y no "our validation": el 13 de diciembre hubo dos corridas 200/100 (la del método viejo falló), y M10 usa "our validation" para cifras de las dos.
- Lo del `www.` y los subdominios queda atado a Claude. La spec deja a quien construya decidir si se manda `www.` al segundo modelo, y su documentación de subdominios no está verificada.
- La frase de las rutas sigue lo que hace el admin con el segundo modelo: rechaza las rutas ("This model blocks whole domains only.").
- El resto de la línea 95, desde "Meanwhile, every report measures leaks…", no cambia.

---

## 7. `app/web/templates/base.html`

### B1. Pie (línea 38)

Actual:
```html
    <p class="affiliation muted">Not affiliated with or endorsed by Anthropic.</p>
```
Nuevo:
```html
    <p class="affiliation muted">Not affiliated with or endorsed by Anthropic or any other AI developer.</p>
```
Razón: §6, el pie. Aparece en todas las páginas, también en el reporte.

---

## 8. `app/web/templates/_disclaimers.html`

### D1. Aviso del modelo, condicional (línea 4)

Lo hace la Task 5 del plan; aplicar aquí solo si la Task 5 todavía no cambió este archivo (si `disclaimer_model` ya está en _disclaimers.html y study.py, saltar).

Actual:
```html
    <li>Measures Claude Haiku 5.5 through the API with web search. It does not measure the Claude apps or other AI assistants.</li>
```
Nuevo:
```html
    {% if disclaimer_model %}<li>Measures {{ disclaimer_model }} through the API with web search. It does not measure consumer AI apps, and a result for one model says little about another.</li>{% else %}<li>Measures Claude Haiku 5.5 and a second model from another AI developer through their APIs with web search. It does not measure consumer AI apps, and a result for one model says little about another.</li>{% endif %}
```
Razón: §6, avisos. La versión con nombre es para el reporte y el estudio; la que no nombra al segundo modelo, para la metodología y los términos.
- El reporte pasará `disclaimer_model` en su propia tarea. Mientras no lo haga, muestra la versión sin nombre, que también es correcta.
- El estudio lo pasa con el cambio S1.
- La versión con nombre no nombra a la empresa. El reporte puede decir el nombre del modelo, pero nunca la empresa (spec §5).

---

## 9. `app/web/study.py`

### S1. El estudio pasa su modelo al aviso (líneas 22–33)

Lo hace la Task 5 del plan; aplicar aquí solo si la Task 5 todavía no cambió este archivo (si `disclaimer_model` ya está en _disclaimers.html y study.py, saltar).

Actual:
```python
study_router = APIRouter()

BIN_PTS = 10  # el ancho de cada barra del histograma, en puntos porcentuales
```
Nuevo:
```python
study_router = APIRouter()

STUDY_MODEL = "Claude Haiku 5.5"  # el estudio público corre solo en Claude; su aviso nombra ese modelo
BIN_PTS = 10  # el ancho de cada barra del histograma, en puntos porcentuales
```
Actual:
```python
    return render(request, "study.html", study_view(await store_of(request).public_reports()))
```
Nuevo:
```python
    return render(request, "study.html", {**study_view(await store_of(request).public_reports()),
                                          "disclaimer_model": STUDY_MODEL})
```
Razón: los datos del estudio son de Claude, así que su aviso lo nombra. El valor se agrega en la ruta y no dentro de `study_view`. Así la página sin estudio también lo recibe y las pruebas que comparan el diccionario de `study_view` no cambian.

---

## 10. `app/web/templates/waitlist_done.html`

### WD1. Confirmación de la lista (línea 7)

Actual:
```html
  <p>Thanks. We will use your email only to contact you about this product.</p>
```
Nuevo:
```html
  <p>Thanks. We will use your email only to contact you about this product.</p>
  <p>When we open, we'll email you to confirm your buying question and run your free baseline check. Its results arrive within 3 business days of confirming your question.</p>
```
Razón: es un pendiente del ICP, con la decisión 3 (el plazo). El formulario no pide la pregunta de compra, así que la confirmación dice cómo la pediremos. Los 3 días cuentan desde la pregunta confirmada, como en T3; contados desde la apertura no se cumplirían pasadas las primeras 5 empresas de la semana.

---

## 11. `scripts/seed_feedback.py`

### F1. Primera idea sembrada (línea 23)

Actual:
```python
    ("Test ChatGPT too", "Run the same experiment on OpenAI's model.", "in_progress"),
```
Nuevo:
```python
    ("Test a second AI model", "Run the same experiment on a second model from another AI developer.", "in_progress"),
```
Razón: el tablero público no puede nombrar al segundo modelo ni a su empresa.

Paso obligatorio al desplegar, antes de volver a correr la siembra: en /admin/feedback, editar la idea existente 'Test ChatGPT too' y poner el título 'Test a second AI model' y la descripción 'Run the same experiment on a second model from another AI developer.' (conserva sus votos y su estado in_progress). Luego comprobar que /feedback no contiene 'chatgpt', 'openai' ni 'gpt-'. Si se corre la siembra antes de editar, aparece la idea duplicada y hay que borrar la vieja. (Con F2, la siembra ya hace este renombre sola.)

Al desplegar el motor: el sitio ya dice que hoy prueba dos modelos, así que en /admin/feedback la idea "Test a second AI model" pasa a Shipped. En una base nueva, sembrar con `--shipped "Test a second AI model"`.

---

## Decisiones aplicadas

1. **ICP de la opción C adaptado a dos modelos, en esta rama.**
   - Entra todo el copy del ICP: meta de la portada, hero, tarjetas del problema, How it works, KPI del reporte, bloque gratis, línea bajo la garantía, FAQ de 8, waitlist, y en why el lead, Why it pays, la tabla, Use when, Pick something else, Track step 2, la FAQ de 6, el pie de la gráfica y el cierre.
   - Las líneas de §6 reemplazan a las del ICP en estos lugares: nota de la tabla (L12), lead de precios (L13), nota bajo precios (L18), "Which AI do you test?" (L19, W3), motores de why (W8), pie (B1), apertura y cierre de términos (T1, T4), metodología (M1–M11) y compare (C1, C3). Los avisos (D1, S1) son de la Task 5 del plan.
   - Donde el ICP describía el producto pagado solo con "Claude", el texto pasó a "the model", "an AI model" o "the models we test": meta (L1), lead del hero (L3), tarjeta 4 (L6), Re-test (L16), FAQ 3, 6 y 7 (L19), lead de why (W4).
   - El ejemplo de CRM, el reporte de muestra y el estudio siguen con Claude.
2. **Los 10 pilotos gratis son solo para marcas que Claude ya recomienda.** Lo dicen la portada (L15 y la tarjeta Pilot, L15b) y los términos (T2), y los tres aclaran que el piloto gratis corre en Claude.
3. **La revisión gratis llega en 3 días hábiles, por correo, con la tasa y su intervalo, los sitios que lee Claude y si conviene un experimento.** Está en el bloque gratis de la portada (L14) y en los términos (T3), que cuentan los 3 días desde la pregunta confirmada. La confirmación de la lista solo da el plazo, contado igual (WD1). La microcopia del formulario (L21) no lo repite.
4. **Kicker B: "For software brands Claude already recommends".** Entra en L2, y la línea bajo los botones queda solo con "Not sure it recommends you? Before you pay, a free baseline check shows how often it does and which sites it reads." (L4). El H1, el subtítulo y el botón "Reserve an experiment" no cambian.

Pendientes del ICP que también entran:
- `waitlist_done.html` (WD1);
- "did not retrieve in the baseline" en la metodología (M6);
- la línea de 0 fugas en 1,920 corridas, verificada (M11);
- la condición de la opción C en compare (C4);
- "Experiments are for brands Claude already recommends" en los términos (T3);
- el arreglo grave del verificador en la celda "Free plan or free trial" (C2).

## No cambia

- **Portada.** No cambian:
  - el título, el H1 y el subtítulo;
  - los botones, el formulario y su texto de consentimiento;
  - el flujo animado;
  - la historia "Runs 1–200 · baseline 30.5%";
  - el encabezado del reporte de muestra ("Model tested: Claude Haiku 5.5 · …");
  - los KPI "30.5%" y "2 of 10", las barras, los placebos y el pie de la figura;
  - las dos cajas de Compare y su lead;
  - las tres tarjetas de precio (salvo "models" en el Re-test y la primera oración del Pilot, L15b) y la garantía de método, que no se toca aunque su umbral (a lo más una fuga por brazo) no coincide con la alerta de la metodología (más de 2 %);
  - "We measure. We never promise…" y "We aren't taking payments yet…".
- **Why.** No cambian:
  - el título y la meta description (no entra la versión corta opcional);
  - el H1;
  - el punto del 94 % de Forrester;
  - el punto "A number survives the budget meeting";
  - la gráfica y sus datos;
  - los siete bloques "vs each alternative";
  - Track pasos 1 y 3;
  - las FAQ de Profound/Peec y del reporte de citas;
  - el H2 y los botones del cierre, y "No payment now.".
- **Compare.** No cambian el título, la meta, el H1, los leads, las demás filas de la matriz, la gráfica de costos, las demás filas de la tabla, la caja de monitoreo ni los botones.
- **Términos.** No cambian las secciones de mediciones, lo que no vendemos, la garantía, el crédito del Pilot, el Re-test, la entrega en 5 días ni el aviso de precios. "Your experiment data" sí cambia (T5).
- **Privacidad.** Solo cambia "Experiment data" y la fecha (P1).
- **Metodología.** No cambian:
  - la tabla de brazos, salvo SB y la curva de dosis; las filas SRC y "In the public study…" siguen con Claude;
  - las etiquetas y el resto de la estadística;
  - las frases de potencia;
  - "Answers change over time";
  - el umbral de la alerta de fugas (2 %).
- **Estudio (`study.html`) y su texto.** Siguen con Claude. Solo cambia el aviso, por S1 (Task 5).
- **Imagen Open Graph y `og:description` de `base.html`.** No llevan el kicker viejo ni nombran modelos. Se quedan.
- **Otras ideas del tablero.** Las 7 restantes no cambian.
- **Otras tareas.** `report.html`, el admin, el código del motor (`app/*.py`) y el README los cambian otras tareas.

## Cambios de la segunda revisión

### M12. Brazos y corridas (línea 13)

Actual:
```html
With 10 sources an experiment has {{ '{:,}'.format(runs_client) }} runs. The public study, which has no customer sources, has {{ '{:,}'.format(runs_study) }}.
```
Nuevo:
```html
With 10 sources an experiment has {{ '{:,}'.format(runs_client) }} runs on each model it covers. The public study, which has no customer sources and runs on Claude, has {{ '{:,}'.format(runs_study) }}.
```
Razón: con la opción B el Experiment corre completo en cada modelo, como dicen M1 y la FAQ 4 ("per model").

### T5. Your experiment data (`terms.html`, línea 27)

Actual: "To run an experiment we send your question and the list of sites to block to the AI provider."
Nuevo: "To run an experiment we send your question and the list of sites to block to the developer of each AI model we run it on."

### P1. Experiment data (`privacy.html`, líneas 31 y 47)

Actual: "…to the AI provider that answers it, because the experiment cannot run otherwise." y "Last updated: 13 December 2026."
Nuevo: "…to the developer of each AI model that runs it, because the experiment cannot run otherwise." y "Last updated: 14 December 2026."
Razón de T5 y P1: un Experiment y un Re-test corren en los dos modelos, así que los datos van a dos desarrolladores. Si se publica otro día, la fecha de P1 pasa a la de publicación.

### R1. Aviso del reporte (`app/web/report.py`)

`report_page` pasa `disclaimer_model` ("Claude Haiku 5.5", el mismo nombre del encabezado de `report.html`). Sin eso, cada `/r/<token>`, también los del estudio, mostraba el aviso de dos modelos aunque mide uno. Cuando la tarea del reporte use el modelo del experimento, el nombre sale de `exp["model"]`.

### F2. Renombre en la siembra (`scripts/seed_feedback.py`)

Antes de insertar, la siembra renombra la idea "Test ChatGPT too" a "Test a second AI model", con la descripción nueva, y conserva sus votos y su estado. No lo hace si la idea nueva ya existe. Con esto el paso manual de F1 ya no es obligatorio, pero sigue sirviendo si se edita antes.

### CSS1

Aplicado.

## Pruebas que hay que actualizar (referencia para quien aplique)

Fallan con el texto nuevo; hay que cambiar las cadenas viejas por las nuevas de este documento:
- `tests/test_web_public.py`:
  - `NOTICES` (36): la versión sin nombre de D1 (la cambia la Task 5);
  - `LANDING_TEXTS` (47, 48, 53, 54);
  - los pilotos de los términos (243): "Founding pilots: the first 10 companies we accept get a Pilot free" pasa al texto de T2;
  - las corridas de la FAQ 4 (1341): "About 1,920 per model for an Experiment with 10 sources and 1,220 for a Pilot with 3";
  - la meta description (143);
  - "Model tested today" (168);
  - "What if the AI doesn't read G2…" (239);
  - el formulario (285);
  - "Claude apps" (309);
  - "in a test on 13 December" (387);
  - "Claude retrieved" (408–411);
  - las frases de why (1165, 1166, 1171);
  - "Rates describe Claude…" (1311–1315);
  - `test_landing_shows_the_real_validation` (1323–1334).
- `NOT_AFFILIATED` en `tests/test_web_public.py:70`, `tests/test_study.py:53`, `tests/test_deploy.py:28` y `tests/test_web_report.py:188`.
- `tests/test_web_report.py:33`: el aviso del reporte, que ahora nombra Claude Haiku 5.5 (R1).
- `tests/test_scripts.py`:
  - 755: `SEEDED_IDEAS`;
  - 797: "in_progress: Test a second AI model".
- `tests/test_store.py:268,301` y `tests/test_web_feedback.py:334,338` usan "Test ChatGPT too" solo como título de prueba. No hace falta cambiarlas, pero conviene hacerlo para que el repo no lo repita.

## Puntos de criterio

- Meta de la portada (L1): "how often Claude recommends" pasó a "how often AI models recommend", por la regla de cobertura. La pregunta de G2 se queda aunque el kicker ya no la repita, porque es lo que se busca.
- Lead del hero (L3): "We ask an AI model… In our CRM test with Claude…". El "it" de la línea bajo los botones (L4, texto fijo por la decisión 4) se refiere a Claude, que es el último modelo que se nombra.
- La FAQ 5 de la portada se queda con "changes Claude's answer?", porque habla de lo que muestra la revisión gratis en Claude. La FAQ 3, la 6 y la 7 sí pasaron a "the model" o "the models we test".
- Re-test (L16): "model" pasó a "models".
- C2: la celda gratis va como "p|free baseline check". El ICP no traía el texto final de ese arreglo.
- C4: la condición de la opción C va como `<p class="hint">` bajo la lista y no como viñeta.
- M5: la línea de "retrieved" sale del plan del segundo motor. M8: la línea de enlaces va en Quality checks.
- M11: lo del `www.`, los subdominios y las rutas queda atado a Claude, y el segundo modelo exige dominios enteros.
- WD1: el plazo va como "Its results arrive within 3 business days of confirming your question.", contado desde la pregunta confirmada, como en T3 y en la entrega de reportes.
- Comillas tipográficas en "best CRM" (L8, W3).

## Arreglos de la revisión

1. FAQ 4, corridas por Experiment (grave): **aplicado.** Con la opción B el Experiment corre completo en los dos modelos, así que "About 1,920" ya no es el total; pasa a "per model". Las cuentas (1,920 y 1,220) las revisé contra `data/replay/demo.json`. Se agregó la prueba `tests/test_web_public.py:1341` a la lista (la cadena está en `test_landing_shows_the_real_validation`, no en `LANDING_TEXTS`).
2. Idea vieja "Test ChatGPT too" en el tablero en vivo (grave): **aplicado.** La siembra busca por título y nunca cambia una idea existente; el admin sí puede editar título y descripción (`POST /admin/feedback/{id}/edit`, que solo cambia esas dos columnas). F1 ahora trae el paso obligatorio al desplegar.
3. Tarjeta Pilot sin la condición de la decisión 2 (menor): **aplicado** como L15b, con la misma estructura que L15 y T2 ("Of the companies Claude already recommends, the first 10 we accept…") en vez del texto sugerido, que repetía la doble subordinada del hallazgo 7. Se ajustaron "No cambia" y la decisión 2.
4. D1 y S1 duplican la Task 5 del plan (menor): **aplicado.** El plan (Task 5) ya modifica `_disclaimers.html` y `study.py` con `disclaimer_model`. D1 y S1 llevan la nota de saltar si la Task 5 ya corrió, y salieron de la lista de la decisión 1.
5. FAQ 4, falta la unidad "per model" (menor): **aplicado**; es el mismo arreglo del hallazgo 1, con el mismo texto.
6. WD1, el plazo de 3 días sin punto de partida (menor): **aplicado.** Ahora cuenta desde la pregunta confirmada, como T3.
7. L15 y T2, dos subordinadas sobre "companies" (menor): **aplicado** con el texto sugerido.
8. M4, orden lógico y cola de la última oración (menor): **aplicado** con el texto sugerido. Conserva lo que pide §6 ("for every model we test") en una oración aparte, y la cadena de `tests/test_web_public.py:390` ("sends a block list, and the arms differ only in what the list holds.") vuelve a coincidir.

---

# Publicado antes del motor (14-dic-2026, decisión de André)

André pidió que el copy saliera en el sitio antes que el motor de OpenAI. Para que el sitio no dijera algo falso, las líneas que daban por hecho el segundo modelo cambiaron a "Claude hoy, el segundo pronto" (commit "Sitio: Claude hoy y el segundo modelo pronto"). **Cuando salga el motor, se regresan a la versión de dos modelos** de este documento:

| Archivo | Va hoy | Vuelve a |
|---|---|---|
| landing.html, why.html | FAQ "Which AI do you test?": "Claude Haiku 5.5 today, through the API with web search. A second model from another AI developer is coming soon. Each model will run the full experiment and get its own results, and each report names the model it tested. …" | "Two models today, … Each model runs the full experiment and gets its own results. …" |
| landing.html | Nota de la tabla: "today tests Claude" | "tests 2 AI models" |
| landing.html | Precios: "…run on every model we test, with separate results for each: Claude today, and a second model from another AI developer soon." | "…run on both models we test, with separate results for each." |
| landing.html | Nota bajo los precios: "Model tested today: Claude Haiku 5.5, through the API with web search. A second model from another AI developer is coming soon. …" | "Models tested today: Claude Haiku 5.5 and a second model from another AI developer, both through their APIs with web search. …" |
| why.html | dd: "We test Claude today and are adding a second AI model. Monitoring tools cover many more." | "We test two AI models through their APIs. Monitoring tools cover many more." |
| compare.html | "#1\|Claude today" y "source testing · today: Claude" | "#2\|via API" y "source testing · 2 AI models" |
| terms.html | "today, Claude Haiku 5.5, and soon a second model from another AI developer." | "today, Claude Haiku 5.5 and a second model from another AI developer." |
| methodology.html | Límites: "…Claude Haiku 5.5 today, and soon a second model from another AI developer. Each report names the model it tested." y "The second model we are adding blocks whole domains only, so for it a source will have to be a domain." | "…Claude Haiku 5.5 and a second model from another AI developer, named in each report." y "The second model we test blocks whole domains only, so for it a source must be a domain." |
| _disclaimers.html | Versión sin `disclaimer_model`: "Measures Claude Haiku 5.5 through the API with web search. …" | "Measures Claude Haiku 5.5 and a second model from another AI developer through their APIs with web search. …" |

Las pruebas de `tests/test_web_public.py` que fijan estas líneas también se regresan.
