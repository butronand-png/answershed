# Copy del sitio con el ICP de la opción C (14-dic-2026)

Decisiones de André del 14-dic: opción C (se cobra solo a marcas que Claude ya recomienda; las invisibles reciben solo su revisión gratis) y opción B (el botón principal sigue siendo "Reserve an experiment"; la revisión gratis va como texto, sin formulario nuevo). El mapa público por categoría queda como idea y no aparece en el sitio. Ver `investigacion-distribucion/10_icp_y_casos_de_uso.md`.

Cómo se hizo: tres borradores desde ángulos distintos (la duda del canal, la prueba primero, para quién es), dos jueces (datos y reglas; claridad y señales de IA), una síntesis y un verificador adversarial. Se aplicaron los 3 arreglos graves y los 11 menores del verificador; abajo está la lista.

Sitio en inglés; notas en español. [SIN CAMBIO] = el texto queda igual al que está en vivo.

---

# landing.html · copy final (base: duda-del-canal, con injertos de prueba-primero y para-quien)

Orden de la plantilla. [SIN CAMBIO] = el texto queda idéntico al que está en vivo.

Cambios de estructura (todos chicos, ninguna sección nueva ni quitada):
1. Una línea `<p class="hint">` bajo los botones del hero.
2. El tercer KPI del reporte cambia de contenido; la caja es la misma.
3. Una línea `<p class="hint">` justo debajo de la garantía, en Pricing.
4. La FAQ pasa de 6 a 8 `<details>`.

El botón ("Reserve an experiment") y el formulario (correo y empresa) no cambian (opción B).

---

## Meta

- **Title:** `{{ product_name }} · See which sources move AI recommendations about your brand` [SIN CAMBIO]
- **Description:** Is G2 still worth it for AI answers? Test which sources change how often Claude recommends your brand, with placebo controls and a 95% interval for each.

Nota: la descripción repite la pregunta del kicker (lo que el comprador busca) y dice "Claude", que es lo que medimos hoy. Tiene 153 caracteres.

---

## Hero

**Kicker (`p.label.center`):** Is G2 still worth it for AI answers?

**H1:** See which sources move AI recommendations about your brand. [SIN CAMBIO]

**Subtítulo (`.hero-sub`):** Put your budget where the answer comes from. [SIN CAMBIO]

**Lead (`.lead`):** We ask Claude your buying question more than a thousand times and block each source you want to test in a random share of the runs. In our CRM test, blocking toolradar.com cut Insightly's recommendation rate from 30.5% to 2%. Insightly is not a client.

**Botones:** Reserve an experiment · Read the methodology [SIN CAMBIO]

**Línea nueva bajo los botones (`<p class="hint">` después de `.ctas`, sin botón):** Experiments are for brands Claude already recommends. Not sure it recommends you? Before you pay, a free baseline check shows how often it does and which sites it reads.

**Flujo animado (`#hero-flow`, tarjeta y pista de landing.js):** [SIN CAMBIO]

Nota: el hero sigue el modelo de acción humana: el malestar va en el kicker (la duda del canal, en palabras del comprador), la visión en el H1 y el subtítulo de André, que no cambian, y el camino en el lead y el botón. Respecto del borrador ganador, saqué del lead el dato "Claude didn't read g2.com in any of 200 baseline runs". Junto al kicker se leía como un juicio sobre G2 sacado de una sola pregunta (juez de datos), y era la primera de muchas repeticiones del dato de G2 (juez de claridad). El lead ahora da el método y la prueba más fuerte: 30.5 % contra 2 % sin toolradar.com, con "(not a client)" junto a Insightly para que no parezca el caso de un cliente. La línea bajo los botones dice la opción C desde el hero y rescata a quien no sabe si sale. Corrige el "so" del borrador, que unía dos cosas que no se seguían. La revisión gratis queda como texto (opción B).

---

## The problem (`#pains`)

**Label:** The problem [SIN CAMBIO]

**H2:** Everyone has a theory about what the AI reads.

1. **You pay for G2 because you heard AI reads it.**
   The free baseline check shows whether Claude reads G2 for your buying question. If it does, an experiment measures how your rate changes without G2.

2. **You tried press, Reddit and a new directory in one month. Which one counted?**
   For the sources Claude reads, we block each one in a separate random share of runs. Each gets its own effect and 95% interval, even if they all went live the same month.

3. **Two tools gave the same prompt two different scores.**
   AI answers change from run to run. We report every effect with a 95% interval, next to placebo blocks that show how much the rate moves by chance.

4. **An agency is pitching AEO work.**
   Before you sign, find out which sources your rate depends on today. After the work, the Re-test shows whether the new sources carry weight in Claude's answer.

Nota: "Sound familiar?" no pasa la prueba de intercambio. El H2 nuevo refleja las creencias opuestas sin prueba que encontró la investigación. Las cuatro tarjetas parafrasean hallazgos verificados, sin atribuirlos: pagar G2 porque "alimenta a la IA", probar varios canales a la vez, dos herramientas con dos puntajes y la agencia que ofrece AEO. Cambios respecto del borrador ganador:
- La tarjeta 1 ya no dice "Whether it helps in AI answers depends on whether Claude reads G2". Exageraba, porque G2 puede influir por otras vías que no medimos. Ahora se limita a lo que medimos: si Claude lo lee para tu pregunta.
- La tarjeta 2 decía "one month" y "same week"; ahora las dos dicen mes.
- Salió "The AI names a competitor with fewer reviews": su texto contestaba otra cosa, y el caso de rivales está cubierto solo a medias. Entra "two tools, two scores", de prueba-primero.
- La tarjeta 4 junta el momento "agencia" y el Re-test sin prometer que el Re-test atribuye un cambio de tasa a la agencia.

---

## How it works (`#how`)

**Label:** How it works [SIN CAMBIO]

**H2:** Your buying question, asked over 1,000 times, with one source *missing* at a time. (El `<em>` sigue en "missing".)

**Panel de la historia (`#story-label` / `#story-value`):** Runs 1–200 · baseline / 30.5% [SIN CAMBIO]

**01 · Ask your buying question, many times.** [H3 SIN CAMBIO]
With web search on, Claude reads a set of pages and then answers. We record whether it recommends you. In our CRM test, almost every page it read was a "best CRM" list, several of them on software vendors' own blogs. The same ten lists came up in 196 of 200 runs, and Claude recommended Insightly in 61 of those 200 baseline runs (30.5%).

**02 · Block one source at random.** [H3 SIN CAMBIO]
In a random share of runs, Claude's web search can't return toolradar.com. We use the search tool's own blocked-domains filter and check every run for leaks. Other runs block placebo sites that Claude didn't read in the baseline, so their results show what noise looks like.

**03 · Measure the gap.** [H3 SIN CAMBIO]
With toolradar.com blocked, Claude recommended Insightly in 2% of runs instead of 30.5%. That 28.5-point drop (95% interval: 20.7 to 35.4) is how much of Insightly's recommendation rested on toolradar.com that day.

Nota: el H2 viejo eran tres fragmentos seguidos, un tic de IA; queda un solo fragmento. El paso 01 corrige la exageración "review sites, comparison blogs and vendor guides" con lo que dicen los datos: el 96 % de las páginas leídas en la línea base fueron listas "best/top" de CRM, varias en blogs de vendedores, y las mismas diez listas salieron juntas en 196 de 200 corridas. El paso 02 toma de duda-del-canal el mecanismo (el filtro de la propia búsqueda) y corrige "placebo sites it never read" por "didn't read in the baseline": saasprobe.com, que está en P16, salió una vez, en el brazo de capterra.com. El dato de 0 fugas pasa al KPI del reporte para no repetirlo. Del paso 03 quité la frase sobre g2.com, para bajar las repeticiones del dato de G2. Ahora dice el efecto como medición, con intervalo y "that day".

---

## Sample report (`#report`)

**Label:** Sample report [SIN CAMBIO]

**H2:** A number you can defend. [SIN CAMBIO]

**Lead:** For every source: how much your recommendation rate changes when it disappears, the 95% interval, and whether it beat the placebos. Plus every run as a CSV. [SIN CAMBIO]

**Encabezado de la figura:** "What's the best CRM for a small marketing agency?" · Model tested: Claude Haiku 5.5 · web search · 1,920 runs · 13 Dec 2026 [SIN CAMBIO]

**KPIs:**
- **30.5%** Insightly's rate with every source available [SIN CAMBIO]
- **2 of 10** sources moved it beyond noise [SIN CAMBIO]
- **0 of 1,920** runs retrieved a blocked page

**Eje, barras, placebos y pie de figura:** [SIN CAMBIO]

Nota: el KPI viejo ("toolradar.com · largest effect") repetía la primera barra. El nuevo es la prueba de que bloquear sí quita la fuente, que es lo primero que pregunta un escéptico. Además, cada reporte la trae (tasa de fugas por brazo), así que la muestra sigue representando lo que recibe el cliente. Así lo pidieron los dos jueces. Descarté el KPI de duda-del-canal ("0 of 200 baseline runs where Claude read g2.com…"): era un dato escogido a mano para este caso y otra repetición del dato de G2.

---

## Compare (`#compare`)

[SIN CAMBIO] Toda la sección: label, H2 "Most tools *watch* AI answers. We test what *changes* them.", lead, las dos cajas, "Swipe sideways to see prices →", la tabla y "From each company's public pricing page, December 2026. … · Full comparison →".

---

## Pricing (`#pricing`)

**Label:** Pricing [SIN CAMBIO]

**H2:** Pay per decision. [SIN CAMBIO]

**Lead:** Early-access pricing, in US dollars. One experiment is one buying question, on one AI model, on one date. We test one engine today and have no published case studies yet, which is why prices are low. If prices go up, we'll post the new ones here 30 days before they take effect. [SIN CAMBIO]

**`.pfree`, párrafo 1:** **Free baseline check.** We run your question 60 times, set up like an experiment's baseline. You get how often Claude recommended you, with its interval, and the sites it read. Experiments are for brands Claude already recommends. If your rate is too low to test, or Claude doesn't read the sources you care about, we tell you not to buy. The check and its list of sites are yours either way. One question per company, for up to 5 companies a week.

**`.pfree`, párrafo 2:** **10 founding pilots, free.** The first 10 companies we accept get a Pilot at no cost. In return, we publish the result as a case study, and you approve the text before it goes out. [SIN CAMBIO]

**Tarjetas Pilot $190 · Experiment $490 (Recommended) · Experiment + Re-test $790, con sus botones "Reserve an experiment":** [SIN CAMBIO]

**Garantía (`.pguarantee`):** [SIN CAMBIO]

**Línea nueva, justo debajo de la garantía (`<p class="hint">`):** The experiment in our sample report passed all three checks.

**Promesa:** We measure. We never promise that an AI will recommend you. [SIN CAMBIO]

**Notas:** We aren't taking payments yet. Join the waitlist and we'll contact you. / Model tested today: Claude Haiku 5.5 through the API, with web search. [SIN CAMBIO]

Nota: el bloque gratis dice "Claude" en vez de "the AI" (el juez de claridad marcó esa alternancia en el ganador). También dice la opción C y, de para-quien, que la revisión y su lista de sitios son del cliente aunque no compre. No toqué el texto de los 10 pilotos: cambiar quién califica es un cambio de oferta que André no ha decidido (ver pendientes). La línea bajo la garantía sale de prueba-primero sin p-values ni jerga, que el juez de claridad marcó, y dice "sample report" en vez de "13 December validation": ese día hubo otra corrida, con el método viejo, que no pasó. Verifiqué que esta pasa los tres chequeos: placebos con p de Fisher de 0.434, 0.361 y 0.361 (todos sobre 0.017), 0 fugas y 1,920 de 1,920 corridas terminadas.

---

## FAQ (`#faq`)

**Label:** FAQ [SIN CAMBIO]

**H2:** Questions before you reserve [SIN CAMBIO]

1. **Isn't GEO snake oil?** [pregunta SIN CAMBIO]
   A lot of advice in this space is untested. Our method is public: randomized blocking, placebo controls, a fixed sample and intervals. In our sample report, blocking placebo sites moved Insightly's rate by 5.5 points or less, and blocking toolradar.com moved it by 28.5. [Read the methodology](/methodology) and judge it yourself.

2. **Which AI do you test?** [pregunta SIN CAMBIO]
   Today, Claude Haiku 5.5 through the API, with web search. A result for one model says little about another, so we don't extend it to the Claude apps or to other AI assistants.

3. **What if Claude doesn't recommend us yet?**
   An experiment measures how your rate changes when Claude can't read each source. With no rate yet, there's little to measure, so we won't sell you one. Your free baseline check still shows which sites Claude reads for your buying question.

4. **How many runs is enough?** [SIN CAMBIO]
   About 1,920 for an Experiment with 10 sources and 1,220 for a Pilot with 3: 200 baseline runs, 20 without search, and 100 for each source and for each of 7 control arms (placebos and the dose curve). That gives each source's effect a 95% interval of about ±12 points or narrower.

5. **Can you tell whether G2, or our latest press coverage, changes Claude's answer?**
   Only if Claude reads it for your buying question, and the free baseline check shows that before you pay. If it does, we block it in a random share of runs and measure how your rate changes without it, with a 95% interval. A small effect can be real and still not show. In our CRM test, Claude didn't read g2.com or capterra.com in any of 200 baseline runs. That was one question on one date, so your category may look different.

6. **If Claude doesn't read G2, should we drop it?** (nueva)
   That depends on more than Claude. We measure whether G2 changes how often Claude recommends you for your buying question. Buyers may still read your G2 profile on their own, and we don't measure that.

7. **How is this different from the AEO audits and dashboards we've seen?** (nueva)
   Audits and dashboards report what shows up in AI answers, such as mentions and citations. We change one thing, whether Claude can read a source, and measure what happens to your rate. Placebo blocks show the noise, and every run comes as a CSV so you can recount the rates yourself.

8. **Do you sell placements or content?** [SIN CAMBIO]
   No. We measure.

Nota:
- FAQ 1 contesta "nadie puede medirlo" con un dato propio: ruido de 5.5 puntos o menos contra un efecto de 28.5.
- FAQ 2 usa la redacción de prueba-primero, que coincide con Limits de la metodología.
- FAQ 3 aplica la opción C y corrige "would show zero for every source", que los dos jueces marcaron: bloquear una fuente también puede subir una tasa.
- FAQ 5 junta la pregunta de G2 con la de prensa (graft del juez de claridad, para no pasar de 8). Cambia "changed nothing" por un límite honesto ("A small effect can be real and still not show", como en la metodología) y lleva el aviso de una pregunta y una fecha.
- FAQ 6 viene de duda-del-canal, sin la revelación con dos puntos, y equilibra el tono para no sonar contra G2.
- FAQ 7 viene de prueba-primero y contesta lo de "conceptos reempaquetados" sin ponerse a la defensiva.

---

## Waitlist (`#waitlist`)

**H2:** Know which sources move your recommendation before you spend.

**Formulario:** Email · Company (optional) · casilla de consentimiento (`{{ consent_text }}`) · "André Butrón (Mexico) will use your email only to contact you about this product. Read the privacy notice." · honeypot [SIN CAMBIO]

**Botón:** Reserve an experiment [SIN CAMBIO]

**`.join-fine`:** No payment now. When we open, we'll email you to set up your free baseline check. We run up to 5 a week.

Nota: el H2 es la promesa del ángulo y usa "source", la palabra de todo el sitio. Alternar con "channel" o "site" sería ciclar sinónimos. El microcopy dice que el primer paso es la revisión gratis, solo con texto, y también cómo pediremos la pregunta de compra (por correo), porque el formulario no cambia.

---

## Datos verificados hoy contra `data/replay/demo.jsonl`, `demo.json` y `app/stats.py`

- Insightly: 61 de 200 en B0 (30.5 %); 2 de 100 con toolradar.com bloqueado. Newcombe −28.5, de −35.4 a −20.7.
- g2.com, capterra.com y reddit.com: 0 apariciones en las 1,920 corridas (también en B0). Brazo g2.com: 38/100, +7.5 (−3.6 a 19.0); brazo capterra.com: 30/100.
- Placebos: tinrise.com 35/100, stackshare.io 36/100, P16 36/100. Efectos de +4.5 a +5.5 y Fisher p = 0.434, 0.361 y 0.361. saasprobe.com (P16) salió 1 vez, en SRC:capterra.com, idx 85.
- 0 fugas en 1,920 corridas (dominio o subdominio bloqueado en su brazo). Las 1,920 terminaron con end_turn y sin search_errors.
- En B0: 11.48 páginas por corrida en promedio (mediana 10). El 96.3 % de los títulos son listas "best/top" y el 99.6 % son listas o comparativas; la excepción son las páginas de precios de HubSpot, todas en la corrida idx 33. Las diez listas salieron juntas en 196 de 200 corridas, y siete de ellas en las 200. Varias están en blogs de vendedores (nethunt.com/blog, fluidcrm.io/blog, productive.io/blog, workspace369.com/blog, tasksession.com/blog).

## Revisión de señales de IA

- No hay "it's not X, it's Y", listas de negaciones ni rayas largas en el copy en inglés.
- Las preguntas del kicker, de la tarjeta 2 y de la línea bajo los botones son del lector y van seguidas de qué hacer. Ninguna etiqueta una afirmación nuestra.
- Hay a lo más una lista de tres por sección.
- Revisé las frases de más de 20 palabras. Las comas que quedan agregan un dato nuevo ("several of them on software vendors' own blogs"), no repiten.
- No aparecen nombres de otros motores ni de sus empresas, nombres clave viejos, el mapa público ni "A null result is a result".

---

# why.html · copy final (base: duda-del-canal, con injertos de prueba-primero y para-quien)

Orden de la plantilla. [SIN CAMBIO] = el texto queda idéntico al que está en vivo.

Cambios de estructura: ninguno de secciones. La lista `faq` pasa de 5 a 6 tuplas. "Use {{ product_name }} when" sigue con 4 `dt/dd`, pero cambian tres. En la lista `questions` cambia una palabra. En el `figcaption` de la gráfica cambia una frase.

---

## Meta

- **Title:** `{{ product_name }} vs Profound, Peec AI, Otterly and Semrush · When to use each` [SIN CAMBIO]
- **Description:** An honest guide to AI visibility tools. Use monitoring to track mentions, audits to find gaps, and {{ product_name }} to test which sources actually change an AI's recommendation. [SIN CAMBIO]

Nota: la descripción se queda. Tiene 171 caracteres y Google puede cortarla; hay una versión de 151 en el campo de meta, por si André quiere acortarla.

---

## Hero

**H1:** Pick the tool that *answers your question*. [SIN CAMBIO]

**Lead:** AI visibility tools answer different questions. Some track how often AI mentions you. Some audit where you stand. We test whether a specific source, like G2 or last quarter's press coverage, changes how often Claude recommends you. Here's how to tell which one you need, including when it isn't us.

**Botones:** Find your question ↓ · Read the methodology [SIN CAMBIO]

Nota: "We test which of your sources changes the recommendation" pasa a un ejemplo concreto (G2, prensa) y a "Claude", que es lo que medimos. Es el texto de duda-del-canal.

---

## Why it pays to know *which source carries the weight* [H2 SIN CAMBIO]

1. **Buyers ask AI before they ask you.** 94% of B2B buyers now use AI somewhere in their buying process. When the AI builds a shortlist, the sites it reads decide whether you're on it. *Forrester, survey of ~18,000 buyers, January 2026.* [SIN CAMBIO]

2. **The advice on G2 points both ways.**
   You've heard that review sites feed AI answers, and you've heard that G2 barely shows up. In our CRM test, Claude didn't read g2.com, capterra.com or reddit.com in any of 200 baseline runs. Another category could look different. The free baseline check shows what Claude reads for yours before you pay.

3. **A site can show up in every run and still not move your rate.**
   Claude read nethunt.com and workspace369.com in all 200 baseline runs, so a report of pages read would put both at the top. When we blocked either one, Insightly's rate stayed within noise.

4. **A number survives the budget meeting.** "Claude retrieved toolradar.com for every answer" invites the next question. "Without it, Claude recommended Insightly 28.5 points less often (95% interval: 20.7 to 35.4)" answers it. [SIN CAMBIO]

**Gráfica "What a result looks like":** etiqueta "Real data · 13 Dec 2026", leyenda y barras [SIN CAMBIO].

**Pie de la gráfica (`figcaption`):** Bar: change in how often Claude recommended Insightly when that site was blocked. Black line: the 95% interval. Blue: moved the rate beyond noise, after adjusting for testing 10 sources. Claude retrieved all five sites in each of the 200 baseline runs, and only two moved the rate. The placebo blocks 16 sites that didn't appear in the baseline, so it shows ordinary run-to-run noise. Insightly is not a client; we picked it to test the method.

Nota:
- El punto 2 cambia "Your budget is spread across sources you can't rank" (sin dato) por las creencias opuestas sobre G2, con el dato de 0 de 200. Le habla al lector ("You've heard…") en vez de atribuir a "some marketers". Cambié el "which is why" del borrador, que el juez de claridad marcó como cola, por una oración aparte.
- El punto 3 se apoya en nethunt.com y workspace369.com: leídos en 200 de 200 y dentro del ruido al bloquearlos (+7.5 y +5.5). Dice "a report of pages read" y no "citations", porque en citas nethunt.com sale solo en 31 de 200. El H3 cambia "change nothing" por "still not move the answer", porque los efectos medidos no son cero exacto. No repito "two moved the rate", que ya está en el pie.
- En el pie solo cambia "16 sites that never appeared" por "16 sites that didn't appear in the baseline": saasprobe.com, de P16, salió una vez fuera de la línea base.

---

## Start with your question (`#q`)

**H2:** Start with your question [SIN CAMBIO]

| If you're asking… | You need | Tools that do it |
|---|---|---|
| "How often does AI mention us, and is it going up?" | Daily monitoring | Peec AI, Otterly, Profound, Semrush, Ahrefs Brand Radar, Scrunch, AthenaHQ, Evertune | [SIN CAMBIO]
| "Where do we stand today, and what should we fix first?" | An audit | Citant, Avante Visibility | [SIN CAMBIO]
| "Will this change to our own pages bring more AI traffic?" | A/B testing on your site | SearchPilot | [SIN CAMBIO]
| "Does G2, or that press coverage, actually change the AI's answer?" | A source experiment | {{ product_name }} (fila resaltada, `ours = true`) |

Nota: solo cambia "press placement" por "press coverage". "Placement" se puede leer como comprar colocaciones; los jueces lo marcaron en esta misma página y el sitio lo quita en todos lados.

---

## When we're the right call, and when we aren't [H2 SIN CAMBIO]

### Use {{ product_name }} when [SIN CAMBIO]

- **Claude already recommends you for your buying question.** (nuevo, va primero)
  Then there's a rate to measure, and the free baseline check confirms it before you pay. We block up to 10 of the sites Claude reads, each in its own share of runs, and measure how your rate changes without each one.
- **You're about to renew review-site or PR budget.** [dt SIN CAMBIO]
  Check whether Claude reads G2, Capterra or last quarter's coverage for your buying question at all. Then test the ones it does.
- **An agency or consultant is pitching AEO or GEO work.** (antes: "An agency is pitching placements.")
  Before you sign, find out which sites your rate depends on today. After their work, the Re-test measures again.
- **You made a change and want to know if it worked.** (nuevo)
  If Claude reads the new page or coverage, an experiment measures how your rate changes without it today. If you plan more changes, the Re-test measures again within six months.

### Pick something else when [SIN CAMBIO]

- **You need to watch AI answers every day.** We run one experiment per decision. Use a monitoring tool for trends and alerts. [SIN CAMBIO]
- **You need AI assistants other than Claude covered today.** (antes nombraba a tres motores de otras empresas)
  We test Claude today. Monitoring tools cover 2 to 26 AI engines, depending on the tool and plan.
- **Claude doesn't recommend you yet.** (antes: "AI never mentions you yet.")
  With no rate yet, an experiment has little to measure, so we won't sell you one. Your free baseline check still shows which sites Claude reads for your question, and an audit can show where you stand across your category.
- **You want someone to do the PR or content work.** We measure. Agencies like Citant execute. [SIN CAMBIO]

Nota:
- "Use when" sigue el ICP de la opción C. Primero va la condición positiva (graft de prueba-primero, que el juez de claridad señaló como la mejor forma de decir la opción C); luego los tres momentos del ICP: renovar reseñas o PR, la agencia o consultor de AEO/GEO y "cambié algo, ¿funcionó?".
- Salen "Your dashboard says G2 is your top-cited source", porque el punto 3 de arriba ya lo cubre con datos, y "Two tools give you two scores", que pasa a la portada. Así se mantienen cuatro puntos.
- El punto de "cambié algo" no promete que el Re-test atribuya un cambio de tasa a lo que hiciste. Dice lo que mide: cuánto pesa hoy la fuente nueva.
- En "Pick something else", "ChatGPT, Gemini and Google AI Mode" rompía la regla de nombres. La cifra "2 to 11" contradecía a compare.html, donde Peec llega a 26 en Enterprise; ahora dice "from 2 to 26", con los datos de compare.html.
- La marca que Claude no recomienda recibe la corrección de "zero for every source" y pierde "start with … content", que el juez de datos marcó como cercano a "cómo hacer que te recomienden". Queda la auditoría como alternativa real.

---

## {{ product_name }} vs each alternative

[SIN CAMBIO] El H2, el lead ("What each one does well, and when to use both. Prices from each vendor's public page, December 2026.") y los siete bloques: Profound, Peec AI, Otterly.AI, Semrush and Ahrefs, Scrunch/AthenaHQ/Evertune, Citant and Avante, SearchPilot.

---

## Track with one, *test with the other* [H2 SIN CAMBIO]

1. **Monitor.** Your tracking tool shows which sites the AI cites when it talks about your category. [SIN CAMBIO]
2. **Test.** Start with the free baseline check. If Claude recommends you, pick up to 10 sites from your tracking tool's list or from the check. We block each one in a random share of runs and measure how your recommendation rate changes.
3. **Act and re-test.** Put budget where the effect is real. After you act, re-test within six months to see whether the new source carries weight. [SIN CAMBIO]

Nota: el paso 2 pone el camino de la opción C dentro del flujo (graft de para-quien), solo con texto.

---

## Questions people ask [H2 SIN CAMBIO]

1. **Does G2 affect AI recommendations?** (sigue abierta por omisión)
   It depends on the question and the AI. In our CRM test, Claude didn't read g2.com in any of 200 baseline runs, and blocking it didn't change Insightly's rate beyond noise. In another category, G2 could carry real weight. The free baseline check shows whether Claude reads G2 for your buying question, and an experiment shows whether it changes the answer.
2. **How do I measure whether PR changes AI answers?** [pregunta SIN CAMBIO]
   First check whether Claude reads the outlets that covered you when buyers ask your question. If it does, block them in a random share of runs and compare how often you're recommended with and without them. That's what an {{ product_name }} experiment does.
3. **Why does AI recommend a competitor with fewer reviews?** (nueva)
   We can't say for your category without looking. In our CRM test, almost every page Claude read was a "best CRM" list, and the same ten lists came up in 196 of 200 baseline runs. The free baseline check shows which sites Claude reads for your buying question. An experiment's report also shows how blocking each tested source changes your competitors' rates.
4. **Is {{ product_name }} a Profound or Peec alternative?** For daily tracking, no. Use them. For deciding which sources deserve budget, yes, and you can use both. [SIN CAMBIO]
5. **Which AI do you test?** [pregunta SIN CAMBIO]
   Today, Claude Haiku 5.5 through the API, with web search. A result for one model says little about another, so we don't extend it to the Claude apps or to other AI assistants.
6. **How is this different from a citation report?** A citation report counts which sites appear in answers. We remove a site and measure whether the answer changes. [SIN CAMBIO]

Nota:
- La de G2 ahora trae el dato, "beyond noise" en vez de "nothing" y el matiz de que otra categoría puede ser distinta.
- La de PR agrega el paso previo de revisar si Claude lee esos medios. Mantiene "an {{ product_name }}": el borrador lo había cambiado a "a", y "Answershed" pide "an".
- La de rivales sale de un hallazgo real y se contesta solo con mediciones. Siguiendo al juez de claridad, se apoya en las listas y en toolradar.com, no en G2. No promete analizar al rival, porque ese caso está cubierto a medias.
- "Which AI" usa la misma respuesta que la portada.

---

## Cierre

**H2:** Test the source before you fund it. [SIN CAMBIO]

**Lead:** Start with a free baseline check of your buying question. Then test up to 3 sources for $190, or up to 10 for $490.

**Botones:** Reserve an experiment · Read the methodology [SIN CAMBIO]

**Microcopy (`.why-micro`):** No payment now. [SIN CAMBIO]

Nota: el lead pone la revisión gratis como primer paso y deja los dos precios de entrada. No hay botón nuevo (opción B).

---

## Revisión de señales de IA

- No queda "Being cited a lot and moving the answer are different things", el único contraste de la página, porque salió su caja.
- Cada "Pick something else" dice qué hacer en ese caso. "We won't sell you one" aparece una vez y es un dato de la oferta.
- Sin rayas largas, sin colas con "which is why", sin revelaciones con dos puntos y sin nombres de otros motores.

---

# Alternativas de titular, subtítulo, kicker y botón

### Kicker del hero (es lo único de arriba que cambia)

- **A (recomendada): "Is G2 still worth it for AI answers?"** (el verificador quitó "Did the press release count?": "count" no decía para qué y "press release" no es "press coverage", la palabra del resto del sitio). Razón: pone el malestar en palabras del comprador (dudan si G2 "sigue valiendo" y eligen canales por rumor, como los comunicados) y deja intactos el H1 y el subtítulo de André. Riesgo: en `p.label` va en mayúsculas mono; hay que verlo en el teléfono.
- **B: "For software brands Claude already recommends"** (de para-quien). Razón: dice la opción C a 5 segundos y pasa la prueba de intercambio. Contra: pierde el malestar, y "software" cierra la puerta a categorías que todavía no probamos. Si se elige, la línea bajo los botones se queda solo con "Not sure it recommends you? Before you pay, a free baseline check shows how often it does and which sites it reads."
- **C: "Source testing for AI recommendations"** (el actual). Razón: sirve de respaldo si las dos preguntas se ven raras en mayúsculas. Contra: describe una función y no dice ni el malestar ni para quién es.

### Titular (H1)

- **A (se queda): "See which sources move AI recommendations about your brand."** Razón: la eligió André el 12-dic. Pasa la prueba "Now you can…" ("Now you can see which sources move…": es cierto y concreto) y usa "sources", la palabra de todo el sitio. No encontré una razón fuerte para cambiarla.
- **B: "Is G2 still worth it? Test it on your buying question."** Razón: pone la duda en el H1 y sirve para anuncios o búsquedas sobre G2. Contra: deja fuera a quien duda de la prensa o de las listas, se puede leer como una página contra G2 y repite el kicker.
- **C: "Find out which sources carry your AI recommendation before you spend."** Razón: promete la decisión de presupuesto y supone, sin decirlo, que ya te recomiendan (opción C). Contra: es más largo y pierde la frase de André.

### Subtítulo

- **A (se queda): "Put your budget where the answer comes from."** Razón: la eligió André y es el beneficio en una línea; el lead ya da la prueba.
- **B: "Measure what each source is worth before you renew it."** Razón: nombra el momento de renovar G2 o PR. Contra: el ICP marca "está por renovar" como hipótesis y "worth" queda vago.
- **C: "Test G2, press and \"best of\" lists on your own buying question."** Razón: es concreto y dice los canales. Contra: una lista de tres en el hero, que se lee como función más que como beneficio.

### Botón principal

- **A (se queda, opción B): "Reserve an experiment".** Razón: decisión de hoy. Dice qué obtiene la persona, y el texto de al lado (línea del hero, bloque gratis, microcopy del formulario) aclara que todo empieza con la revisión gratis.
- **B: "Get my free baseline check".** Razón: sería el botón correcto el día que el formulario pida marca y pregunta de compra (la opción A del 14-dic, descartada hoy). Queda listo para entonces.
- **C: "Join the waitlist".** Descartada: no dice qué se obtiene, y la guía la marca como débil.

---

# Meta

### Portada (landing.html)

- **Title (sin cambio, 71 caracteres con el nombre):** `{{ product_name }} · See which sources move AI recommendations about your brand`
- **Meta description (cambia, 153 caracteres):** Is G2 still worth it for AI answers? Test which sources change how often Claude recommends your brand, with placebo controls and a 95% interval for each.
  - Antes: "Randomized experiments that show which of your sources change whether an AI recommends your brand, with placebo controls and an interval for every source."
  - Por qué: repite la pregunta del kicker, que es lo que la gente busca, y dice "Claude", que es lo que medimos hoy.

### Why (why.html)

- **Title (sin cambio, 71 caracteres):** `{{ product_name }} vs Profound, Peec AI, Otterly and Semrush · When to use each`
- **Meta description (sin cambio, 171 caracteres):** An honest guide to AI visibility tools. Use monitoring to track mentions, audits to find gaps, and {{ product_name }} to test which sources actually change an AI's recommendation.
  - Opcional, si se quiere que Google no la corte (151 caracteres): "An honest guide to AI visibility tools. Monitoring tracks mentions, audits find gaps, and {{ product_name }} tests which sources change an AI's recommendation."

---

# Cambios frente a lo que está en vivo

### Portada (landing.html)

| Sección | Antes (resumen) | Ahora (resumen) | Por qué |
|---|---|---|---|
| Meta description | "Randomized experiments… whether an AI recommends your brand…" | "Is G2 still worth it for AI answers? Test which sources change how often Claude recommends your brand…" | Coincide con el kicker y con lo que se busca, y dice qué modelo medimos |
| Hero, kicker | Source testing for AI recommendations | Is G2 still worth it? Did the press release count? | Malestar en palabras del comprador (modelo de acción humana) sin tocar H1 ni subtítulo |
| Hero, H1 y subtítulo | Los de André | Igual | Elegidos el 12-dic; no hubo razón fuerte para cambiarlos |
| Hero, lead | "AI visibility tools tell you who got cited… an interval you can defend to your CMO" | Método en una frase y prueba real: Insightly (not a client) 30.5 % → 2 % sin toolradar.com | Prueba en el hero; sin el dato de G2, que junto al kicker se leía como juicio sobre G2 |
| Hero, línea bajo botones | No existía | "Experiments are for brands Claude already recommends. Not sure it recommends you? …free baseline check…" | Opción C a 5 segundos; revisión gratis solo como texto (opción B) |
| Problem, H2 | Sound familiar? | Everyone has a theory about what the AI reads. | Pasa la prueba de intercambio y refleja las creencias opuestas sin prueba |
| Problem, tarjetas | Puntaje que se movió 8 pts / G2 y "press placement" / rival / piloto de agencia | Pagar G2 "porque la IA lo lee" / tres canales a la vez / dos herramientas, dos puntajes / agencia que ofrece AEO | Hallazgos verificados y parafraseados; fuera el caso de rivales (a medias) y la palabra "placement" |
| How it works, H2 | Tres fragmentos ("One question. Over 1,000 runs. …") | "Your buying question, asked over 1,000 times, with one source missing at a time." | Quita el tic de fragmentos |
| Paso 01 | "Claude read review sites, comparison blogs and vendor guides" | Casi todo fueron listas "best CRM", varias en blogs de vendedores; las mismas diez en 196 de 200 corridas | Corrige la exageración con datos verificados |
| Paso 02 | Bloqueo y placebos "that should change nothing" | + filtro de dominios de la propia búsqueda y revisión de fugas; placebos "que Claude no leyó en la línea base" | Mecanismo creíble; precisión (saasprobe.com salió 1 vez) |
| Paso 03 | "dropped from 30.5% to 2%… with its interval" | 2 % en vez de 30.5 %, intervalo 20.7 a 35.4, "that day" | Medición con intervalo y fecha |
| Reporte, KPI 3 | toolradar.com · largest effect | 0 of 1,920 · runs read a blocked page | Ya se veía en la barra; la ausencia de fugas viene en cada reporte |
| Precios, revisión gratis | Decía "the AI" | Dice "Claude", la opción C y "The check and its list of sites are yours either way" | Coherencia de nombre, opción C y qué se lleva quien no compra |
| Precios, bajo la garantía | No existía | "The experiment in our sample report passed all three checks." | La garantía se ve aplicada, sin jerga (verificado) |
| Precios, pilotos, tarjetas, garantía | Igual | Igual | Oferta fija; cambiar quién califica para los pilotos lo decide André |
| FAQ 1 (snake oil) | Solo describe el método | + placebos movieron 5.5 pts o menos; toolradar.com, 28.5 | Contesta "nadie puede medirlo" con un dato |
| FAQ 2 (qué IA) | "Answers in consumer apps can differ." | Un resultado de un modelo dice poco de otro; no lo extendemos a las apps de Claude ni a otros asistentes | Coherente con Limits de la metodología |
| FAQ 3 | "never recommends us… zero everywhere" | "doesn't recommend us yet… little to measure, so we won't sell you one" + revisión gratis | Opción C; bloquear también puede subir una tasa |
| FAQ 5 | "What if the AI doesn't read G2…" + "changed nothing" | "Can you tell whether G2, or our latest press coverage, changes Claude's answer?" + límite de efectos chicos + una pregunta, una fecha | Junta prensa y G2; precisión |
| FAQ 6 y 7 | No existían | "If Claude doesn't read G2, should we drop it?" y "How is this different from the AEO audits and dashboards I've seen?" | Tono equilibrado sobre G2; contesta "conceptos reempaquetados" |
| Waitlist, H2 | Know what moves AI answers before you spend. | Know which source carries your recommendation before you spend. | Promesa del ángulo |
| Waitlist, microcopy | No payment now. We'll email you when we open. | No payment now. When we open, we'll email you to set up your free baseline check. | Primer paso y cómo se pide la pregunta, sin tocar el formulario |
| Compare | — | Igual | Sin problemas señalados |

### Why (why.html)

| Sección | Antes (resumen) | Ahora (resumen) | Por qué |
|---|---|---|---|
| Hero, lead | "We test which of your sources changes the recommendation." | "We test whether a specific source, like G2 or last quarter's press coverage, changes how often Claude recommends you." | Concreto y con el modelo que medimos |
| Why it pays, punto 2 | "Your budget is spread across sources you can't rank" (sin dato) | "The advice on G2 points both ways" + G2, Capterra y Reddit en 0 de 200 + revisión gratis | Creencias opuestas con medición |
| Why it pays, punto 3 | "cited everywhere and change nothing" (sin dato) | "show up in every run and still not move the answer" + nethunt.com y workspace369.com | Dato verificado; "pages read" y no "citations" |
| Pie de la gráfica | "16 sites that never appeared" | "16 sites that didn't appear in the baseline" | saasprobe.com salió una vez fuera de la línea base |
| Tabla de preguntas, fila 4 | "that press placement" | "that press coverage" | "Placement" se puede leer como comprar colocaciones |
| Use when | Renovar / dashboard dice que G2 es top / el puntaje saltó / agencia ofrece placements | Claude ya te recomienda / renovar (primero revisa si lo lee) / agencia o consultor de AEO o GEO / cambiaste algo y quieres saber si funcionó | Opción C del lado positivo y momentos del ICP |
| Pick something else, motores | "ChatGPT, Gemini and Google AI Mode… 2 to 11 engines" | "AI assistants other than Claude… from 2 to 26, depending on the tool and plan" | Regla de nombres; la cifra contradecía a compare.html (Peec 26 en Enterprise) |
| Pick something else, invisible | "AI never mentions you yet… zero everywhere… audit or content" | "Claude doesn't recommend you yet… little to measure… free check… audit" | Opción C; quita "content" (cercano a "cómo hacer que te recomienden") |
| Track with one, paso 2 | "Pick up to 10 of those sites." | Primero la revisión gratis; si Claude te recomienda, eliges hasta 10 sitios que lee | Camino de la opción C, solo texto |
| FAQ G2 | "Being cited and changing the answer can differ…" | Dato de CRM + "beyond noise" + otra categoría puede ser distinta + revisión gratis | Medición en vez de frase general |
| FAQ PR | Bloquear los medios y comparar | Primero revisar si Claude los lee; luego bloquear | Paso previo honesto |
| FAQ nueva | No existía | "Why does AI recommend a competitor with fewer reviews?" | Hallazgo real, contestado solo con mediciones |
| FAQ qué IA | "Results in consumer apps can differ." | Igual que en la portada | Coherencia con Limits |
| Cierre, lead | "One question, an interval for every source. 3 sources for $190, or 10 for $490." | "Start with a free baseline check of your buying question. Then test up to 3 sources for $190, or up to 10 for $490." | Primer paso gratis y precios de entrada |
| Alternativas, Track step 1 y 3, FAQ 4 y 6, H2 de todas las secciones | — | Igual | Sin problemas señalados |

---

# Arreglos del verificador (aplicados)

- **grave · dato · landing.html · Hero, lead.** Antes: “In our CRM test, Claude recommended Insightly (not a client) in 30.5% of runs, and in 2% when it couldn't read toolradar.com.”
- **grave · dato · landing.html · FAQ 3, FAQ 5, tarjeta 1 de The problem; why.html · Use when 1 y 4.** Antes: “"An experiment measures how much of your rate each source carries" / "how much of your rate G2 carries" / "how much of your rate rests on it" / "measure how much of your rate each one carries"”
- **grave · otro · compare.html · matriz, fila "Free plan or free trial".** Antes: “Celda de Answershed = "n" (✕ "Not offered on public pages")”
- **menor · regla · landing.html · Pricing, .pfree párrafo 1 (y la regla de la opción C).** Antes: “We run your question 60 times and tell you how often Claude recommends you, with its interval, and which sites it reads. Experiments are for brands Claude already recommends.”
- **menor · claridad · landing.html · How it works, paso 01.** Antes: “The same ten lists came up in 196 of 200 runs, and Claude recommended Insightly in 61 of those 200 (30.5%).”
- **menor · claridad · landing.html · Hero, kicker.** Antes: “Is G2 still worth it? Did the press release count?”
- **menor · claridad · why.html · Use when, tercer punto.** Antes: “An agency or consultant is pitching AEO or GEO work. / Test the outlets they already got you before you sign for more.”
- **menor · claridad · why.html · Use when, cuarto punto.** Antes: “With the Re-test, you measure again within six months, after your next change.”
- **menor · claridad · why.html · Pick something else, segundo punto.** Antes: “We test Claude today. Monitoring tools cover from 2 to 26, depending on the tool and plan.”
- **menor · claridad · why.html · Questions people ask, FAQ 3.** Antes: “Why does AI recommend a competitor with fewer reviews? … Blocking one of them, toolradar.com, cut Insightly's rate from 30.5% to 2%.”
- **menor · señal de IA · landing.html · The problem, tarjeta 1 (y FAQ 5).** Antes: “In our CRM test, Claude didn't read g2.com in any of 200 baseline runs.”
- **menor · claridad · landing.html · Sample report, KPI 3.** Antes: “0 of 1,920 · runs read a blocked page”
- **menor · claridad · landing.html · Waitlist, .join-fine.** Antes: “No payment now. When we open, we'll email you to set up your free baseline check.”
- **menor · claridad · why.html · Track with one, test with the other, paso 2.** Antes: “Start with the free baseline check. If Claude recommends you, pick up to 10 of the sites it reads.”
- **menor · claridad · landing.html · FAQ 7.** Antes: “How is this different from the AEO audits and dashboards I've seen?”

También se cambió, por la misma razón que el arreglo grave 2: el H3 del punto 3 de Why ("still not move the answer" → "still not move your rate"), porque nethunt.com sí movió a otras marcas.

---

# Pendientes

- [VERIFICAR EN PANTALLA] El kicker 'Is G2 still worth it? Did the press release count?' va en p.label (mono, mayúsculas, 0.75rem). Si en el teléfono se ve largo o gritón, usar la alternativa B ('For software brands Claude already recommends') o la actual.
- [CSS] La línea nueva bajo los botones del hero usa .hint (margin-top: 6px). Bajo .ctas, que tiene margin-top: 28px, quizá necesite unos 14px de aire. El centrado ya lo da .home-hero-head (text-align: center).
- [DECIDIR, André] Con la opción C, ¿los 10 pilotos gratis son solo para marcas que Claude ya recomienda? No cambié el texto ('The first 10 companies we accept'), ni en landing.html ni en terms.html. El ICP (§8) además sugiere ofrecer el caso publicado sin el nombre de la marca.
- [NEED] El formulario no pide la pregunta de compra. El microcopy nuevo promete escribir para preparar la revisión gratis. waitlist_done.html hoy solo dice 'You're on the list'; propuesta: 'When we open, we'll email you to confirm your buying question and run your free baseline check.'
- [NEED] En cuántos días hábiles llega la revisión gratis y en qué formato (reporte o correo). El sitio no lo dice; el Pilot sí dice 5 días hábiles.
- Metodología, sección Placebos: dice 'A placebo arm blocks domains that Claude did not retrieve for this question'. Debe decir 'in the baseline', porque saasprobe.com (P16) salió una vez en el brazo SRC:capterra.com (idx 85). Es el mismo arreglo que hice en el pie de la gráfica de why.html.
- Inconsistencia previa: la garantía de la portada dice 'in every arm, at most one run retrieved a blocked page', pero la metodología solo alerta cuando más del 2 % de un brazo tiene fugas (3 o más de 100). La garantía no se toca; habría que alinear la alerta de la metodología o del reporte con la garantía.
- Metodología (opcional), 'How blocking works': se puede agregar que en la validación del 13-dic ninguna de las 1,920 corridas leyó una página bloqueada, para que coincida con el KPI nuevo de la portada.
- compare.html, caja 'Pick {{ product_name }} if you need': falta la condición de la opción C (por ejemplo, 'Claude already recommends you for your buying question'). El botón 'Reserve an experiment' se queda (opción B).
- Segundo motor: cuando entre, cambiar según docs/superpowers/specs/2026-12-14-segundo-motor-design.md: 'Which AI do you test?' en las dos páginas, 'You need AI assistants other than Claude covered today' en why, el lead y la nota de precios de la portada. La línea del hero y el bloque gratis ('Experiments are for brands Claude already recommends') siguen valiendo, porque la revisión gratis corre en Claude.
- 'Monitoring tools cover from 2 to 26' sale de la matriz de compare.html (Semrush 2; Peec 26 en Enterprise, vistos en dic-2026). Conviene revisar de nuevo la página pública de Peec antes de publicar.
- El 94 % de compradores B2B (Forrester, ene-2026) viene del copy anterior; no lo verifiqué hoy.
- El KPI '2 of 10' de la portada y 'only two moved the rate' en el pie de why: si el reporte adopta la comparación contra los placebos juntos, bestcrmforconsultants.com (q = 0.017 contra la base) ya no pasa, y las dos cifras bajan a 1.
- report.html: la alerta 'Claude did not recommend {{ brand }} in the baseline runs' queda bien con la opción C, pero falta el formato del resultado de la revisión gratis [NEED]: tasa con intervalo, sitios que lee Claude y la recomendación de comprar o no.
- terms.html (opcional): en la línea de la revisión gratis, agregar 'Experiments are for brands Claude already recommends', para que los términos digan lo mismo que la portada.
- La FAQ nueva de why ('Why does AI recommend a competitor with fewer reviews?') se apoya en una sola pregunta de CRM. Si André prefiere no tocar el caso de rivales hasta tener el control más estricto (ICP §8), se puede quitar y la FAQ vuelve a 5 preguntas sin otro cambio.
- La imagen Open Graph (PR #5) no la revisé: si trae el kicker viejo ('Source testing for AI recommendations') u otra frase que cambió, hay que regenerarla.
