# Local test database

Tookie reads loan data from Postgres. For development you run a throwaway Postgres in Docker and load the test
data from `backend/db/test-db.sql` (made-up loans, no real data). Takes about 5 minutes.

## What you need
- Docker Desktop, installed and **running** (whale icon in the tray says "running")
- This repo, with the Python environment from [`backend/README.md`](../backend/README.md)

You do **not** need to install Postgres or `psql` on your machine; everything runs inside the container.

## 1. Start Postgres
Run from the repo root (PowerShell):
```powershell
docker run -d --name tookie-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=tookie_test -p 5432:5432 postgres:16
```
The first run downloads the image (about a minute). Then wait ~10 seconds for the database to finish starting.

If port 5432 is already used on your machine, use `-p 5433:5432` instead and put `5433` in `DATABASE_URL` (step 4).

## 2. Load the tables and test data
```powershell
docker cp backend/db/test-db.sql tookie-pg:/test-db.sql
docker exec tookie-pg psql -U postgres -d tookie_test -v ON_ERROR_STOP=1 -f /test-db.sql
```
`NOTICE` lines are fine. An `ERROR` line is not; see Troubleshooting.

macOS / Linux / Git Bash can stream the file in instead (no container paths):
```bash
docker exec -i tookie-pg psql -U postgres -d tookie_test -v ON_ERROR_STOP=1 < backend/db/test-db.sql
```

The script creates three tables (`loan`, `loan_property`, `loan_user`) with 10 made-up loans (`L-1001` to `L-1010`),
and a **read-only** user `tookie_ro` that the app connects as. `L-1010` is soft-deleted, so the app never shows it.
That user can only read an allow-listed set of columns (no contact details, credit scores or JSON fields); the
database refuses everything else, not just the app.

## 3. Check it worked
```powershell
docker exec tookie-pg psql -U postgres -d tookie_test -c "SELECT toorak_loan_id, loan_status, current_upb FROM loan WHERE deleted_on IS NULL ORDER BY 1;"
```
You should see 9 loans.

## 4. Point the app at it
Copy the example env file and fill in the key:
```powershell
copy backend\.env.example backend\.env
```
Open `backend/.env`:

| Variable | What to put |
|---|---|
| `GROQ_API_KEY` | The key the team shared with you privately. Leave it empty to run in fake mode (canned replies, no AI). |
| `DATABASE_URL` | Already correct for the steps above: `postgres://tookie_ro:change-me-locally@localhost:5432/tookie_test` (change the port if you changed it in step 1). |
| `GROQ_MODEL` | Optional. Defaults to `llama-3.3-70b-versatile`. |

`backend/.env` is git-ignored. **Never commit it or paste the key in chat, tickets or code.**
`change-me-locally` is the password of a local throwaway database, so it is fine to keep as is.

## 5. Run the app and the tests
```powershell
.venv\Scripts\python -m uvicorn backend.main:app --port 4400 --reload
```
```powershell
.venv\Scripts\python -m pytest
```
With `DATABASE_URL` set in `backend/.env`, the 7 database tests run too (none are skipped).

## Everyday commands
| What | Command |
|---|---|
| Stop the database | `docker stop tookie-pg` |
| Start it again (data is kept) | `docker start tookie-pg` |
| Reset the data to the original | rerun the two commands in step 2 (the script drops and recreates the tables) |
| Delete it completely | `docker rm -f tookie-pg` |
| Open a SQL prompt | `docker exec -it tookie-pg psql -U postgres -d tookie_test` |

After a reboot, open Docker Desktop and run `docker start tookie-pg` before starting the app.

## Troubleshooting
- **"failed to connect to the docker API" / "daemon is not running"**: open Docker Desktop and wait until it says running.
- **"port is already allocated"**: something else uses 5432. Use `-p 5433:5432` and change the port in `DATABASE_URL`.
- **"container name is already in use"**: you already created it. Use `docker start tookie-pg` (or `docker rm -f tookie-pg` to start over).
- **`psql: ... No such file or directory` for `/test-db.sql`** (Git Bash on Windows only): Git Bash rewrites `/paths`.
  Use PowerShell, or the streaming command in step 2.
- **`relation "loan" does not exist`**: step 2 did not run. Run it again and read its output for an `ERROR`.
- **Connection refused / timeout from the app**: the container is stopped or still starting. `docker ps` should list `tookie-pg`.
- **`password authentication failed for user "tookie_ro"`**: step 2 did not finish (that script creates the user). Rerun it.
- **Tests say "skipped"**: `DATABASE_URL` is not set; check `backend/.env`.
