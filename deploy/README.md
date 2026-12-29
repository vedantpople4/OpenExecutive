# Deploying OpenExec to Oracle Cloud

One Always Free ARM instance, two containers: nginx serves the SPA and proxies
`/api` to the FastAPI service. Cloudflare provides DNS and TLS. Supabase
provides Postgres. Total cost: nothing.

## Before you start

| You need | Notes |
|---|---|
| Oracle Cloud account | Always Free tier; card required for identity only |
| A domain | Cloudflare gives DNS + TLS free, but does not sell you a hostname |
| Supabase project | Free plan |
| An OpenAI-compatible LLM endpoint | LM Studio on `127.0.0.1:1234` will not exist on the server — have a provider's `base_url`, `model`, and `api_key` ready |

The LLM provider is the only thing here that costs money.

---

## 1. Instance

Create a VM with shape **`VM.Standard.A1.Flex`** (Ampere, ARM64), **2 OCPUs and
12 GB memory** — the whole Always Free ARM allowance (1,500 OCPU-hours and
9,000 GB-hours per month) in one instance. Ubuntu 22.04 or Oracle Linux 9 both
work.

Do not use the `E2.1.Micro` AMD shape. It has 1 GB of memory and the Vite build
will OOM.

**On ARM:** both base images (`python:3.12-slim`, `node:22-alpine`) are
multi-arch, so building on the box just works. Nothing in the Dockerfiles needs
to change. Building elsewhere and pushing does — you would need
`docker buildx --platform linux/arm64`.

## 2. Convert the account to Pay As You Go — do this before anything else

Oracle reclaims an Always Free compute instance after a 7-day period in which
the 95th-percentile CPU is under 20%, network is under 20%, **and** memory is
under 20% (the memory condition applies to A1 shapes).

OpenExec idles well under all three. nginx and one uvicorn worker use a few
hundred MB of 12 GB — roughly 4% — and the box is silent between deliberations.
Left on Always Free, this instance is a candidate for reclamation.

Converting to Pay As You Go exempts instances from reclamation, and you are
still charged nothing as long as usage stays inside the Always Free limits.

This is the single most likely way to lose a working deployment, and it fails
silently a week after you stop paying attention.

## 3. Networking

If you use Cloudflare Tunnel (step 6, recommended), **skip this entirely** — no
inbound ports are needed.

Otherwise open port 80 in the subnet's Security List, and then open it *again*
on the instance itself. Oracle's images ship with a local firewall that blocks
everything except SSH, so a correct Security List alone still gives a hanging
connection with no error:

```bash
# Ubuntu
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo netfilter-persistent save

# Oracle Linux
sudo firewall-cmd --permanent --add-port=80/tcp && sudo firewall-cmd --reload
```

Never open 8000. The API publishes no host port; nginx reaches it over the
compose network.

## 4. Docker and code

```bash
# Ubuntu
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
sudo systemctl enable --now docker      # --now so it survives a reboot
sudo usermod -aG docker $USER           # log out and back in

git clone https://github.com/vedantpople4/OpenExecutive.git /opt/openexec
cd /opt/openexec
```

Write the LLM configuration. **This file is gitignored and excluded from the
Docker build context — create it on the host, never commit it:**

```bash
sudo mkdir -p /etc/openexec
sudo tee /etc/openexec/settings.json >/dev/null <<'JSON'
{
  "ai": {
    "base_url": "https://api.your-provider.com/v1",
    "api_key": "sk-...",
    "model": "your-model",
    "temperature": 0.7,
    "max_tokens": 8192,
    "timeout": 120
  }
}
JSON
sudo chmod 600 /etc/openexec/settings.json
```

## 5. Database — Supabase

Create a project, then take the connection string from **Connect → Session
pooler**, not the direct connection.

This matters and the failure is confusing. Supabase's direct connection on port
5432 is **IPv6-only** unless the project buys the IPv4 add-on, and an Oracle
instance is IPv4 by default — so the direct string fails to connect with
nothing useful in the logs. Supavisor **session mode** is IPv4 on every tier,
and session mode (not transaction mode, port 6543, which is built for
serverless) is what a long-lived server wants.

```bash
echo 'DATABASE_URL=postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres' \
  | sudo tee -a /opt/openexec/.env
```

Then create the schema:

```bash
docker compose run --rm api python -m scripts.create_tables
```

## 6. Expose it — Cloudflare Tunnel

Recommended over a DNS A record because it needs no open ports, so step 3
disappears along with the firewall problem, and your origin IP stays unlisted.

**A tunnel needs a domain whose nameservers you control.** It works with a
domain you own or a delegated one (`eu.org`); it does *not* work with a free
subdomain like `is-a.dev`, because the record lives in someone else's
Cloudflare zone and a tunnel route can only be created inside your own. On a
free subdomain, use the A-record path below instead.

In the Cloudflare dashboard: **Zero Trust → Networks → Tunnels → Create**, then
route your hostname to `http://web:80`. Copy the connector token:

```bash
echo 'CLOUDFLARE_TUNNEL_TOKEN=eyJ...' | sudo tee -a /opt/openexec/.env
docker compose -f docker-compose.yml -f docker-compose.cloudflare.yml up -d
```

<details>
<summary>Alternative: DNS A record</summary>

Complete step 3, then point an `A` record at the instance's public IP with
the proxy enabled.

**On your own Cloudflare zone:** enable the orange cloud, set **SSL/TLS → Full
(strict)**, and install a Cloudflare Origin Certificate on nginx. That needs a
TLS server block `deploy/nginx.conf` does not currently have. "Flexible" mode
skips that work but leaves Cloudflare-to-origin traffic in plaintext across
the internet.

**On a free subdomain such as `is-a.dev`:** set `"proxied": true` in your
registration JSON — their `dnsconfig.js` maps it to `CF_PROXY_ON`, so you get
Cloudflare-terminated TLS on an origin still serving plain `:80`. You do not
control that zone's SSL mode, so Full (strict) is not available to you; the
origin hop is plaintext. Fine for a demo, not for real data.

</details>

## 7. Sign-in and origin settings

Sign-in is Supabase email and password, or GitHub. The browser signs in with Supabase,
and the API swaps that token for its own session cookie. Four values in
`.env`, all required: `docker compose` refuses to start without them.

```bash
# Supabase dashboard -> Project Settings -> API. The anon key is public by design.
echo 'VITE_SUPABASE_URL=https://<ref>.supabase.co' | sudo tee -a /opt/openexec/.env
echo 'VITE_SUPABASE_ANON_KEY=<anon key>' | sudo tee -a /opt/openexec/.env

# The exact origin from step 6, https and no trailing slash. Every POST and
# DELETE from any other origin is refused, so a typo here shows up as
# "submitting a decision fails" and "sign out fails", not as a startup error.
echo 'OPENEXEC_CORS_ORIGINS=https://<your-domain>' | sudo tee -a /opt/openexec/.env

# Signs the session cookie. Keep it stable: changing it signs everyone out.
echo "OPENEXEC_SESSION_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" \
  | sudo tee -a /opt/openexec/.env
```

In the Supabase dashboard, also set **Authentication -> URL Configuration ->
Site URL** to `https://<your-domain>`. Sign-up confirmation emails link there,
and the default is `http://localhost:3000`, so until you change it every new
user's confirmation link points at localhost.

**Set up custom SMTP before real people sign up.** Password reset and sign-up
confirmation both depend on email, and Supabase's built-in email service is for
tests only. Configure your own provider in Supabase -> Authentication -> SMTP
settings. Reset links return to `https://<your-domain>`, so that origin must be
in **Redirect URLs** (see below), also when you do not use GitHub sign-in.

**Account deletion** needs no extra key. The API deletes the row in Supabase's
`auth.users` through `DATABASE_URL`, so that role must be able to delete from
it. The `postgres` role can.

**The session check** needs no extra key. On every signed-in request, the API looks for
the session in Supabase's `auth.sessions`, so a sign-out ends every device. The
`DATABASE_URL` role must have `SELECT` on that table, and row level security must not
apply to the role. The `postgres` role has both. To check a different role:

```bash
docker run --rm --env-file .env postgres:17 sh -c "psql \"\$DATABASE_URL\" -Atc \
  \"select has_table_privilege('auth.sessions', 'select'), row_security_active('auth.sessions')\""
# -> t|f
```

**GitHub sign-in** needs three more settings, none of which live in `.env`:

- Supabase -> Authentication -> URL Configuration -> **Redirect URLs**: add
  `https://<your-domain>`. An origin missing from this list makes Supabase fall
  back to Site URL after login, which looks like a login that lands in the
  wrong place.
- GitHub -> Settings -> Developer settings -> OAuth Apps: the app's
  **Authorization callback URL** is `https://<ref>.supabase.co/auth/v1/callback`
  (not your domain), and its Homepage URL is `https://<your-domain>`.
- Supabase -> Authentication -> Providers -> GitHub: enabled, with that app's
  Client ID and secret.

The `VITE_` values are baked into the web bundle at build time. After changing
either one, rebuild with `--build`. Restarting the container is not enough.

## 8. Start

```bash
docker compose up -d --build
```

## 9. Verify

```bash
# Resolved config path and whether the mount landed
curl -s https://<your-domain>/api/health
# -> {"status":"ok","settings_path":"/etc/openexec/settings.json","settings_found":true}

# The API can reach the database
curl -s https://<your-domain>/api/health/db
# -> {"status":"ok"}

# Exactly one uvicorn worker (see below)
docker compose exec api ps ax | grep uvicorn

docker compose logs -f api
```

`settings_found: false` means the mount failed. With
`OPENEXEC_REQUIRE_SETTINGS=1` the container should have refused to boot
instead, so if you see this, check that variable is still set.

Then open `https://<your-domain>/`. You should land on the sign-in page. Sign
in, submit a decision, and sign out from the bottom of the sidebar. If
submitting returns 403, `OPENEXEC_CORS_ORIGINS` does not match the address
bar exactly. A full deliberation is 11 to 30 sequential LLM calls, roughly 5–10
minutes.

---

## Operating notes

**One worker, deliberately.** Live SSE fan-out (`app/services/event_bus.py`)
keeps subscribers in a module-level dict, and `app/services/orchestration.py`
holds the run lock, the cancellation registry, and the captured event loop in
process globals. A second worker would let a browser connect to a process that
is not running the deliberation and watch an empty stream while the run
proceeds invisibly elsewhere. Scaling out requires moving that fan-out to a
shared broker first — and it is also what stops this app from running on any
serverless platform.

**One deliberation at a time.** `_run_lock` serialises runs process-wide, so a
second submission queues behind the first for its full 5–10 minutes.

**Limits.** By default a user can have 3 deliberations in progress and start 20
in 24 hours, and all users together can start 100. `.env.example` lists the
variables. They limit how many deliberations start. They do not limit the rate
of other requests, and they do not replace a spend cap at the model provider.

**Time limit.** `OPENEXEC_MAX_RUN_MINUTES` in `.env` is the longest time that one
deliberation can take. The default is 60. A full board with teams makes up to 30 model
calls, and 30 calls of 120 seconds take 60 minutes. The time in the queue does not
count. At the limit, the deliberation fails with a message to the user, and the next
one starts. A server that goes silent immediately before the limit can hold it for one
more `timeout` of `settings.json` (120 seconds by default).

- If your provider is fast, use a lower value. With 20 seconds for each call, the
  longest deliberation takes 10 minutes, so 20 is sufficient.
- If a slow local model needs more time, use a higher value.

OpenExec does not repeat a call that got no answer before `timeout`. If a local model
needs more than 120 seconds to load or to start its answer, increase `timeout`. When
the model server does not answer at all, a board of four fails after four calls, which
is 8 minutes with the default `timeout`.

**Database access.** `schema.sql` enables row level security with no policies,
so the public anon key cannot read decisions through Supabase's own API. The
OpenExec API connects as the owner of the tables and is not affected.

**The SSE stream sends a keepalive every 30s.** Cloudflare closes a proxied
connection idle for 100 seconds with a 524, and that ceiling is not adjustable
below Enterprise. Since the gap between two events is just an LLM call running
long, `app/routers/events.py` emits an SSE comment frame during quiet
stretches. If you put a different proxy in front, check its idle timeout
against `_HEARTBEAT_SECONDS`.

**Updating:**

```bash
cd /opt/openexec && git pull && docker compose build \
  && docker compose run --rm api python -m scripts.create_tables \
  && deploy/wait-for-idle.sh && docker compose up -d
```

The schema step is safe to repeat. Do not skip it: a new version can need a
table that the old one did not have, and then every submit fails.

A restart kills any deliberation in progress, so `wait-for-idle.sh` holds the
deploy until none is running (up to 15 minutes, then it exits non-zero and
leaves the call to you). A run cut off anyway, by a deploy or a crash, is
marked failed with an "Interrupted" message about three minutes after its
process died, and its user can start it again. Every API process heartbeats
the runs it holds every 30 seconds and fails runs whose heartbeat stopped
(`app/services/run_liveness.py`). A run held by another live process, such
as a development API pointed at the same database, is never touched.

**Bind-mount gotcha:** if `/etc/openexec/settings.json` does not exist, Docker
creates a *directory* at that path rather than failing. The API then
crash-loops on the settings probe — correct behaviour, but delete the stray
directory before writing the real file.

## When something fails

**Uptime.** Point an uptime monitor at `https://<your-domain>/api/health/db`. It
returns 200 when nginx, the API and the database all work. It returns 503 in about
three seconds when the database is not available. `/api/health` does not check the
database.

**Logs.** `docker compose logs --since 1h api` shows the API log.

- When a page shows "Request ID: ...", search the log for that ID. The traceback
  comes after it. uvicorn then writes the same traceback again, without the ID.
- `Run <id> failed: <type>` is a failed deliberation. For an error that OpenExec does not
  expect, a traceback comes after it, without the text of the error. The row in
  `decisions` holds only the message that the user sees.
- `RuntimeError <- HTTPError 401` in the output of a run is an error from the model
  provider. The run continues with a placeholder report for each missing answer. If
  the model answered no executive in the analysis phase, the run stops there. If it
  answered at least one, the status is `completed`.
- `Run <id> failed: ModelDidNotAnswer: <causes>` means that the model answered no
  executive. The user does not see the causes. If each cause is in this table, the
  message to the user says that a new try does not help until you correct it.

  | Cause | Correction |
  |---|---|
  | HTTP status 401 or 403 | Correct `api_key`, or its permissions at the provider |
  | HTTP status 402 | Add credit at the provider |
  | HTTP status 404 | Correct `model` or `base_url` |
  | The model reached its output limit | Increase `max_tokens` (see below) |
  | The AI client did not start | Make sure that the file exists and is correct JSON |

  The settings are in `/etc/openexec/settings.json`. After you change them, start the API
  again. For all other causes, the message tells the user to try again in a few minutes.
  Some providers send 429 when the account has no credit. If 429 continues, examine the
  account.
- `The model reached its output limit before it completed the answer` means that the
  provider cut the reply (`finish_reason: "length"`). The run uses a placeholder report
  and not the incomplete one. Increase `max_tokens` in `/etc/openexec/settings.json`,
  then start the API again. The tokens that a model uses to think also count. If the
  value is high already, examine the context length of a local model server.
- `Run <id> failed: RunTimeLimitReached` means that the deliberation used all the time
  of `OPENEXEC_MAX_RUN_MINUTES`. See "Time limit" above.
- The API and web logs must not contain a question, answer, email, token or search
  text, because they stay after a user deletes a decision. Keep this rule when you add
  a log line.
- `Session check failed: <type>` means that the API could not read `auth.sessions`, and
  every signed-in request gets a 503. `InsufficientPrivilege` or `SessionsHidden` is a
  permission of the database role (see step 7). `PoolTimeout` or `OperationalError` is a
  database that does not answer.

Each container keeps at most 50 MB of logs. An update replaces the container and
deletes its logs. If you need them, save them first:
`docker compose logs api > api.log`.

## Backups

The Supabase free plan does not include backups. Make one each day, and do the
restore test each month.

**WARNING: The backup file contains every question, answer and email address, and
the password hashes. Keep it encrypted, and off this server. A deleted account stays
in old files, so delete them on a schedule.**

### Make a backup

```bash
cd /opt/openexec && mkdir -p -m 700 ~/openexec-backups

# The major version of your Supabase database. pg_dump must not be older than it.
docker run --rm --env-file .env postgres:17 sh -c 'psql "$DATABASE_URL" -Atc "show server_version"'

PG=17   # change this if the line above shows a different major version
FILE=~/openexec-backups/openexec-$(date +%F).dump
docker run --rm --env-file .env postgres:$PG sh -c 'pg_dump "$DATABASE_URL" -Fc \
  -t public.decisions -t public.events -t public.run_starts \
  -t auth.users -t auth.identities' > "$FILE" && echo "Backup complete"
```

If you do not see `Backup complete`, delete the file and read the error. The two
`auth` tables are the sign-in accounts. Without them, no user owns the restored
decisions.

### Do a restore test

This uses a temporary database on the server. It does not connect to Supabase.

```bash
PG=17   # the same version as the backup
FILE=~/openexec-backups/openexec-$(date +%F).dump   # change this for an older file
docker run -d --name restore-test -e POSTGRES_PASSWORD=test postgres:$PG
until docker exec restore-test pg_isready -q -h 127.0.0.1; do sleep 1; done

# Tables and rows only. The indexes and triggers can need parts of Supabase that a
# plain Postgres does not have.
docker exec restore-test psql -U postgres -c 'create schema auth'
docker exec -i restore-test pg_restore -U postgres -d postgres --section=pre-data \
  --section=data --no-owner --no-privileges --exit-on-error < "$FILE" && echo "Restore complete"

docker exec restore-test psql -U postgres -c "select
  (select count(*) from auth.users) users,
  (select count(*) from decisions) decisions,
  (select count(*) from events) events,
  (select max(created_at) from decisions) newest,
  (select count(*) from decisions
    where user_id not in (select id::text from auth.users)) without_user"

docker rm -f -v restore-test
```

The test passes when you see `Restore complete`, `newest` is near the time of the
backup, and the counts agree with the Supabase table editor.

### Recover the data

**WARNING: Restore only into a new, empty Supabase project. Do not restore over the
live database.**

1. Create the project. Do steps 5 and 7 again with its values, but replace the old
   lines in `.env`. Make sure that `DATABASE_URL` contains the new project ref. In
   `docker-compose.yml`, add `SUPABASE_JWKS_URL` to the `api` environment, with the
   value `https://<new-ref>.supabase.co/auth/v1/.well-known/jwks.json`.
2. If you use `backend/scripts/supabase_profiles.sql`, run it in the SQL editor.
3. Restore the accounts, then the decisions. The order is important. Each command
   changes nothing if it fails.

   ```bash
   cd /opt/openexec
   PG=17   # the same version as the backup
   FILE=~/openexec-backups/openexec-<date>.dump
   for part in "-n auth -t users" "-n auth -t identities" "-n public"; do
     docker run --rm -i --env-file .env -e PART="$part" postgres:$PG sh -c \
       'pg_restore --data-only --no-owner --single-transaction --exit-on-error $PART -d "$DATABASE_URL"' \
       < "$FILE" || break
   done
   ```

4. Do steps 8 and 9 again. Every user must sign in again.

## Decisions for the owner

These need an account or a cost, so this repository does not set them up.

- **Uptime monitor.** Select a service, and point it at `/api/health/db`. Without
  one, nobody gets a message when the site stops.
- **Backup storage.** Select where the files go, who can read them, and how long you
  keep them. The alternative is a paid Supabase plan, which keeps daily backups for
  seven days.
- **Error tracking.** The log is the only record of an error. A service such as
  Sentry sends a message for each new error. It must obey the same rule about private
  text.
- **Staging environment.** There is none. It needs a second Supabase project and a
  second server or a different port. Until then, an update goes directly to users.

## Local development

Same images, plus a disposable Postgres instead of Supabase:

```bash
cp .env.example .env       # set OPENEXEC_SETTINGS_FILE=./settings.json, and the
                           # four step-7 values with OPENEXEC_CORS_ORIGINS=http://localhost
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.local.yml \
  run --rm api python -m scripts.create_tables
```

The app is on `http://localhost/`; Postgres is on host port 5433 (5432 is left
free for a Homebrew instance already running on the same machine).
