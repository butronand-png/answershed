# Source experiments for AI recommendations

A web app that measures which web sources change whether Claude Haiku 5.5, through the API with web search, recommends a brand. It asks one buying question many times, blocks each source separately, alongside placebo sources that should change nothing, and reports each source's effect with an interval and a label.

Not affiliated with or endorsed by Anthropic.

The public name of the product comes from `PRODUCT_NAME` in `.env`, so this README doesn't use one. This is the final project of the course Fuentes de Datos (ITAM, fall 2026). A summary in Spanish is at the end.

## What it is and who it's for

Dashboards show which pages appear in AI answers. This app blocks those pages one at a time and measures which ones change Claude's recommendation. It measures cause, not frequency.

- **For:** B2B SaaS challengers (Series A to C, not the #1 of their category) deciding where to invest PR and review-site budgets, typically when that spend comes up for renewal. Category leaders are not the target: in the day-1 pilot, 20 of 23 leading brands barely moved with 10 domains blocked.
- **One experiment, one buying question.** The customer brings up to 10 sources (domains or pages) they invest in or plan to invest in. The report gives each source's effect on their recommendation rate, with a 95% interval, a q-value and a label ("Moves your rate", "Possible effect" or "No detectable effect at this sample size"). It adds the dose curve of the category's leader: how its rate changes as more of the domains Claude retrieves most are blocked.
- **Measurements, not placements.** We don't sell placements or content. Reports describe what was measured ("Your recommendation rate fell from 83% to 13% when g2.com was blocked"), not judgments about a brand, and they guarantee nothing about future answers.
- **The MVP** has no customer accounts and takes no payments. The operator launches experiments from the admin, the customer gets a secret report link, and the landing page collects a waitlist. The public study of CRM questions at `/study` is free.

The arms of one experiment:

| Arm | What it blocks | Runs |
|---|---|---|
| B0 | Only example.com, a reserved domain that never appears in search results; web search on. The baseline. In a test on 13 December 2026, sending a block list changed Claude's answers even when nothing on it was retrieved, so every arm with search sends one. | 200 |
| SB | The search tool is off, so Claude answers from memory. | 20 |
| `SRC:<source>` | One customer source, up to 10. In study mode (no customer sources), one arm for each of the 5 domains Claude retrieved most in B0. | 100 each |
| D2, D4, D8, D16 | The 2, 4, 8 and 16 domains Claude retrieved most in B0, each topped up with P16 domains so that every point blocks 16 domains: the dose curve. | 100 each |
| `PL:<domain>` (2 arms) | A plausible domain that didn't appear in B0: a placebo for one source. | 100 each |
| P16 | 16 plausible domains that didn't appear in B0: a placebo, and the 0 point of the dose curve. | 100 |

With 10 sources that is 1,920 runs, about 31.4 USD. In study mode it is 1,420 runs, about 23.1 USD. The estimates use 0.0165 USD per run with search and 0.0006 without, brand extraction included. The validation run on 13 December 2026 had 1,920 runs and cost 28.96 USD. The sizes come from `N_B0`, `N_SB` and `N_ARM` in `.env` (200, 20 and 100 by default); with 200 and 100, each source's interval is about ±12 points or narrower. `/methodology` explains the statistics: Wilson and Newcombe intervals, Fisher's exact test, Benjamini-Hochberg across the sources, and a Cochran-Armitage trend test for the dose curve.

Public pages: `/` (landing and waitlist), `/compare` (how the product compares with 10 AI visibility and monitoring tools feature by feature, what a year of each costs, and when to use which; the competitor details come from their public pages, December 2026), `/why-answershed` (which question each kind of tool answers, and when not to use us), `/study`, `/feedback`, `/methodology`, `/privacy`, `/terms`, and the report pages at `/r/{token}`. The public pages load nothing from other domains: the stylesheet, the scripts and the fonts are served by the app itself, and they set no cookies. A report whose experiment ran on that server also has a CSV of its runs at `/r/{token}/runs.csv`. Imported study reports don't, because their runs stay on the machine that ran them. Every finished report has a "Download PDF" button (the browser's print dialog, with a print stylesheet) and, in client mode, a section with the effect of each source on each competitor's rate, read from the same runs.

`/feedback` is the public feedback board. Anyone can suggest an idea (title, description, email and consent, behind a self-hosted ALTCHA check) or vote on the published ones, one vote per browser. A suggested idea stays hidden until the operator approves it in `/admin/feedback`, where they also reject, edit, delete or change the status of ideas (Under review, Planned, In progress, Shipped) and add the team's own. Idea text is always shown as escaped plain text, and the email never appears on the public page. To count votes, the page keeps a random identifier in the browser's local storage, not a cookie; without JavaScript, votes count per network. The board starts with the team's 8 ideas, loaded by `scripts.seed_feedback`.

## Quick start

You need Docker with Compose 2.24 or later.

```bash
cp .env.example .env
# Edit .env and set ADMIN_PASSWORD: the admin login stays disabled while it is empty.
docker compose up --build
```

Open http://localhost:8000. The admin is at http://localhost:8000/admin. This starts Postgres, Redis, the web app and the worker, and the app applies its database schema when it starts. `ENGINE_MODE` is `replay` by default, so nothing here calls the Claude API or spends money.

Placebo arms are drawn from a pool of plausible domains. If the pool runs short, the pipeline tops it up from `data/domain_pool.txt` (`DOMAIN_POOL_PATH`) and leaves a note on the experiment. Load the pool once, from a second terminal:

```bash
docker compose exec web python -m scripts.seed_domain_pool
```

## Replay mode (no internet, no spending)

- `ENGINE_MODE=replay` is the default in `.env.example` and in `compose.yaml`. The worker then answers every run from a recording instead of calling Claude. Replay costs nothing.
- The recording is `data/replay/demo.jsonl` (`REPLAY_PATH`), one JSON line per recorded run: the 1,920 runs of our validation experiment of 13 December 2026. Answers are looked up by question and arm, and reused in turn when an arm needs more runs than were recorded.
- Next to it, `data/replay/demo.json` holds the recorded experiment's inputs and its arms. An experiment with the same question and sources reuses those arms, so its placebo domains match the recording instead of being drawn again from today's domain pool.
- In the admin, "New experiment" shows a "Load demo inputs" button only when the recording exists. The button fills the form with the recorded question, brand, competitors and sources.
- A question or source that isn't in the recording can't be replayed: its runs fail with "not in replay recording", and the experiment ends in error.
- Without network: HTMX and Chart.js are vendored in `app/web/static/vendor/`, and tldextract uses its bundled list of public suffixes. Once the images are built, replay mode needs no internet.
- `RUNS_PER_MINUTE=60` also applies to a replay, so the 1,920 recorded runs take about half an hour. To see the demo faster, set `RUNS_PER_MINUTE=1000` in `.env` before starting, and they take about a minute; go back to 60 before you use live mode.
- Nothing spends money unless `ENGINE_MODE=live`.

### Recording the demo

Recording costs one live experiment: up to about 31.4 USD with 10 sources.

1. In `.env`, set `ENGINE_MODE=live` and `ANTHROPIC_API_KEY`, then run `docker compose up -d --build`.
2. Launch the experiment from the admin. The form shows the estimate and asks you to tick "I understand this experiment makes real Claude API calls and spends money".
3. When it is done, export it from your machine: `uv run python -m scripts.export_replay <id> data/replay/demo.jsonl`. This writes `demo.jsonl` and `demo.json`.
4. Set `ENGINE_MODE=replay` again and run `docker compose up -d --build`. The image copies `data/` when it is built, so the containers see a new recording only after a rebuild.
5. Commit both files.

## Live mode and the spending caps

- `ENGINE_MODE=live` makes real calls: `claude-haiku-5-5` with the `web_search_20260318` tool (`max_uses` 5, `max_tokens` 4096), plus one extraction call per answer that is forced to fill a `record_brands` tool. It needs `ANTHROPIC_API_KEY`.
- Two caps in USD: `MAX_DAILY_USD=40` for what this installation's experiments spent since 00:00 UTC, and `MAX_EXPERIMENT_USD=40` for each experiment, so one experiment with 10 sources (about 31.4 USD) fits in a day. When a cap is reached, the experiment pauses as `paused_budget`. Press Resume on its page in the admin when there is room again: after 00:00 UTC for the daily cap, or after raising the cap in `.env` and running `docker compose up -d`.
- The caps hold only with one worker, the one `compose.yaml` runs. Each phase reads the day's spending once, when it starts, so two workers running two experiments at once could each spend all the room left. Don't scale the worker.
- Each installation counts only the spending in its own database. If your machine and the VPS both run live with the same key, their daily caps add up, so also set a spending limit on the key's workspace in the Anthropic Console. Two scripts call the API directly and count toward no cap: `probe_path_blocking` (at most about 0.66 USD, with `--n 20`) and `eval_extraction` (about 0.1 USD). Both run only with `--yes-spend`.
- The admin form shows the estimate, refuses a live experiment above `MAX_EXPERIMENT_USD`, and asks you to confirm the spend. The command-line scripts that spend (`launch`, `create_study`, `probe_path_blocking`, `eval_extraction`) only print the plan and the estimate unless you pass `--yes-spend`.
- Failed runs get one retry pass in each phase, on top of the API client's own retries. If more than 20% of a phase's runs still fail, the experiment ends in error. Resume retries the failed runs and continues.
- **Stopping a live run:** run `docker compose stop worker`, then press Cancel on the experiment's page in the admin. Cancel alone doesn't stop a running experiment: the worker keeps going until the current phase ends. Run `docker compose start worker` afterwards for the rest of the queue.
- Each experiment remembers its engine mode, and the worker never runs it in the other mode, so replay and live results never mix. A script that queues experiments must run with the same `ENGINE_MODE` as the worker; both read it from `.env`.

## Architecture

```text
browser ──HTTPS──▶ Caddy ──▶ web (FastAPI) ──▶ Postgres 16
                  (prod)          │              ▲
                                  │ enqueue      │ runs, costs, reports
                                  ▼              │
                      Redis 7 (arq queue) ◀────▶ worker (arq)
                                                 │
                                                 ├──▶ Claude API, in live mode
                                                 └──▶ data/replay/demo.jsonl, in replay mode
```

- **web:** FastAPI with Jinja2 templates and HTMX. It serves the public pages, the admin and the report pages, and queues experiments in Redis.
- **worker:** arq takes one experiment at a time from the Redis queue, and a Postgres advisory lock keeps two workers from running the same experiment. The spending caps assume a single worker: the lock doesn't stop two workers from running two different experiments at once (see "Live mode and the spending caps"). Inside an experiment, runs go out concurrently: an asyncio semaphore allows `MAX_CONCURRENCY=12` at once, and a fixed one-minute window in Redis allows `RUNS_PER_MINUTE=60`.
- **The pipeline:** B0 and SB run first. B0 decides the other arms: which domains the dose arms block, which placebo domains to use and, in study mode, the analyzed brand (B0's leader) and the 5 domains to block one at a time. The intervention arms run next. Each phase is one pass plus one retry pass. At the end the report is computed once and stored as JSON in the experiment's row. The report tests each placebo arm against B0 with Fisher's exact test and shows an alert when one fails (p below 0.017) or when fewer than three placebo arms ran. If the worker restarts, it resumes queued and running experiments without repeating finished runs or paying for them twice. Runs that were in flight when the worker stopped are run, and paid, again.
- **Search country:** each experiment pins the country its searches run from (`search_country`: the admin form's "Search country", or `--country` in `launch` and `create_study`; `US` by default), sent as the web search tool's `user_location`. The report states it; experiments created before this setting say "not set (provider default)".
- **Postgres** is reached through psycopg 3 with plain SQL. `app/schema.sql` is idempotent and is applied at startup.
- **Caddy** runs only with the `prod` profile. It gets the HTTPS certificate for `DOMAIN`, redirects HTTP to HTTPS, adds the security headers and limits request bodies to 1 MB.
- **Limits:** 512 MB of memory for Postgres, web and the worker, 128 MB for Redis. Every service's logs rotate at 10 MB, keeping 3 files.

## Scripts

On your machine, run the Python scripts with `uv run python -m scripts.NAME` after `uv sync`. They read `.env` and reach Postgres and Redis on localhost. On the VPS, run them inside the web container: `docker compose exec web python -m scripts.NAME`. Run the ones that write files into the repository (`seed_domain_pool --from-day1`, `export_replay`, `create_study --export`, `probe_path_blocking`, `eval_extraction` and `labeling_kit`) on your machine, so the files land in your working copy. Inside the web container they would be lost the next time it is rebuilt, and the paid ones (`probe_path_blocking`, `eval_extraction`) would have to be paid for again. Commit the results.

- `python -m scripts.seed_domain_pool [--file data/domain_pool.txt]` loads the plausible domains for placebo arms (361 from the day-1 pilot) into the database. With `--from-day1 spike-dia1/datos/corridas.jsonl` it rewrites the file from the pilot's runs instead, without touching the database.
- `python -m scripts.seed_feedback [--yes] [--shipped TITLE]...` loads the team's 8 ideas into `/feedback`, with no votes. Without `--yes` it only prints each idea with the status it would get. It never duplicates an idea: one whose title already exists, in any status, is skipped and left as it is. A title given with `--shipped` goes in as Shipped; the others get their default status.
- `python -m scripts.launch --query Q [--brand B] [--aliases "a, b"] [--competitor C]... [--source S]... [--yes-spend]` creates and queues one experiment, with the same checks as the admin form. It prints the mode and the estimated cost before it creates anything, then the experiment's id and report link. With no brand and no sources it runs in study mode.
- `python -m scripts.export_replay ID data/replay/demo.jsonl` writes the successful runs of a finished experiment as a replay recording, plus `demo.json`.
- `python -m scripts.import_reports FILE.json` imports finished study experiments written by `create_study --export`. It checks all of them before inserting any and skips those whose report link already exists.
- `python -m scripts.create_study` creates and queues the public CRM study: one study-mode experiment per question in `data/study/crm_queries.txt`. `--publish ID ...` lists done study experiments on `/study`; `--export ID ... --out FILE.json` writes them for `import_reports`. Only the experiments this script creates can be listed or exported: one made in the admin or with `launch` stays off `/study`, even in study mode. See "Running the CRM study" below.
- `python -m scripts.probe_path_blocking [--yes-spend] [--n 10] [--entry HOST/PREFIX]` checks whether the search tool honors a blocked path (`host/path`), not only a domain, and writes the verdict and its evidence to `data/probes/path_blocking.json`. It costs 2 × n × 0.0165 USD.
- `python -m scripts.eval_extraction [--yes-spend]` scores the brand extractor against Emiliano's hand labels (`data/labels/etiquetas_emiliano.csv`), prints precision, recall and F1, and writes the extractor's answers to `data/labels/predicciones.jsonl`. The target is F1 ≥ 0.9.
- `python -m scripts.labeling_kit` writes the labeling sample, 200 answers from the day-1 pilot, to `data/labels/muestra.csv`, plus the empty template `data/labels/plantilla.csv`. It takes no options; even `--help` runs it.
- `scripts/backup.sh` deletes the backups older than 7 days, then dumps the database to `/var/backups/app-YYYY-MM-DD.sql.gz`. It runs every night from cron on the VPS.
- `scripts/purge_waitlist.sh` deletes the waitlist entries whose consent is more than 12 months old, removes the email, the consent text and the hashed network address from feedback ideas sent more than 12 months ago and deletes rejected feedback ideas 30 days after they were sent. It prints one line with the count for each. It runs every night from cron on the VPS.

### Running the CRM study

The study runs in live mode on your machine: set `ENGINE_MODE=live` and `ANTHROPIC_API_KEY` in `.env` and run `docker compose up -d --build` first, so the worker and web run the current code and not an older image. Its reports then go to the VPS as a file.

1. `uv run python -m scripts.create_study` checks the 10 questions and prints the plan and the estimated total, about 231 USD (10 experiments of 1,420 runs). In live mode it creates nothing without `--yes-spend`. In replay mode it creates and queues the experiments right away.
2. `uv run python -m scripts.create_study --yes-spend` creates and queues the 10 experiments, and the worker runs them one at a time. About 231 USD is more than `MAX_DAILY_USD=40`, so the study pauses at the cap, and the experiments still in the queue pause too. To continue, press Resume on each paused experiment in `/admin` after 00:00 UTC, or sooner if you raise the cap for that day. If the script stops partway, the experiments it already printed are queued and spending: check `/admin` before you run it again.
3. Review each report. Run `uv run python -m scripts.create_study --publish ID ...` on the ones that pass the quality alerts (leaks above 2%, more than 5% of answers cut off, arms with fewer than half of their runs successful). They appear on `/study`.
4. Run `uv run python -m scripts.create_study --export ID ... --out data/study/reports.json` with all 10 ids, then commit `data/study/reports.json`. The repository is public: the experiments you didn't publish are exported unlisted, but their report links are in the file.
5. On the VPS, after `git pull` and `docker compose --profile prod up -d --build`, run `docker compose exec web python -m scripts.import_reports data/study/reports.json`.

## Production on a VPS

These steps need a server and a domain.

1. **Server:** a Hetzner CX22 (2 vCPUs, 4 GB of memory) with Ubuntu 24.04 and your SSH key.
2. **Domain:** point only an `A` record at the server's IPv4 address, with no `AAAA` record unless Docker's IPv6 is configured. Without it, every IPv6 visitor reaches the app through Docker's userland proxy with the same internal address. They would all share one rate-limit bucket (20 waitlist sign-ups per hour, 10 login attempts per minute), and anyone could lock the admin out.
3. **Docker and the code:**

   ```bash
   curl -fsSL https://get.docker.com | sh
   git clone https://github.com/butronand-png/answershed.git
   cd proyecto-final-fdd
   cp .env.example .env
   chmod 600 .env
   ```

4. **The production `.env`:** change these values.

   ```ini
   ENVIRONMENT=prod
   PRODUCT_NAME=<the public name>
   DOMAIN=<your domain>
   SECRET_KEY=<the output of: openssl rand -hex 32>
   ADMIN_PASSWORD=<the output of: openssl rand -base64 24>
   CONTACT_EMAIL=<the address that the privacy notice and the terms name>
   ANTHROPIC_API_KEY=<a NEW key, used only in production>
   ENGINE_MODE=live
   ```

   With `ENVIRONMENT=prod` the app refuses to start unless `SECRET_KEY` has 32 or more characters (and isn't the default), and `ADMIN_PASSWORD` and `CONTACT_EMAIL` are set. If you set `ALTCHA_HMAC_KEY`, it must also have 32 or more characters: use the output of `openssl rand -hex 32`. Left empty, it is derived from `SECRET_KEY`. The app sets no strength rule for the admin password, so generate it. A separate production key can be revoked without touching development. The spending caps apply here too.

5. **Start everything:** `docker compose --profile prod up -d --build`. Caddy gets the HTTPS certificate for `DOMAIN` by itself; ports 80 and 443 must be reachable. Without `DOMAIN` in `.env`, Caddy serves only localhost and the site doesn't answer on your domain.
6. **Load the data:**

   ```bash
   docker compose exec web python -m scripts.seed_domain_pool
   docker compose exec web python -m scripts.seed_feedback --yes --shipped "Export the report to PDF" --shipped "Measure a competitor's sources"
   docker compose exec web python -m scripts.import_reports data/study/reports.json
   ```

7. **Check it:** `curl -fsS https://<your domain>/healthz` prints `{"ok":true}`. `curl -sS -o /dev/null -D - https://<your domain>/` shows the response headers, including the ones Caddy adds. Then open the landing page, `/study` and one report in a browser.
8. **Cron:** add the backup and the purge below.

To update: `git pull`, then `docker compose --profile prod up -d --build`.

### Backups and the waitlist purge

Add both lines to root's crontab (`sudo crontab -e`), with the repository's real path:

```text
30 2 * * * /path/to/repo/scripts/purge_waitlist.sh >> /var/log/app-purge.log 2>&1
0 3 * * * /path/to/repo/scripts/backup.sh >> /var/log/app-backup.log 2>&1
```

- The purge runs first, so the night's backup no longer holds the expired entries. Besides the waitlist, it removes the email, the consent text and the hashed network address from feedback ideas sent more than 12 months ago (the idea stays) and deletes rejected ideas, with their votes, 30 days after they were sent. The 30 days count from the day the idea was sent, not from the day it was rejected, so an idea rejected more than 30 days after it was sent is deleted, with its votes, that same night. It also replaces the stored hash of each vote cast more than 12 months ago with a random value: the vote still counts, but that browser or network can then vote for the idea again. Each of the four statements writes its own dated line. When the purge fails, it writes a dated `purge FAILED (exit N)` line to `/var/log/app-purge.log`.
- `backup.sh` writes the dump to a temporary file and renames it only when `pg_dump` and `gzip` both succeed. A failed night leaves no new backup and writes a dated `backup FAILED (exit N)` line to `/var/log/app-backup.log`, even when the dump is killed without a message. Each backup is readable only by its owner, because it holds the waitlist's emails.
- It deletes the backups older than 7 days, as the privacy notice promises, before it takes the dump, so the deletion also happens on a night when the dump fails. Failed nights still use up the backups: after 7 failed nights in a row, none is left. Check both logs every few days with `grep FAILED /var/log/app-backup.log /var/log/app-purge.log`. It also deletes leftover `.app-backup.*` temporary files older than a day: a dump killed with `kill -9` leaves one, and it holds emails. These backups live on the same server, so they protect against mistakes, not against losing the server. A copy kept anywhere else must also be deleted after 7 days.

To restore a backup (this replaces everything in the database):

1. Restore with `web` and `worker` stopped, then start only `web`:

   ```bash
   docker compose stop web worker
   docker compose exec -T db psql -U app app -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public"
   gunzip -c /var/backups/app-YYYY-MM-DD.sql.gz | docker compose exec -T db psql -U app app -v ON_ERROR_STOP=1 -q
   docker compose start web
   ```

2. In `/admin`, cancel every queued, running or paused experiment that you don't want to run again. Cancel applies to those three states. When the worker starts, it resumes them, and it pays again for the runs made after the backup.
3. Redo the privacy deletions and rectifications that you answered after the backup's date (see "Privacy requests (ARCO)" below). Your replies from `CONTACT_EMAIL` are the record. Without this, people who asked to be deleted are back on the list and their emails are back on their ideas.
4. Only then start the worker: `docker compose start worker`.

The spending caps count only the runs that are in the database. Runs paid after the backup are gone from it, so they don't count toward that day's cap, and the real spend of that day can be above `MAX_DAILY_USD`.

### Security notes

- Only Caddy publishes ports to the internet (80 and 443). The web app (8000), Postgres (5432) and Redis (6379) are published on 127.0.0.1 only. Keep it that way.
- The web service gets `ANTHROPIC_API_KEY: ""` in `compose.yaml`, which overrides the key in `.env`: it faces the internet and never calls the API. Only the worker gets the key. Run the paid scripts (`probe_path_blocking`, `eval_extraction`) on your machine, not in the web container.
- `FORWARDED_ALLOW_IPS: "*"` in the web service lets uvicorn take the visitor's address from the `X-Forwarded-For` header that Caddy sets, replacing any value the visitor sent. That keeps the rate limits per visitor. Never publish the web port beyond 127.0.0.1, set `trusted_proxies` in the `Caddyfile` or put a CDN in front without revisiting `FORWARDED_ALLOW_IPS` first.
- Caddy adds `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, a `Content-Security-Policy` with only `frame-ancestors 'none'`, and `Referrer-Policy: no-referrer`. It refuses request bodies over 1 MB.
- The web app writes no access log: the Dockerfile starts uvicorn with `--no-access-log`, so the web app's logs hold no visitor's IP address. Caddy writes no access log either. Its `Caddyfile` filters its own log, which still records some failures, such as a visitor who closes the connection during a response: it deletes the request's address, port, headers and URL, and replaces any address and port in the error text. A `handle_errors` block keeps a 502 while `web` restarts out of that log. Don't add a `command:` to the web service in `compose.yaml`; it would drop that flag.
- In production the admin session cookie is sent only over HTTPS.

## Privacy requests (ARCO)

The privacy notice tells people to write to `CONTACT_EMAIL` to access, rectify or cancel their data, to oppose its use or to withdraw their consent. Run these commands on the VPS from the repository's directory. Emails are stored in lowercase.

Each command asks for the person's address, and for any new value, with `read` and hands it to psql as a variable, through stdin. Never paste an address into a double-quoted shell string: bash would run `$(...)` and backticks in it as root, and expand `$` in an address such as `ann$smith@example.com`. psql does not substitute variables in `-c`, so the SQL goes in through stdin. `:'email'` quotes the value for SQL. Type each value as it is, with no quotes or escapes: a company such as `Macy's` goes in as `Macy's`, and a crafted one can't run SQL. Don't edit the SQL; there is nothing in it to fill in.

**Access:**

```bash
read -r -p 'Email: ' email
docker compose exec -T db psql -U app app -v ON_ERROR_STOP=1 -v email="$email" <<'SQL'
SELECT email, company, consent_at FROM waitlist WHERE lower(email) = lower(:'email');
SQL
```

The row also holds the consent text they accepted and a hash of their IP address (never the address itself). `SELECT *` shows the whole row.

**Rectification:**

```bash
read -r -p 'Email: ' email
read -r -p 'New company (empty to remove it): ' company
docker compose exec -T db psql -U app app -v ON_ERROR_STOP=1 -v email="$email" -v company="$company" <<'SQL'
UPDATE waitlist SET company = NULLIF(:'company', '') WHERE lower(email) = lower(:'email');
SQL
```

An empty answer stores no company, which is how the app stores a sign-up without one.

```bash
read -r -p 'Email: ' email
read -r -p 'New email: ' new_email
docker compose exec -T db psql -U app app -v ON_ERROR_STOP=1 -v email="$email" -v new_email="$new_email" <<'SQL'
UPDATE waitlist SET email = lower(:'new_email') WHERE lower(email) = lower(:'email')
  AND NOT EXISTS (SELECT 1 FROM waitlist WHERE lower(email) = lower(:'new_email'));
SQL
```

`UPDATE 0` here means that the old address isn't on the list, or that the new one already is. Run the access command with each address to see which. The `NOT EXISTS` check is there on purpose: without it, an address that is already taken fails on the unique index, and Postgres writes the statement, with both addresses in it, to its log.

**Cancellation, opposition or withdrawal of consent:**

```bash
read -r -p 'Email: ' email
docker compose exec -T db psql -U app app -v ON_ERROR_STOP=1 -v email="$email" <<'SQL'
DELETE FROM waitlist WHERE lower(email) = lower(:'email');
SQL
```

**Feedback board ideas:** the privacy notice promises to delete the email of an idea when the person asks or withdraws their consent, and to keep the idea without it. Access:

```bash
read -r -p 'Email: ' email
docker compose exec -T db psql -U app app -v ON_ERROR_STOP=1 -v email="$email" <<'SQL'
SELECT id, title, status, created_at FROM feedback_idea WHERE lower(email) = lower(:'email');
SQL
```

Each idea also holds the consent text they accepted and a hash of their network address. To rectify an idea's text, edit it in `/admin/feedback`, or delete it there if it holds personal data. Cancellation, opposition or withdrawal of consent removes the email, the consent text and the hash from all their ideas:

```bash
read -r -p 'Email: ' email
docker compose exec -T db psql -U app app -v ON_ERROR_STOP=1 -v email="$email" <<'SQL'
UPDATE feedback_idea SET email = NULL, consent_text = NULL, ip_hash = NULL WHERE lower(email) = lower(:'email');
SQL
```

Run it together with the waitlist deletion above. Here `UPDATE N` is the number of ideas it changed.

psql answers `UPDATE 1` or `DELETE 1` when it found the entry, and `UPDATE 0` or `DELETE 0` when there was none. Deleted rows stay in the backups for up to 7 more days. Reply to the person by email from the `CONTACT_EMAIL` address, within the period the LFPDPPP sets. Entries are also deleted 12 months after consent, and the emails of ideas 12 months after they were sent, by `scripts/purge_waitlist.sh`.

## Data and licenses

- The code is MIT-licensed: see `LICENSE`.
- Our measurements (the reports, the study and the exported results) are licensed under CC BY 4.0.
- Third-party titles, URLs and snippets that appear in the data are excluded from that license.
- The site's fonts (SUSE, Funnel Sans and Geist Mono, latin woff2 only) are stored in `app/web/static/fonts/` and served from there. They are licensed under the SIL Open Font License 1.1, whose text and copyright lines are in `app/web/static/fonts/OFL.txt`.

## Course topics

How the project uses each unit of Fuentes de Datos (ITAM, fall 2026):

| Unit | Where it shows up |
|---|---|
| 1. Introduction | The whole project treats the web as a data source: which pages an AI assistant retrieves, and which of them change its answer. |
| 2. The data pipeline | An experiment is a pipeline (`app/pipeline.py`): baseline → arms built from the baseline (`app/arms.py`) → interventions → brand extraction (`app/extract.py`) → statistics (`app/stats.py`) → a report stored as JSON (`app/report.py`) → the web page and its CSV. The replay recording and the study's export and import move the data between machines. |
| 3. Computer architecture | Memory limits on Postgres, Redis, the web app and the worker so the stack fits a 4 GB server, a 1 MB limit on request bodies, and log rotation plus a 7-day backup window so the disk doesn't fill up. |
| 4. Free software and operating systems | Ubuntu on the server and an open-source stack (Python, FastAPI, Postgres, Redis, Caddy, Docker); the code is MIT-licensed. The container runs as an unprivileged user, and file permissions protect the secrets (`chmod 600 .env`) and the backups. |
| 5. The terminal and bash | `scripts/backup.sh` and `scripts/purge_waitlist.sh` (`set -euo pipefail`, pipes, `trap`, `mktemp`, `find`), cron, and every operation in this README. |
| 6. Regular expressions | Splitting the sources on commas and newlines (`app/inputs.py`, `app/domains.py`), checking domain labels (`_LABEL` in `app/domains.py`), normalizing brand names (`app/extract.py`), and checking waitlist emails (`EMAIL` in `app/web/public.py`) and report links (`TOKEN` in `app/web/report.py`). |
| 7. Git and GitHub | Work on branches, merged into `main` through pull requests; Emiliano's labels arrived in a pull request; `.gitignore` keeps `.env` out of the repository. |
| 8. Containers | `Dockerfile` (uv and an unprivileged user) and `compose.yaml`: five services, a healthcheck, named volumes, a `prod` profile for Caddy, restart policies, log rotation and memory limits. |
| 9. Python | uv with `pyproject.toml` and `uv.lock`; FastAPI, Jinja2, pydantic-settings, psycopg 3 and asyncio; pytest with fake clients (`tests/fakes.py`), so no test calls the real API. |
| 10. APIs | The Claude Messages API with the web search tool (`web_search_20260318`, with `blocked_domains` for each arm) and a forced tool (`record_brands`) for structured extraction, in `app/engine.py` and `app/extract.py`; retries on rate limits and overloads; our own endpoints (`/healthz`, `/r/{token}/runs.csv`). |
| 11. Computing and concurrency | asyncio with a semaphore and `gather` in `app/pipeline.py`; a rate limiter with a fixed one-minute window in Redis (`app/limiter.py`); the arq worker with its Redis queue, one job at a time, and a Postgres advisory lock for each experiment (`app/store.py`). |

## Team and evidence

- **André Butrón** builds the app: design, code, deployment and the paid runs.
- **Emiliano Millán** labeled by hand 120 of the 200 answers in `data/labels/muestra.csv`, following `data/labels/INSTRUCCIONES.md`, and delivered `data/labels/etiquetas_emiliano.csv` in a pull request; `scripts.eval_extraction` scores the extractor against it. He also reviews how brand names and their aliases are grouped (for example, "HubSpot CRM" and "HubSpot" count as one brand).
- **The evidence:** Emiliano's files in `data/labels/`, committed from his own GitHub account through a pull request.

## Limits

- It measures only Claude Haiku 5.5 through the API with web search, not the Claude apps or other AI assistants. A result for one model says little about another.
- With 100 runs per arm and 200 in the baseline, a 20-point change is detected roughly 8 to 10 times in 10 and a 15-point change roughly 4 to 9 times in 10, depending on the baseline rate and on how many sources are tested. A smaller effect can be real and still not show.
- Rates describe Claude with a block list. Every arm with web search sends one, so effects compare like with like, but the list itself changes the answers: in our validation on 13 December 2026, answers recommended 7.3 brands on average when the list blocked only example.com and 5.3 with no list, and the brand we tested appeared in 61 of 200 answers against 6 of 200. Read a report's rates against its baseline, not as how often Claude recommends a brand by default.
- Blocking a path (a source given as `host/path`) is still being verified with `scripts.probe_path_blocking`. Meanwhile every report measures the leaks in each arm and raises an alert above 2%.
- Answers change over time, so a measurement describes the day it was made.
- Brand extraction is itself a model call. The 120 hand-labeled answers are there to check it (target: F1 ≥ 0.9), but that comparison hasn't been run yet. The labeling sample interleaves the arms within each question, so rare arms are over-represented, and the F1 isn't weighted by how often each arm occurs.
- The MVP has no customer accounts, no payments and sends no email. The admin has a single password, and the waitlist has no double opt-in.

Every report and the study carry the same three notices: "Measures Claude Haiku 5.5 through the API with web search. It does not measure the Claude apps or other AI assistants." "AI outputs can be wrong, and they change over time." "These are measured effects, not guarantees. A source with no detectable effect may still matter at a larger sample size."

## Development and tests

```bash
uv sync
docker compose up -d db redis
uv run pytest -q
```

The tests use fake clients (`tests/fakes.py`) and never call the API. The database tests use a separate `app_test` database on the local Postgres, and they are skipped when Postgres isn't running. `TEST_DATABASE_URL` points them at another database. Never point it at `app`: the tests drop the schema of their database, with every table in it. They stop before connecting unless the database's name has `test` as one of its parts separated by `_`, such as `app_test` or `app_test_<label>`.

## Resumen en español

Proyecto final de Fuentes de Datos (ITAM, otoño 2026). Es una app web que mide qué fuentes cambian la recomendación de Claude Haiku 5.5 (por la API, con búsqueda web). Hace muchas veces la misma pregunta de compra, bloquea cada fuente por separado, junto con placebos que no deberían cambiar nada, y reporta el efecto de cada fuente con un intervalo y una etiqueta. Es para SaaS B2B retadoras que deciden dónde invertir su presupuesto de PR y de sitios de reseñas. Vende mediciones, no colocaciones. No está afiliada a Anthropic ni cuenta con su respaldo.

- **Cómo correrla:** `cp .env.example .env`, poner `ADMIN_PASSWORD`, correr `docker compose up --build` y abrir http://localhost:8000. El admin está en `/admin`.
- **Modos:** por omisión, `ENGINE_MODE=replay` repite una grabación (`data/replay/demo.jsonl` y `demo.json`) sin internet y sin gastar. `ENGINE_MODE=live` llama a la API con dos topes: `MAX_DAILY_USD=40` y `MAX_EXPERIMENT_USD=40`. Un experimento con 10 fuentes y el tamaño de venta (200 corridas de base y 100 por brazo) son 1,920 corridas, unos 31.4 USD. Los scripts que gastan piden `--yes-spend`. Para detener una corrida en vivo: `docker compose stop worker` y luego Cancel en el admin.
- **Arquitectura:** navegador → Caddy (solo en producción) → web (FastAPI) → Postgres. El worker de arq toma los experimentos de la cola en Redis y llama a la API de Claude o lee la grabación.
- **Producción:** un VPS Hetzner CX22 con Ubuntu 24.04, un `.env` de producción y `docker compose --profile prod up -d --build`. Caddy obtiene por sí mismo el certificado HTTPS. Cada noche, cron corre `scripts/purge_waitlist.sh` (borra de la lista de espera los registros con más de 12 meses de consentimiento, quita el correo, el texto de consentimiento y el hash de red de las ideas del tablero enviadas hace más de 12 meses, borra las rechazadas a los 30 días y cambia por un valor al azar el hash de los votos de más de 12 meses) y `scripts/backup.sh` (un respaldo comprimido que se guarda 7 días).
- **Tablero de feedback:** en `/feedback` cualquiera propone ideas, que se publican solo cuando el operador las aprueba en `/admin/feedback`, y vota con un voto por navegador. `scripts.seed_feedback --yes` carga las 8 ideas del equipo.
- **Sitio público:** además de la portada están `/compare` (cómo se compara con 10 herramientas de visibilidad y monitoreo en IA, cuánto cuesta un año de cada una y cuándo usar cuál) y `/why-answershed` (qué pregunta responde cada tipo de herramienta y cuándo no usarnos). Las fuentes viven en `app/web/static/fonts/` con su licencia OFL (`OFL.txt`); ninguna página pública pide nada a otro dominio.
- **Privacidad:** la sección "Privacy requests (ARCO)" trae los comandos exactos para atender los derechos ARCO.
- **Datos y licencias:** el código es MIT y nuestras mediciones son CC BY 4.0. Los títulos, URLs y fragmentos de terceros quedan excluidos.
- **Temas del curso:** la tabla "Course topics" ubica los 11 temas en el código. Por ejemplo: el pipeline en las fases del experimento, bash en los scripts de respaldo y purga, expresiones regulares en la validación de fuentes y correos, contenedores con Docker Compose, APIs con la API de Claude y su búsqueda web, y concurrencia con asyncio, el semáforo, el limitador de tasa y el worker.
- **Equipo:** André Butrón construye. Emiliano Millán etiquetó a mano 120 de las 200 respuestas de la muestra de extracción y revisa los alias de las marcas. La evidencia está en `data/labels/` y en su pull request.
- **Límites:** solo mide Claude Haiku 5.5 por la API, no las apps. Con 100 corridas por brazo y 200 en la línea base, un cambio de 20 puntos se detecta de 8 a 10 veces de cada 10 y uno de 15 puntos de 4 a 9 veces de cada 10, según la tasa base y cuántas fuentes se prueben. El bloqueo por ruta sigue en verificación. Las mediciones cambian con el tiempo.
