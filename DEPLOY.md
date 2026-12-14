# Deploying ClipCademy

Everything runs in one Docker container (US-35):
- the current account-based React app (`/app.html`);
- legacy teacher and class pages (`/teach.html`, `/class.html`);
- the existing biology study app;
- the background worker that makes clips (Gemini → ElevenLabs → Remotion).

Provide the AI provider keys, an explicit browser-origin allowlist, a persistent disk, and transactional email for
account verification and sign-in. `CLIPCADEMY_TEACHER_TOKEN` is optional and only enables the legacy shared-password
pages; current teachers and students use UVA accounts.

## Core settings

| Variable | What it is | Where to get it |
| --- | --- | --- |
| `GEMINI_API_KEY` | Reads uploaded notes and writes clip scripts and quiz questions | https://aistudio.google.com/apikey |
| `ELEVENLABS_API_KEY` | Voices each clip and times the captions | https://elevenlabs.io → Profile → API keys (needs *Text to Speech* and *Voices: read*) |
| `CLIPCADEMY_TEACHER_TOKEN` | Optional legacy password for `/teach.html` and `/class.html`; omit it after account cutover | Make one up only if legacy pages are still needed |
| `CLIPCADEMY_ALLOWED_ORIGINS` | Exact browser origins allowed to use teacher APIs | Comma-separated origins such as `https://clips.example.edu`; no paths or wildcard |

Configure account email delivery with `CLIPCADEMY_EMAIL_MODE=mailjet` or `ses`, `CLIPCADEMY_PUBLIC_URL`, and the
provider credentials below in [Final refresh account email](#final-refresh-account-email). Local development defaults
to file-backed email under `/data/emails`; the app is not usable for new sign-ins until the verification link and code
are delivered or read from that local outbox.

**Optional settings:**
- `GEMINI_MODEL`: defaults to the pinned pilot model `gemini-3.8-flash`; moving aliases are rejected.
- `PORT`: default `8000`.
- `CLIPCADEMY_COST_CAP_USD`: per-generation estimate cap; defaults to `$5.00`.
- `CLIPCADEMY_GEMINI_INPUT_USD_PER_MILLION`, `CLIPCADEMY_GEMINI_OUTPUT_USD_PER_MILLION`, and `CLIPCADEMY_TTS_USD_PER_1000_CHARS`: pricing snapshot overrides for preflight estimates.
- The biology study app's existing settings (`CLIPCADEMY_BUILD_IDS`, `CLIPCADEMY_ADMIN_TOKEN`, `CLIPCADEMY_VIDEO_PREVIEW`) work as before.

## The disk

Mount persistent storage at **`/data`**. It holds:
- the course database;
- uploaded notes;
- rendered course videos;
- the study database.

Without a disk, all of that is lost when the container restarts.

## Run it on your laptop

Put the AI keys and local origin in `video/.env` (git-ignored, never copied into the image), one per line. Quotes are fine:

```sh
GEMINI_API_KEY="..."
ELEVENLABS_API_KEY="..."
CLIPCADEMY_ALLOWED_ORIGINS="http://localhost:8000"
```

```sh
docker build -t clipcademy .
docker run --cpus=2 --memory=4g --memory-swap=4g -p 8000:8000 -v clipcademy-data:/data --env-file video/.env clipcademy
```

Then open **http://localhost:8000/app.html** and create a UVA teacher account. Local verification links and sign-in
codes are in `/data/emails/`. The biology study app remains at `/index.html`; the legacy shared-token teacher flow is at
`/teach.html` only when `CLIPCADEMY_TEACHER_TOKEN` is configured.

**Without Docker:**
```sh
cd web && npm ci && npm run build && cd ..
cd video/remotion && npm ci && cd ../..
GEMINI_API_KEY=... ELEVENLABS_API_KEY=... python3 learning/server.py
```
The current React app uses UVA accounts and local file-backed email by default. Read verification links and sign-in
codes from the data folder's `emails/` directory. Set `CLIPCADEMY_TEACHER_TOKEN` only when exercising the legacy
shared-password pages. Provider keys can also live in `video/.env`.

## Put it online

Any host that runs a Docker image **and** gives it a persistent disk works:

| Host | How |
| --- | --- |
| **Railway** | New project → Deploy from GitHub repo (it finds the Dockerfile) → set the core variables above and the chosen email provider settings → Add a Volume mounted at `/data`; set memory and CPU limits at the service level. |
| **Render** | New Web Service → this repo, runtime Docker → set the core variables above and the chosen email provider settings → Disks: mount path `/data`. Choose an instance with at least 4 GB RAM. |
| **Fly.io** | `fly launch` (uses the Dockerfile) → `fly volumes create clipcademy_data` → mount it at `/data` in `fly.toml` → set the provider keys, email settings, and exact `CLIPCADEMY_ALLOWED_ORIGINS` with `fly secrets set`. Add the legacy teacher token only if legacy pages are still used. |
| **Any VM** (Google Compute Engine, AWS Lightsail, DigitalOcean) | Install Docker, then run the `docker run` command above with `-p 80:8000 --restart unless-stopped`. |

**Sizing:**
- Rendering runs headless Chrome. The renderer has a 300-second subprocess deadline; the host must also enforce memory and CPU limits. Use at least **4 GB RAM** and 2 vCPUs for a pilot container. Without a container/cgroup memory limit, the app cannot cap Chromium's memory use itself.
- One 25-second clip takes about 12 s on a laptop and will be slower on a small server.
- The worker makes one course's clips at a time.

**Why not PythonAnywhere:** the free plan can't run Node or Chrome, so it can't render. You can keep the old PythonAnywhere site for the biology study and run this container for the course platform.

### A VM behind Caddy (how clipcademy.me runs)

An Azure for Students VM (Ubuntu 24.04, 2 vCPU / 4 GB, static public IP), Docker for the app and
[Caddy](https://caddyserver.com) in front of it for automatic HTTPS. The same steps work on any Ubuntu VM.

1. **DNS:** an `A` record for `@` pointing at the VM's IP (delete any GitHub Pages `A` records) and a `www` CNAME
   to the bare domain.
2. **Firewall:** allow inbound TCP `80,443` (destination ports) and SSH. Port 8000 stays closed; Caddy reaches the
   app on `127.0.0.1`.
3. **Settings file** `~/clipcademy.env` on the VM, one `KEY=value` per line and **no quotes**: `docker --env-file`
   keeps quotes as part of the value. Besides the provider keys and the email settings below, set:
   - `CLIPCADEMY_PUBLIC_URL=https://your.domain` and
     `CLIPCADEMY_ALLOWED_ORIGINS=https://your.domain,https://www.your.domain`;
   - `CLIPCADEMY_ADMIN_TOKEN` (`openssl rand -hex 24`);
   - `CLIPCADEMY_TRUSTED_PROXIES=172.17.0.1`: Caddy reaches the container through Docker's bridge, so without
     this every visitor looks like `172.17.0.1` and they all share one set of sign-in and generation limits.
     For requests from a listed proxy the app uses the last `X-Forwarded-For` address, which Caddy sets.
4. **Code:** copy the working tree from your machine (no need for the VM to reach a private repo):
   `rsync -az -e "ssh -i KEY.pem" --exclude .git --exclude node_modules --exclude .env --exclude /data ./ azureuser@IP:~/clipcademy/`
   (macOS's rsync has no `--info=progress2`; use `--stats`). Add the other excludes from `.dockerignore` to keep
   the copy small, anchored with a leading `/` so `learning/data` is still copied.
5. **Install, build, run:**

   ```sh
   sudo apt-get update && sudo apt-get install -y docker.io caddy
   sudo docker build -t clipcademy ~/clipcademy
   sudo docker run -d --name clipcademy --restart unless-stopped -p 127.0.0.1:8000:8000 \
     -v clipcademy-data:/data --env-file ~/clipcademy.env clipcademy
   ```

6. **HTTPS** in `/etc/caddy/Caddyfile`, then `sudo systemctl reload caddy`:

   ```
   your.domain {
   	redir / /app.html
   	reverse_proxy 127.0.0.1:8000
   }
   www.your.domain {
   	redir https://your.domain{uri} permanent
   }
   ```

7. **Record the source-check evaluation** on the new database. Clip generation refuses to start
   (`PREFLIGHT_FAILED`, logged as `generation_preflight_failed … RuntimeError`) until `eval_runs` holds a passing
   run for the exact model and prompt versions (see `video/course/EVALUATION.md`). It makes no provider calls:

   ```sh
   sudo docker exec -w /app clipcademy python3 video/course/eval_source.py \
     video/course/eval/biology-lectures-19-22-golden-v1.json --db /data/courses.db \
     --model-id gemini-3.8-flash --prompt-version v2.1-2026-11-19+v2.1-2026-11-19 \
     --release-id biology-L19-L22-source-check-v1
   ```

8. **Demo class for visitors (code `TRYME2`).** Sign up on the site as a teacher with a `@virginia.edu` address and
   confirm the email, then put the seeded demo unit in a class owned by that account. Students sign in, enter
   `TRYME2` and get the demo unit. Rerun it to reset the demo; the class and its students stay.

   ```sh
   sudo docker exec -w /app clipcademy python3 learning/demo.py reset --data /data \
     --reviewer "Name of the person who checked the sample" --teacher-email you@virginia.edu
   ```

**Updating:** rsync again, then rebuild and replace the container. The `clipcademy-data` volume keeps accounts,
classes and videos. Changing `~/clipcademy.env` also needs the container replaced, because `docker restart`
keeps the old environment.

```sh
sudo docker build -t clipcademy ~/clipcademy && sudo docker rm -f clipcademy && sudo docker run -d --name clipcademy \
  --restart unless-stopped -p 127.0.0.1:8000:8000 -v clipcademy-data:/data --env-file ~/clipcademy.env clipcademy
```

**Cost:** the cheapest 4 GB size offered to student subscriptions was about $59/month, so $100 of credit lasts
under two months if the VM runs all the time. Stop the VM (or use Auto-shutdown) between uses; a static IP keeps
the address.

## What a customer does

1. **Teacher:** opens `/app.html`, creates and verifies a UVA account, signs in, and creates a class.
2. **Teacher:** adds a unit, uploads notes (PDF, .txt or .md, up to 18 MiB each and 24 MiB combined; PDFs are limited to 100 pages), reviews the proposed outline, and starts generation.
3. **The worker:** Gemini plans and writes clips and questions, ElevenLabs voices them and Remotion renders them. The page shows progress, typically a few minutes.
4. **Teacher:** reviews the **private draft**. The teacher checks every clip, question and source quote (PDF quotes by hand, against the cited page), then publishes it with their name or rejects it with a reason. Students never see a draft, and the previously approved version stays live until approval succeeds. Each decision records the reviewer and review evidence.
5. **Teacher:** shares the class link. Approved units become visible to students who joined the class; a rejected or pending replacement does not remove the last approved version.
6. **Students:** create and verify UVA accounts, open the class link (or enter the 6-character class code), and answer each topic's question **from memory first**. A short lesson clip is optional. A wrong answer shows feedback and a targeted follow-up clip, then a fresh retry; after two follow-ups the topic ends in **Needs review**. If a clip can't play, the page offers text and keeps the next question available. Progress follows the signed-in student across devices.

## Costs

Rough figures; check current prices.
- **ElevenLabs:** about 350 credits per clip (about $0.05).
- **Gemini:** one call to plan the course, one per clip and one per topic for questions, plus a retry for anything that fails the checks.
- **Hosting:** a 2 GB container or VM, typically about $5–25 a month depending on the provider.
- **Remotion:** free for individuals and companies of up to 3 people; larger companies need a licence (remotion.dev/license).

## Limits to know

- **Current app:** teachers and students use verified UVA accounts, and student progress is tied to the account. The legacy `/teach.html` and `/class.html` pages retain the shared teacher token and anonymous browser-session behavior until cutover is complete.
- **Five scene types:** steps, compare, flow, term, myth/fact. Subjects that need real diagrams (circuits, maps, anatomy) would need new scene types.
- **Review is a person's job:** the automated checks catch missing pieces and unquoted sources, not factual errors. Only the teacher's review stands between a generated draft and students.
- **One machine:** the worker runs inside the web container. For many teachers at once, run more workers or move rendering to a job service (Cloud Run Jobs, Remotion Lambda).
- **Manual PDF source review:** PDF excerpts cannot be verified by exact text matching in the upload handler; the teacher must compare them with the uploaded PDF before publishing. An automated source match is not a factual review.
- **Host-enforced memory:** the application bounds renderer runtime but relies on Docker/cgroup or hosting-platform limits to bound memory and CPU consumption.
- **Evaluation labels:** the source evaluation runner requires 30–50 real teacher verdicts from the pilot lecture. No verdicts are prefilled; use `video/course/eval_source.py` to score a completed dataset and persist its result.

## Showcase demo

A fixed sample class for visitors, seeded from the biology clips already in the repository. It makes **no Gemini or ElevenLabs call** and needs no API keys. Use a separate, demo-only data folder so visitor activity never touches real classes.

```sh
cd web && npm ci && npm run build && cd ..
python3 learning/demo.py reset --data /data-demo --reviewer "Name of the person who reviewed the sample content"
CLIPCADEMY_DATA=/data-demo CLIPCADEMY_TEACHER_TOKEN=... python3 learning/server.py
python3 learning/preflight.py --url http://localhost:8000 --code TRYME2 --data /data-demo --json smoke.json
cd web && APP=http://localhost:8000 node e2e/showcase.mjs
```

- `demo.py reset` deletes and re-seeds **only** the demo course (`showcase_demo`, class code `TRYME2` by default; `--code` picks another). Run it between visitors or at the start of the session. It refuses to run without `--reviewer`, because the class is presented as teacher-reviewed. The biology content audit (`Context/content-audit.csv`) still has rows pending review, so the named reviewer must actually check the sample before the showcase.
- `preflight.py` checks the pages, that legacy teacher routes enforce their configured lock, the class route, every published clip with a byte-range request, every caption file, and (with `--data`) that the data folder exists, is writable, holds the database and has free space. Each failure prints what to do. It never prints keys or the teacher password.
- `e2e/showcase.mjs` walks the visitor path on that server at 320 px width with reduced motion: question first, wrong answer, feedback, follow-up clip (it must load), fresh retry, next question.
- Record the commit SHA, deployed URL, build ID, class code and smoke result with `python3 learning/release_record.py` (see [planning/RELEASE_RUNBOOK.md](planning/RELEASE_RUNBOOK.md)).

## Backups and restore

`learning/backup.py` snapshots the databases (with SQLite's online backup) and all course media into one archive, and restores it into a new folder with a hash and integrity check. Steps, the restore rehearsal and the release record are in [planning/RELEASE_RUNBOOK.md](planning/RELEASE_RUNBOOK.md).

## Final refresh migration rehearsal

Use an offline backup of the course database and its associated media. Create and verify the destination teacher
account on the rehearsal copy before running the import.

```sh
python learning/migrate_refresh.py /path/to/copy/courses.db --teacher-email teacher@virginia.edu --class-name "Imported courses"
```

The import places unowned courses in one class for the named teacher. It preserves course IDs, draft and approval
records, and legacy browser session rows. It creates no student memberships or account progress. Repeating the
command with the same teacher and class name imports only newly eligible courses. Verify that the teacher can open
the imported units and that class members can access approved content before scheduling the live cutover.

Keep the pre-migration backup available for rollback. The shared teacher password retirement still depends on
successful account, migration, and cutover acceptance.

## Final refresh account email

Local development writes account messages to the mounted data directory's `emails/` folder. For staging or
production, [Mailjet Free](https://www.mailjet.com/pricing/) includes SMTP delivery for up to 200 emails per
day and 6,000 per month.

1. Create a Mailjet Free account and [validate a sender address or domain](https://documentation.mailjet.com/hc/en-us/articles/37251169295003--Quick-Start-with-Mailjet).
   Use an address you control and have permission to send from. For a `no-reply@` address, add the domain under
   **Account settings → Domains and senders**, publish its ownership TXT record plus SPF and DKIM (and a DMARC
   record such as `v=DMARC1; p=none;` at `_dmarc`), and make sure the domain shows **Active**, not **Pending**.
   While it is Pending, Mailjet accepts mail over SMTP (`250 OK queued`) and then sends nothing: the app logs no
   error and Mailjet's counters stay at 0. A domain keeps exactly one SPF record; Namecheap's "Email Forwarding"
   mail setting adds a second one, so switch it to "No Email Service".
2. In Mailjet, open **Account settings → SMTP and SEND API settings** to get the API key and secret key.
3. Set the following values in your host's deployment environment and restart ClipCademy.

- `CLIPCADEMY_EMAIL_MODE=mailjet`
- `CLIPCADEMY_PUBLIC_URL` with the app's HTTPS origin
- `CLIPCADEMY_MAILJET_FROM` with your verified sender address
- `CLIPCADEMY_MAILJET_API_KEY` and `CLIPCADEMY_MAILJET_SECRET_KEY` with the Mailjet SMTP credentials

The deployment host must allow outbound SMTP on port 587. Mailjet delivery uses STARTTLS and disables open and
click tracking. The email links open `/app.html#/verify?token=…` and `/app.html#/reset?token=…`; the React pages
submit the token to the account API. A confirmation link still confirms if opened again before it expires,
because UVA's mail (Microsoft Safe Links) opens links before the person does; reset links stay single-use. New
sending domains can take a few minutes to reach Microsoft 365 inboxes while they are scanned.

Existing AWS SES deployments can use `CLIPCADEMY_EMAIL_MODE=ses` with `CLIPCADEMY_PUBLIC_URL`,
`CLIPCADEMY_SES_REGION`, `CLIPCADEMY_SES_FROM`, `CLIPCADEMY_SES_SMTP_USER`, and
`CLIPCADEMY_SES_SMTP_PASSWORD`. If SES is in its sandbox, verify the test recipient as well.

## Final refresh release checks

1. Set the site's HTTPS origin in `CLIPCADEMY_ALLOWED_ORIGINS` and `CLIPCADEMY_PUBLIC_URL`. Confirm that the
   React build consumes the [refresh API handoff](planning/FINAL_REFRESH_API_HANDOFF.md).
2. On staging, verify the named teacher's account and a student test account using the configured sender.
   Exercise password reset and sign-out. Treat successful file-outbox testing as local evidence only.
3. Rehearse the migration with the teacher account and a copy of the database and media. Walk through class
   joining, outline approval, generation, review, publication, student progress, and an approved replacement.
   Review a representative clip from each style, including provider voice access and captions.
4. After the walkthrough passes, remove `CLIPCADEMY_TEACHER_TOKEN` from the refresh deployment and restart it.
   Verify that the old shared login is disabled and a verified teacher can still manage owned classes.
   Record the credential-free API checks with:

   ```sh
   python learning/preflight.py --refresh --url https://your-staging-host --json release-evidence/refresh-cutover.json
   ```

   This command checks the refresh API and the shared-login state. Store the staging browser and email delivery results
   separately with the release evidence.
