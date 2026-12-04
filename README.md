# NovaTel Billing AI Agent

Authenticated telecom support API for synthetic NovaTel accounts. The service uses Supabase Auth, PostgreSQL row-level security, document-scoped retrieval, selective account-reference memory, and Redis-backed request limits. See [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) for the architecture and [METRICS.md](METRICS.md) for measured results.

## Run locally

Use Python 3.14 and Docker Desktop. Copy `.env.example` to `.env` and set the restricted billing and checkpoint DSNs, Supabase Auth origin, and model keys. The container uses the bundled public Supabase CA and requires certificate and hostname verification for both PostgreSQL connections.

```powershell
Copy-Item .env.example .env   # First setup only
docker network create novatel-local
docker run --rm -d --name novatel-redis --network novatel-local -p 127.0.0.1:6379:6379 redis:7-alpine
docker build -t novatel-billing:d1 .
.\.venv\Scripts\python.exe -m deploy.run_local
Invoke-RestMethod http://127.0.0.1:8000/health
.\.venv\Scripts\python.exe -m tests.check_docker_api --sign-in
```

Create the virtual environment with `py -3.14 -m venv .venv` and install `requirements-dev.txt` with its interpreter for the launcher, tests and evaluation. Apply database migrations only to a reviewed synthetic-data environment.

## GitHub and hosted deployment

Use the reviewed `main` branch with the root `Dockerfile` and [render.yaml](render.yaml). To inspect or publish a prepared checkout, use these commands. A new checkout needs an `origin` that points to the project repository.

```powershell
gh auth login --hostname github.com --web
gh auth setup-git
git remote -v
git status --short
git diff --cached --stat
git push -u origin main
git ls-remote origin refs/heads/main
```

1. In [Upstash Console](https://console.upstash.com/), create a **Free** Redis database in the closest available region to Render Singapore. Use the Redis TCP connection details from the database page. The runtime URL should have the form `rediss://default:<URL-encoded-password>@<host>:<port>/0`. Keep TLS verification enabled. The REST URL and token are for a different client. Upstash documents 500,000 commands per month on its Free tier. Redis client and Lua support make it a fit for the existing SlowAPI counters, subject to the live provider test. [Upstash pricing](https://upstash.com/pricing/redis) · [Redis client compatibility](https://upstash.com/docs/redis/overall/rediscompatibility)
2. Test the hosted Redis connection locally before deploying. The actual rate-limit suite exercises Redis counters across independently initialized instances. Use a masked prompt and remove the temporary URL afterward.

   ```powershell
   $redisSecret = Read-Host 'Hosted Redis TLS connection URL' -AsSecureString
   try {
       $env:REDIS_URL = ([pscredential]::new('redis', $redisSecret)).GetNetworkCredential().Password
       .\.venv\Scripts\python.exe -m tests.check_api redis
   } finally {
       Remove-Item Env:REDIS_URL -ErrorAction SilentlyContinue
       $redisSecret.Dispose()
   }
   ```

3. In [Render Dashboard](https://dashboard.render.com/), select **New → Blueprint**, connect GitHub, and give Render access to `Darshan015/novatel-billing-ai-agent`. Select `main`, confirm the **Free** plan and Singapore region, and enter the prompted values. Use only the restricted `billing_runtime` SQLAlchemy DSN and `billing_checkpoint_runtime` native PostgreSQL DSN. Enter `SUPABASE_URL`, `OPENAI_API_KEY`, `COHERE_API_KEY` and the hosted `REDIS_URL` in Render. Leave `FORWARDED_ALLOW_IPS` unset and Docker command at its default. Keep paid upgrades off.
4. The image starts one worker on `0.0.0.0:$PORT`, uses `/health` for readiness, and supplies the public CA at `/app/database/prod-ca-2021.crt`. Local readiness used 163.7 MiB. Check Render's memory graph during warm chat and knowledge smoke tests before treating the Free plan as sufficient. Render Free services can suspend after 15 minutes without traffic. [Render Docker](https://render.com/docs/docker) · [Free service limits](https://render.com/docs/free)
5. Before enabling forwarding trust, confirm the actual socket peers and forwarding chain with Render for the deployed service. An appended header can contain caller-controlled addresses. Use only verified ingress IPs or CIDRs in `FORWARDED_ALLOW_IPS`, then run a staging test from two networks with an isolated Redis instance and temporary `CHAT_IP_RATE_LIMIT=3/minute`. Four valid request bodies with invalid JWTs and different spoofed forwarding values from the first network should return `401,401,401,429`. A request from the second network should still return `401`. Check for the same separation without spoofed headers, and restore the normal limits afterward. If the actual chain cannot be verified, leave forwarding disabled. The pre-auth IP bucket may then be shared by traffic through the same Render proxy. [Render forwarding header behavior](https://render.com/articles/how-to-proxy-analytics-through-your-own-domain)

## Hosted acceptance and timing

```powershell
$origin = 'https://YOUR-SERVICE.onrender.com'
Invoke-RestMethod "$origin/health"
.\.venv\Scripts\python.exe -m tests.check_docker_api --url $origin --sign-in
.\.venv\Scripts\python.exe -m evaluation.benchmark_hosted_api $origin
Select-String -Path .\METRICS.md -Pattern '^## D1 Docker verification' -Context 0,36
```

After confirming Render has suspended an idle service, run the following as the first request. Keep this sample out of warm chat latency and repeat only after independently confirmed suspensions. Record HTTP status, client time and whether Render confirmed a cold start.

```powershell
.\.venv\Scripts\python.exe -m evaluation.benchmark_hosted_api $origin --cold
```
