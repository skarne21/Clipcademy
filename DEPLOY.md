# Deploying ClipCademy

Everything runs in one Docker container (US-35):
- the student app;
- the teacher page (`/teach.html`);
- the class page (`/class.html`);
- the existing biology study app;
- the background worker that makes clips (Gemini → ElevenLabs → Remotion).

You only need to provide **three settings** and **a disk**.

## The three settings

| Variable | What it is | Where to get it |
| --- | --- | --- |
| `GEMINI_API_KEY` | Reads uploaded notes and writes clip scripts and quiz questions | https://aistudio.google.com/apikey |
| `ELEVENLABS_API_KEY` | Voices each clip and times the captions | https://elevenlabs.io → Profile → API keys (needs *Text to Speech* and *Voices: read*) |
| `CLIPCADEMY_TEACHER_TOKEN` | The password teachers type on `/teach.html` | Make one up: a long random string, e.g. from `openssl rand -hex 16` |

**Optional settings:**
- `GEMINI_MODEL`: default `gemini-pro-latest`, the alias Google keeps pointed at its newest Pro model.
- `PORT`: default `8000`.
- The biology study app's existing settings (`CLIPCADEMY_BUILD_IDS`, `CLIPCADEMY_ADMIN_TOKEN`, `CLIPCADEMY_VIDEO_PREVIEW`) work as before.

## The disk

Mount persistent storage at **`/data`**. It holds:
- the course database;
- uploaded notes;
- rendered course videos;
- the study database.

Without a disk, all of that is lost when the container restarts.

## Run it on your laptop

Put the three settings in `video/.env` (git-ignored, never copied into the image), one per line. Quotes are fine:

```sh
GEMINI_API_KEY="..."
ELEVENLABS_API_KEY="..."
CLIPCADEMY_TEACHER_TOKEN="..."
```

```sh
docker build -t clipcademy .
docker run -p 8000:8000 -v clipcademy-data:/data --env-file video/.env clipcademy
```

Then open:
- http://localhost:8000/ and sign in as a teacher with your teacher password (the biology study app is at `/index.html`);
- the class link the teacher page shows, for students.

**Without Docker:**
```sh
cd web && npm ci && npm run build && cd ..
cd video/remotion && npm ci && cd ../..
GEMINI_API_KEY=... CLIPCADEMY_TEACHER_TOKEN=... python3 learning/server.py
```
In this mode the keys can also live in `video/.env`.

## Put it online

Any host that runs a Docker image **and** gives it a persistent disk works:

| Host | How |
| --- | --- |
| **Railway** | New project → Deploy from GitHub repo (it finds the Dockerfile) → Variables: the three settings → Add a Volume mounted at `/data`. |
| **Render** | New Web Service → this repo, runtime Docker → Environment: the three settings → Disks: mount path `/data`. Choose an instance with at least 2 GB RAM. |
| **Fly.io** | `fly launch` (uses the Dockerfile) → `fly volumes create clipcademy_data` → mount it at `/data` in `fly.toml` → `fly secrets set GEMINI_API_KEY=... ELEVENLABS_API_KEY=... CLIPCADEMY_TEACHER_TOKEN=...` |
| **Any VM** (Google Compute Engine, AWS Lightsail, DigitalOcean) | Install Docker, then run the `docker run` command above with `-p 80:8000 --restart unless-stopped`. |

**Sizing:**
- Rendering runs headless Chrome, so use at least **2 GB RAM**; 1 vCPU is enough.
- One 25-second clip takes about 12 s on a laptop and will be slower on a small server.
- The worker makes one course's clips at a time.

**Why not PythonAnywhere:** the free plan can't run Node or Chrome, so it can't render. You can keep the old PythonAnywhere site for the biology study and run this container for the course platform.

## What a customer does

1. **Teacher:** opens the home page (`/`), signs in with the teacher password and creates a course.
2. **Teacher:** uploads notes (PDF, .txt or .md, up to 18 MB each) and presses **Make clips**.
3. **The worker:** Gemini plans and writes clips and questions, ElevenLabs voices them and Remotion renders them. The page shows progress, typically a few minutes.
4. **Teacher:** reviews the **private draft**. The page lists what each topic contains and any gaps (a missing follow-up clip, a question without a source). The teacher watches every clip, checks every question and every source quote (PDF quotes by hand, against the cited page), then either **publishes** it with their name, or **rejects** it with a reason. Students never see a draft. If a newer draft replaced the one on screen, publish and reject are refused and the page asks the teacher to review the new one. Each decision records the reviewer, the checklist, any corrections, the review time, and the time from upload to decision.
5. **Teacher:** shares the class link once a draft is published. The previously published class stays live while a new draft is made and reviewed, and after a draft is rejected.
6. **Students:** open the class link (or type the 6-character class code on the home page) and answer each topic's question **from memory first**. A short lesson clip is optional from the question screen and returns to the same question with the chosen answer and confidence still selected. A wrong answer shows feedback on the chosen answer, then a short follow-up clip for that mistake and a new question; missing the same idea again plays a second, differently explained clip. After two follow-ups the topic ends in **Needs review** with the key points to go over. If a clip can't play, the page says **Clip unavailable**, shows the explanation as text, and keeps the next question available.

## Costs

Rough figures; check current prices.
- **ElevenLabs:** about 350 credits per clip (about $0.05).
- **Gemini:** one call to plan the course, one per clip and one per topic for questions, plus a retry for anything that fails the checks.
- **Hosting:** a 2 GB container or VM, typically about $5–25 a month depending on the provider.
- **Remotion:** free for individuals and companies of up to 3 people; larger companies need a licence (remotion.dev/license).

## Limits to know

- **One shared teacher password:** there are no individual teacher accounts.
- **Students are anonymous:** there are no student accounts. The server holds each browser session's grading state and the page re-reads it on load, but the session lives in that browser: clearing site data or switching device starts over, and the class page says so.
- **Five scene types:** steps, compare, flow, term, myth/fact. Subjects that need real diagrams (circuits, maps, anatomy) would need new scene types.
- **Review is a person's job:** the automated checks catch missing pieces and unquoted sources, not factual errors. Only the teacher's review stands between a generated draft and students.
- **One machine:** the worker runs inside the web container. For many teachers at once, run more workers or move rendering to a job service (Cloud Run Jobs, Remotion Lambda).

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
- `preflight.py` checks the pages, that teacher routes need the password, the class route, every published clip with a byte-range request, every caption file, and (with `--data`) that the data folder exists, is writable, holds the database and has free space. Each failure prints what to do. It never prints keys or the teacher password.
- `e2e/showcase.mjs` walks the visitor path on that server at 320 px width with reduced motion: question first, wrong answer, feedback, follow-up clip (it must load), fresh retry, next question.
- Record the commit SHA, deployed URL, build ID, class code and smoke result with `python3 learning/release_record.py` (see [planning/RELEASE_RUNBOOK.md](planning/RELEASE_RUNBOOK.md)).

## Backups and restore

`learning/backup.py` snapshots the databases (with SQLite's online backup) and all course media into one archive, and restores it into a new folder with a hash and integrity check. Steps, the restore rehearsal and the release record are in [planning/RELEASE_RUNBOOK.md](planning/RELEASE_RUNBOOK.md).
