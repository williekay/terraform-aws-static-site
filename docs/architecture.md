# Architecture: Terraform AWS Static Site

I keep this in layers so each part can be tested without the others:

```mermaid
flowchart TD
    CLI[CLI subcommands] --> SVC[service.py: validation, pagination, metrics]
    API[api.py: stdlib http.server JSON API] --> SVC
    SVC --> CORE[Core: Terraform stack (private S3 + CloudFront OAC) and its brace-matching validator (`validator.py`)]
    SVC --> DB[(storage.py: SQLite history/audit)]
    CFG[config.py: env / JSON file] --> SVC
    ERR[errors.py: typed errors] --> API
    LOG[logging_setup.py: structured JSON logs] --> SVC
```

- **Core** is pure domain logic with no HTTP, SQL or environment access.
- **Service** owns input validation, filtering/pagination, scoring or
  aggregation, history recording and metrics. Typed errors from
  `errors.py` carry HTTP status + machine-readable code.
- **Storage** is one append-only SQLite `events` table (kind/status/label/
  JSON payload) with indexed filtering and SQL pagination.
- **API/CLI** are thin adapters. The original CLI behaviour is preserved;
  new subcommands sit beside it.
- **Config** comes from environment variables (`TFSTATIC_*`, see
  `.env.example`) or a JSON file. No secrets in code or config files.

Python 3.11+ standard library only. Docker: `Dockerfile` +
`docker-compose.yml` (non-root, read-only root FS, healthcheck on
`/health`, SQLite on a named volume).
