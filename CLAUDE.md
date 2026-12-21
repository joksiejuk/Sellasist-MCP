# CLAUDE.md

Instructions for AI agents (Claude Code and similar) working in this repository.

## What this project is

A Python MCP server (FastMCP) for the Sellasist REST API, focused on products and the
resources related to them. The single source of truth about the API is the OpenAPI
specification: `https://api.sellasist.pl/api.yaml` (the page `https://api.sellasist.pl/` is a
Swagger UI that loads it). Before adding or changing a tool, check the endpoint, parameters
and fields there – do not guess them.

Identifiers are in English, but tool descriptions, docstrings, comments and error messages
are in **Polish** (Sellasist is a Polish platform). Keep it that way.

The README is bilingual: `README.md` (English, default) and `README.pl.md` (Polish). Apply
every documentation change to **both** files, keeping the same section structure.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"   # install
.venv/bin/pytest -q                                          # tests (mocked HTTP)
.venv/bin/sellasist-mcp                                      # run the server (stdio)
docker build -t sellasist-mcp .                              # image (HTTP by default)
```

## Structure

- `src/sellasist_mcp/config.py` – `Settings` (key, URL, limit, read-only mode) and
  `TransportSettings` (stdio/http, token), read from environment variables.
- `src/sellasist_mcp/client.py` – httpx client: `apiKey` header, readable `ToolError`s,
  API key masked in errors.
- `src/sellasist_mcp/limits.py` – products-per-call limit and unified pagination.
- `src/sellasist_mcp/auth.py` – Bearer token for the HTTP transport.
- `src/sellasist_mcp/server.py` – `create_server()` and `main()`.
- `src/sellasist_mcp/tools/` – tools grouped by API area; each module has a
  `register(reg, client)` function and is listed in `tools/__init__.py` (`MODULES`).
- `src/sellasist_mcp/tools/_base.py` – `Registrar` (registration with annotations) and
  `Resource` + `register_crud()` for simple CRUD resources.

## Rules to follow

1. **Labelling writes.** Register tools only through `reg.read()`, `reg.write()` or
   `reg.delete()` – never directly with `mcp.tool()`. A write tool's description must start
   with `[ZAPIS` (e.g. `[ZAPIS]`, `[ZAPIS – MASOWY]`) and a delete tool's with `[USUWANIE`;
   otherwise the server will not start. The description must say what changes, which
   endpoint is called, whether the operation is bulk, and what side effects it has (e.g.
   syncing with offers). Do not state side effects the documentation does not confirm as
   facts – write "może" ("may").
2. **Products limit.** Product lists use `resolve_limit()` + `paginated()`. Writes that take
   a list of items call `ensure_batch_size()` **before** sending the request – a list over
   the limit is rejected as a whole, never silently split.
3. **Validate before sending.** If an item does not identify its target (e.g. no
   `product_id` / `variant_id`), raise a `ToolError` ending with "Nic nie zostało wysłane"
   ("Nothing was sent").
4. **Lists vs single resources.** Call list endpoints through `client.get_list()` – Sellasist
   returns 404 "No records found" for an empty list. Call single resources through
   `client.get()`, so that a 404 stays an error.
5. **Read-only mode** (`SELLASIST_READ_ONLY=true`) must disable every new write tool – the
   `Registrar` guarantees this if you use it correctly.
6. **New tool = new test** in `tests/` (respx mocks HTTP). The existing test
   `test_write_tools_are_clearly_labelled` checks the labels and annotations of all tools.

## Security

- Do not read, print or commit `.env`. Secrets live only in environment variables.
- Do not call write or delete tools against a real Sellasist account without the user's
  explicit consent. For checks against a live account, use `SELLASIST_READ_ONLY=true` and a
  small `limit`.
- The API key must never end up in logs, error messages or tool results.
- The HTTP transport outside localhost requires `SELLASIST_MCP_TOKEN` – do not weaken this
  rule.

## Dependencies

After changing dependencies in `pyproject.toml`, reinstall the environment
(`pip install -e ".[dev]"`) and run the tests. CI (`.github/workflows/ci.yml`) tests Python
3.11–3.13 and builds the Docker image.
