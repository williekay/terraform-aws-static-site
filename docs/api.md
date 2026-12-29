# API: Terraform AWS Static Site

Base URL when serving locally: `http://127.0.0.1:8004`.
JSON in, JSON out. Errors are `{"error": {"code": "...", "message": "..."}}`
with the status from the typed error (400 validation, 404 not found,
409 conflict, 429 rate limited where applicable).

## Endpoints

- `GET /health`
- `GET /metrics`
- `POST /validate`
- `POST /validate/text`
- `GET /inventory?kind=&q=`
- `GET /history?status=`
- `GET /runs/{id}`
- `GET /runs/{id}/sarif`
- `GET /compare?older=&newer=`

## Pagination

List endpoints accept `limit`/`offset` and return
`{"items": [...], "total": N, "limit": L, "offset": O, "has_more": bool}`.
Filters are query parameters documented per endpoint above.

## Example (real output, re-run 2026-12-29)

```text
43 / 43 checks, score 100, findings []
synthetic bad input: ok=False, score 0, findings ['force-destroy', 'no-lifecycle']
```

## Run it

```bash
PYTHONPATH=src python3 -m terraform_aws_static_site serve --port 8004
# or: make serve   /   docker compose up --build
```
