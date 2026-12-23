# Sellasist MCP

**English** | [Polski](README.pl.md)

[![License: GPL v3](https://img.shields.io/badge/license-GPLv3-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

An MCP server (FastMCP, Python) for the [Sellasist REST API](https://api.sellasist.pl/), focused on
products and everything related to them: variants, stock levels, warehouses, images, product
sets, categories, manufacturers, attributes, parameters, additional fields, links to external
offers, VAT rates and GPSR data. It lets AI assistants (e.g. Claude) read and modify product
data in your Sellasist account.

> **This is an unofficial community project.** It is not created, endorsed or authorized by
> Sellasist. The name "Sellasist" is used only to identify the API this server works with.

> **Language note:** Sellasist is a Polish platform, so the tool descriptions, error messages
> and parts of the documentation shown to the AI are written in Polish. AI assistants handle
> this fine and can answer you in English.

## Installation

```bash
git clone https://github.com/joksiejuk/Sellasist-MCP.git sellasist-mcp
cd sellasist-mcp
python3 -m venv .venv
.venv/bin/pip install -e .
cp .env.example .env   # fill in the API key and account address
```

## Configuration

| Variable | Required | Description |
|---|---|---|
| `SELLASIST_API_KEY` | yes | API key (in Sellasist: *Integracje → Klucze API*, i.e. Integrations → API keys), sent in the `apiKey` header. |
| `SELLASIST_URL` | yes | Account name (`myshop`) or address (`https://myshop.sellasist.pl`). The `/api/v1` path is added automatically. HTTPS only. |
| `SELLASIST_MAX_PRODUCTS_PER_CALL` | no | Maximum products/items per tool call, 1–1000, default **100**. |
| `SELLASIST_READ_ONLY` | no | `true` – only read tools are registered. |
| `SELLASIST_TIMEOUT` | no | Request timeout in seconds, default 30. |

Variables can come from the environment or from a `.env` file (environment variables take
precedence).

### Claude Code

```bash
claude mcp add sellasist -- "/path/to/sellasist-mcp/.venv/bin/sellasist-mcp"
```

### Claude Desktop (`claude_desktop_config.json`)

Open the file from Claude Desktop: Settings → Developer → Edit Config. It also holds the app's
own settings – **add** the `mcpServers` key to the existing JSON object (or the server to an
existing `mcpServers`) instead of pasting a second object at the end of the file. Use the
server in a regular chat – Code mode asks for a working folder, which this server does not
need.

```json
{
  "mcpServers": {
    "sellasist": {
      "command": "/path/to/sellasist-mcp/.venv/bin/sellasist-mcp",
      "env": {
        "SELLASIST_API_KEY": "…",
        "SELLASIST_URL": "myshop"
      }
    }
  }
}
```

## Docker

By default the image runs the server over **HTTP** (`/mcp`, port 8000). Secrets are passed at
startup – they are not baked into the image (`.env` is listed in `.dockerignore`).

Additional transport variables:

| Variable | Description |
|---|---|
| `SELLASIST_MCP_TRANSPORT` | `stdio` (default outside the image) or `http` (default in the image). |
| `SELLASIST_MCP_HOST` / `SELLASIST_MCP_PORT` | HTTP address and port (`0.0.0.0:8000` in the image). |
| `SELLASIST_MCP_TOKEN` | Bearer token, at least 32 characters (`openssl rand -hex 32`). **Required** when the host is not a localhost address – otherwise the server refuses to start. |

### Compose (HTTP)

```bash
cp .env.example .env      # fill in the key, address and SELLASIST_MCP_TOKEN
docker compose -f compose.example.yaml up -d --build
claude mcp add --transport http sellasist http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <SELLASIST_MCP_TOKEN>"
```

The port is published on `127.0.0.1` only. If you expose the server on a network, put a
reverse proxy with TLS in front of it. `GET /health` is meant for health checks and does not
require the token.

### Stdio (the client starts the container)

```bash
docker build -t sellasist-mcp .
claude mcp add sellasist -- docker run -i --rm --env-file "/path/to/.env" \
  -e SELLASIST_MCP_TRANSPORT=stdio sellasist-mcp
```

Inside a container, `add_product_image(image_path=...)` only sees the container's file
system – to upload images from disk, mount a directory (example in `compose.example.yaml`).

## Products-per-call limit

- **Product list reads** (products, variants, stock, logs, bestsellers, offers, sets) return
  at most `SELLASIST_MAX_PRODUCTS_PER_CALL` items. A larger `limit` is lowered, and the
  result includes a `note` and `next_offset` for fetching the next page.
- **Bulk writes** (`bulk_update_products`, `update_product_stock`, `relink_product_offers`,
  `add_products_to_set`, `update_product_set`, `bulk_update_product_sets`,
  `bulk_assign_qualities` – counted in product + parameter pairs): a list longer
  than the limit is **rejected as a whole** – nothing is sent to Sellasist.

## Write tools

- The description of every tool that changes data starts with `[ZAPIS]` (write),
  `[ZAPIS – MASOWY]` (bulk write) or `[USUWANIE – nieodwracalne]` (delete – irreversible),
  and states which endpoint it calls and what side effects it has (e.g. syncing with
  connected shops). The server refuses to start if a write tool lacks such a label.
- Tools carry MCP annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`), so the
  client can ask for approval separately for writes and deletions.
- The Sellasist API does not offer deleting products, product variants or manufacturers.

## Tools

| Area | Read | Write / delete |
|---|---|---|
| Products | `list_products`, `get_product`, `list_products_bulk`, `list_bestsellers`, `list_product_logs` | `create_product`, `update_product`, `bulk_update_products` |
| Parameters on a product | – | `assign_quality_to_product`, `bulk_assign_qualities`, `unassign_quality_from_product` |
| Product variants | `list_product_variants`, `get_product_variant` | `create_product_variant`, `update_product_variant` |
| Variant dictionaries | `list_/get_variant_groups`, `list_/get_variants`, `list_/get_variant_properties` | `create_variant_group`, `create_variant`, `create_variant_property` |
| Stock and warehouses | `get_product_stock`, `list_storages`, `get_storage` | `update_product_stock`, `create_/update_/delete_storage` |
| Images | `list_product_images` | `add_product_image`, `update_product_image`, `delete_product_image` |
| Product sets | `get_product_set`, `list_product_sets` | `add_products_to_set`, `update_product_set`, `bulk_update_product_sets`, `delete_set_item` |
| Categories | `list_categories`, `get_category` | `create_/update_/delete_category` |
| Manufacturers | `list_manufacturers`, `get_manufacturer` | `create_/update_manufacturer` |
| Additional fields | `list_product_fields`, `get_product_field` | `create_/update_/delete_product_field` |
| Attributes | `list_/get_attribute_groups`, `list_/get_attributes`, `list_/get_attribute_properties` | `create_/update_/delete_` for each |
| Parameters | `list_/get_qualities`, `list_/get_quality_groups`, `list_quality_values`, `get_quality_value` | `create_/update_/delete_` for parameters, groups and values |
| Offers | `list_external_accounts`, `list_product_offers` | `link_product_offer`, `relink_product_offers` |
| Reference data | `list_/get_vat_rates`, options (`list_/get_options`, `…option_groups`, `…option_properties`), `list_suppliers` | – |
| GPSR | `list_/get_responsible_persons`, `list_/get_responsible_producers` | `create_/update_` for both |

## Tests

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

The tests use mocked HTTP – they never connect to a real account.

## ⚠️ Built with vibe coding

The code, tests and documentation were generated entirely by AI
([Claude Code](https://claude.com/claude-code)) from natural-language instructions and the
Sellasist OpenAPI specification – no code was written by hand. In practice this means:

- **What was verified:** automated tests with mocked HTTP (configuration, limits, validation,
  error handling, authentication) and **read-only** calls against a real Sellasist account.
- **What was not verified:** the write and delete tools **have not been run against the real
  API** – they follow the specification, which does not always match the API's actual
  behaviour.
- **Recommendation:** start with `SELLASIST_READ_ONLY=true` and try writes on a single test
  product before using them on production data. Review the code before you trust it.

The software is provided "as is", without any warranty (see [License](#license)).

## Development

Instructions for AI agents working on the code are in [CLAUDE.md](CLAUDE.md). On every push
and pull request, GitHub Actions runs the tests on Python 3.11–3.13 and builds the Docker
image.

## License

This project is licensed under the [GNU General Public License v3.0](LICENSE) or (at your
option) any later version (`GPL-3.0-or-later`). You may use, modify and distribute it, but
modified versions you distribute must stay under the same license and come with their
source code.
