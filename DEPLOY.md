# Deploying ClipCademy

Everything runs in one Docker container (US-35):
- the student app;
- the teacher page (`/teach.html`);
- the class page (`/class.html`);
- the existing biology study app;
- the background worker that makes clips (Gemini → ElevenLabs → Remotion).

Provide the provider keys, teacher password, an explicit browser-origin allowlist, and a persistent disk.

## The three settings

| Variable | What it is | Where to get it |
| --- | --- | --- |
| `GEMINI_API_KEY` | Reads uploaded notes and writes clip scripts and quiz questions | https://aistudio.google.com/apikey |
| `ELEVENLABS_API_KEY` | Voices each clip and times the captions | https://elevenlabs.io → Profile → API keys (needs *Text to Speech* and *Voices: read*) |
| `CLIPCADEMY_TEACHER_TOKEN` | The password teachers type on `/teach.html` | Make one up: a long random string, e.g. from `openssl rand -hex 16` |
| `CLIPCADEMY_ALLOWED_ORIGINS` | Exact browser origins allowed to use teacher APIs | Comma-separated origins such as `https://clips.example.edu`; no paths or wildcard |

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

Put the three settings in `video/.env` (git-ignored, never copied into the image), one per line. Quotes are fine:

```sh
GEMINI_API_KEY="..."
ELEVENLABS_API_KEY="..."
CLIPCADEMY_TEACHER_TOKEN="..."
CLIPCADEMY_ALLOWED_ORIGINS="http://localhost:8000"
```

```sh
docker build -t clipcademy .
docker run --cpus=2 --memory=4g --memory-swap=4g -p 8000:8000 -v clipcademy-data:/data --env-file video/.env clipcademy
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
| **Railway** | New project → Deploy from GitHub repo (it finds the Dockerfile) → set all four required variables → Add a Volume mounted at `/data`; set memory and CPU limits at the service level. |
| **Render** | New Web Service → this repo, runtime Docker → set all four required variables → Disks: mount path `/data`. Choose an instance with at least 4 GB RAM. |
| **Fly.io** | `fly launch` (uses the Dockerfile) → `fly volumes create clipcademy_data` → mount it at `/data` in `fly.toml` → set the provider keys, teacher token, and exact `CLIPCADEMY_ALLOWED_ORIGINS` with `fly secrets set`. |
| **Any VM** (Google Compute Engine, AWS Lightsail, DigitalOcean) | Install Docker, then run the `docker run` command above with `-p 80:8000 --restart unless-stopped`. |

**Sizing:**
- Rendering runs headless Chrome. The renderer has a 300-second subprocess deadline; the host must also enforce memory and CPU limits. Use at least **4 GB RAM** and 2 vCPUs for a pilot container. Without a container/cgroup memory limit, the app cannot cap Chromium's memory use itself.
- One 25-second clip takes about 12 s on a laptop and will be slower on a small server.
- The worker makes one course's clips at a time.

**Why not PythonAnywhere:** the free plan can't run Node or Chrome, so it can't render. You can keep the old PythonAnywhere site for the biology study and run this container for the course platform.

## What a customer does

1. **Teacher:** opens the home page (`/`), signs in with the teacher password and creates a course.
2. **Teacher:** uploads at most two notes (PDF, .txt or .md, up to 18 MiB each and 24 MiB combined; PDFs are limited to 100 pages) and presses **Make clips**.
3. **The worker:** Gemini plans and writes clips and questions, ElevenLabs voices them and Remotion renders them. The page shows progress, typically a few minutes.
4. **Teacher:** reviews the private draft, checks its questions and source quotes (PDF quotes require checking against the uploaded pages), then explicitly publishes it. The previously approved version stays live until approval succeeds.
5. **Students:** open the class link (or type the 6-character class code on the home page), watch a topic's clips and answer its questions from memory. As in the biology app, a wrong answer plays a short follow-up clip for that mistake and then a new question; missing the same idea again plays a second, differently explained clip. After two follow-ups the topic ends in **Needs review** with the key points to go over.

## Costs

Rough figures; check current prices.
- **ElevenLabs:** about 350 credits per clip (about $0.05).
- **Gemini:** one call to plan the course, one per clip and one per topic for questions, plus a retry for anything that fails the checks.
- **Hosting:** a 2 GB container or VM, typically about $5–25 a month depending on the provider.
- **Remotion:** free for individuals and companies of up to 3 people; larger companies need a licence (remotion.dev/license).

## Limits to know

- **One shared teacher password:** there are no individual teacher accounts.
- **Students are anonymous:** there are no student accounts. Each topic's progress is saved in that browser only, so it doesn't follow a student to another device.
- **Five scene types:** steps, compare, flow, term, myth/fact. Subjects that need real diagrams (circuits, maps, anatomy) would need new scene types.
- **Manual PDF source review:** PDF excerpts cannot be verified by exact text matching in the upload handler; the teacher must compare them with the uploaded PDF before publishing. An automated source match is not a factual review.
- **One machine:** the worker runs inside the web container. For many teachers at once, run more workers or move rendering to a job service (Cloud Run Jobs, Remotion Lambda).
- **Host-enforced memory:** the application bounds renderer runtime but relies on Docker/cgroup or hosting-platform limits to bound memory and CPU consumption.
- **Evaluation labels:** the source evaluation runner requires 30–50 real teacher verdicts from the pilot lecture. No verdicts are prefilled; use `video/course/eval_source.py` to score a completed dataset and persist its result.
