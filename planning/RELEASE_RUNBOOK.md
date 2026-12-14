# Release and recovery runbook

**Owner:** Team Member B (work package B4), with Team Member A on deployment checks. **Status:** the automated parts
below run in CI on every push. The parts marked **needs a person** have not been done yet; a release record lists them
as `needs a person` until someone records a result.

## 1. Before a release

1. Before any real student invitation, complete and approve [`PILOT_PRIVACY_GATE.md`](PILOT_PRIVACY_GATE.md). This is
   a human release gate; CI passing or a seeded demo does not satisfy it.
2. CI is green on the commit: Python tests (including the restore rehearsal and the grading transition table in
   `learning/test_release.py`), the React Vitest suite, the React browser journey against the offline-provider server,
   the legacy browser smoke tests, the web build, and the **showcase gate**. CI uploads `release-evidence/` with
   `record.json`, `record.md` and `smoke.json`.
3. Back up the live data folder (section 3) and keep the archive off the data volume.
4. Deploy a build with a unique build ID (`CLIPCADEMY_BUILD_ID`, also listed in `CLIPCADEMY_BUILD_IDS` for the study
   app's event check).
5. Run the preflight against the deployed URL, on the server so the storage checks run:

   ```sh
   python3 learning/preflight.py --url https://<host> --code <class code> --data /data --json smoke.json
   ```

   It checks pages, the teacher lock, the class route, **every** published clip with a byte-range request and every
   caption file, and disk. The historical 0/35 deployed-media failure is the case this check exists for.
6. **Needs a person:** one full teacher flow (create, upload, generate, review, reject, regenerate, publish) and one full
   student flow on the deployed build, and the real-phone checks in section 5. For a real-student pilot, link the
   completed privacy gate and record its approval in the release evidence.
7. Write the release record:

   ```sh
   python3 learning/release_record.py --out release/<date>-record --smoke smoke.json \
     --build-id <id> --deployed-url https://<host> --gate ci=success \
     --human privacy_gate_approved="pass: <reviewer>, <date>, <evidence path>" \
     --human deployed_teacher_flow="pass: <name>, <date>" ...
   ```

   `releasable` is `yes` only if every automated gate passed, the smoke check passed, and every human gate was
   recorded as passed. Do not record a gate as passed if it was skipped, a phone was not used, or the host was not
   checked.

If a migration or the smoke check fails: stop new student sessions, restore the previous app build, database and media
**together** (section 3), and record the incident in the release record.

## 2. Showcase day

Use a demo-only data folder, never the pilot one.

```sh
python3 learning/demo.py reset --data /data-demo --reviewer "<person who reviewed the sample content>"
CLIPCADEMY_DATA=/data-demo CLIPCADEMY_TEACHER_TOKEN=<demo password> python3 learning/server.py
python3 learning/preflight.py --url http://<station> --code TRYME2 --data /data-demo --json smoke.json
cd web && APP=http://<station> node e2e/showcase.mjs
```

Reset between visitor groups with the same `demo.py reset` command; it removes and re-seeds only the demo course.

## 3. Backup and restore

```sh
# Backup (safe while the server runs: SQLite online backup + all course media + a hash manifest)
python3 learning/backup.py backup --data /data --out /backups/clipcademy-$(date -u +%Y%m%dT%H%M%SZ).tar.gz

# Restore into a NEW folder, then verify it
python3 learning/backup.py restore --archive /backups/<file>.tar.gz --data /data-restored
python3 learning/backup.py verify --data /data-restored

# Switch: stop the server, point CLIPCADEMY_DATA (or the volume mount) at the restored folder, deploy the
# matching app build, start, then run the preflight (section 1, step 4).
```

`restore` refuses a non-empty folder, so it can never overwrite live data. `verify` checks every file against the
manifest hash and runs SQLite's integrity check on each database.

**Restore rehearsal.** CI rehearses backup → restore → verify → serve on seeded data
(`learning/test_release.py::RestoreRehearsal`). **Needs a person:** one rehearsal on a copy of real pilot data before
launch, timed, with the time recorded below.

| Item | Value |
| --- | --- |
| Backup schedule | **Decision needed** (spec default: daily, 30 days rolling, encrypted, off-volume) |
| Where archives are kept | **Decision needed** |
| Last restore rehearsal on a pilot copy | not done |
| Measured restore time | not measured |
| Recovery target | **Decision needed** (for example: students back within 2 hours during a study window) |

## 4. Alerts and on-call

**Needs a person.** The spec requires one named person on call during study windows, alerted on: a failed generation
job, a failed deployed smoke check, disk use above 80%, or any `5xx` on student routes.

| Item | Value |
| --- | --- |
| On-call person | **not named** |
| Alert channel | **Decision needed** |
| Disk alert | Run `preflight.py --data /data --min-free-mb <n>` on a schedule, or use the host's disk alert |
| Error alert | Host log alert on `course_request_failed` and HTTP 5xx |

## 5. Real-device checks (needs a person)

On the deployed build, on a real iPhone (Safari) and a real Android phone (Chrome): sound plays, captions show, the
bottom bar clears the home indicator (safe areas), a clip that fails to load shows **Clip unavailable** and the next
question still works, and a refresh mid-topic resumes the same place. Record device, OS and browser versions and the
result for each in the release record.

## 6. Not covered yet (depends on Member A)

- Load check with several generation jobs and students at once, with queue wait and memory recorded: the queue part
  exists (`learning/test_redteam_load.py`); concurrency limits arrive with A4.
- Live provider failure canary (429, failed render) against an isolated draft: A4.
- Migration tests from the current schema to versioned courses: A1.
