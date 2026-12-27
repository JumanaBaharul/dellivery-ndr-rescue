# Public release checklist

The public app is [the existing Render service](https://dellivery-ndr-rescue-8zyy.onrender.com/). Never create a second service from the Blueprint. Editing render.yaml does not change the manually created service.

## Storage decision

| Free option | Limits and recovery | Decision |
|---|---|---|
| [Supabase](https://supabase.com/pricing) | 500 MB database, 5 GB egress, two active projects. [Low activity can pause a project after a week](https://supabase.com/docs/guides/platform/going-into-prod). [Paused projects](https://supabase.com/docs/guides/platform/free-project-pausing) have a limited restoration period. [Export your own backups](https://supabase.com/docs/guides/platform/backups). | Selected for the optional hosted database. No fixed 30-day lifetime for an active project. Check availability before interviews. |
| [Neon](https://neon.com/docs/introduction/plans) | 100 CU-hours per project per month, 5 GB public transfer, up to six hours of restore history limited to 1 GB of changes. Can suspend at quota. | Frequent worker queries can prevent scale-to-zero. Even 0.25 CU continuously would exceed the compute allowance. |
| [Render Free](https://render.com/docs/free) | Free Postgres expires after 30 days and lacks backups. Web instances sleep after inactivity and lose local files. | The database lifetime falls short of the Dec 27 to Jan 31 review window. |

The configured Supabase database was initialized and verified through a local app process with fictional data. Customer confirmation and human takeover survived a process restart. The demo reset endpoint accepted the reset. This does not verify Render deployment persistence. The automated PostgreSQL integration test uses a disposable local instance. Free hosting provides no guaranteed uptime.

## Existing service only

1. Keep the existing service on the Free plan. In [Render account settings](https://render.com/docs/git-provider), add the GitHub credential and authorize only JumanaBaharul/dellivery-ndr-rescue. In [service settings](https://dashboard.render.com/web/srv-dcodarkipgvc73f3u9og), check whether the repository can be changed to the authenticated GitHub source, branch main. If unavailable, keep the service and use Manual Deploy. [Public Git URLs require manual deployment](https://render.com/docs/deploys).
2. Use an empty dedicated Supabase Free database. If no free slot is available, stop. In Render secrets set DATABASE_URL to the IPv4 session pooler URI on port 5432, with a URL-encoded password. Use a role with permission to create its private schema. Do not expose rescue_private in the Data API. The driver verifies TLS with system roots. If required, supply the provider CA as a Render secret file and set PGSSLROOTCERT to its path. Never disable verification. Use a stable, independently generated DATA_KEY of at least 32 random characters. Keep it outside the database and backups. Never put connection strings in Git, tickets or chat.
3. Set PUBLIC_DEMO=1 and ENABLE_EVAL=1. Leave TMS_API_KEY, CUSTOMER_SECRET and OPS_TOKEN unset. Keep a single process. Use a new empty schema for the first deployment. This does not transfer the previous shared desk. Export encrypted records and settings securely with pg_dump before subsequent migrations and test restores in isolation.
4. Once the code has been reviewed and pushed, deploy that commit. Enable automatic deployment only for the authenticated source after review. Compare the full SHA from git rev-parse HEAD with both the Render deploy and /health commit. A missing SHA is unverified. Health checks indicate HTTP liveness only.
5. In separate browser profiles verify the demo banner, independent inboxes, takeover, customer confirmation and reset. Keep one profile open with a fictional note, restart the service and check that the note and conversation ID survive in that profile. Repeat after redeploy with the same database and DATA_KEY. Reset the sample afterward. After at least 15 idle minutes time the first request separately from a warm request.
6. Run python -m tests.smoke --deployed with the evaluator enabled. It creates a disposable sandbox tenant and verifies one scheduled reattempt after duplicate confirmation. Keep evaluation available during judging and disable it afterward.

For local PostgreSQL tests set TEST_POSTGRES_URL only to an empty disposable loopback database and run python -m unittest tests.test_postgres. It creates the private schema, seeds and resets a sample, simulates a lost response and reopens the connection pool before retrying. Never use a shared project for tests.
