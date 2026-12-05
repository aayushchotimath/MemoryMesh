# Security

## Supported setup

MemoryMesh is a local-first prototype. The full app has **no authentication**
and binds to `127.0.0.1` by default; it refuses to bind to a public address
unless it runs in read-only demo mode. Do not expose the writable app to a
network.

The public demo (<https://memorymesh-demo.onrender.com>) runs with
`MEMORYMESH_DEMO_MODE=read_only`:

- only reads, plus `POST` to `/api/ask`, `/api/impact` and `/api/compare`, are
  allowed; every other request gets `403`;
- the database is opened read-only and rebuilt from `demo/seed_atlas.jsonl` on
  every start;
- request bodies over 16 KB are refused;
- the server refuses to start if the demo setting is missing or invalid;
- no API keys or tokens are configured on the host.

Known gaps (no rate limiting, no CSP/HSTS headers yet) are listed in
`SUBMISSION/DEPLOYMENT.md`.

## Secrets

Never commit `.env` files, API keys or GitHub tokens. A GitHub token entered in
the app for a private repository is kept in memory for that request only and is
scrubbed from logs.

## Reporting a vulnerability

Please open a private security advisory on this repository (GitHub →
Security → Report a vulnerability) rather than a public issue.
