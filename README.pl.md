# Sellasist MCP

[English](README.md) | **Polski**

[![Licencja: GPL v3](https://img.shields.io/badge/licencja-GPLv3-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

Serwer MCP (FastMCP, Python) dla [Sellasist REST API](https://api.sellasist.pl/), skupiony na
produktach i wszystkim, co z nimi związane: warianty, stany magazynowe, magazyny, zdjęcia,
zestawy, kategorie, producenci, atrybuty, parametry, dodatkowe pola, powiązania z ofertami,
stawki VAT i dane GPSR. Pozwala asystentom AI (np. Claude) czytać i zmieniać dane produktowe
na Twoim koncie Sellasist.

> **To nieoficjalny projekt społecznościowy.** Nie jest tworzony, wspierany ani
> autoryzowany przez Sellasist. Nazwa „Sellasist” służy wyłącznie do wskazania, z jakim
> API współpracuje serwer.

## Instalacja

```bash
git clone https://github.com/joksiejuk/Sellasist-MCP.git sellasist-mcp
cd sellasist-mcp
python3 -m venv .venv
.venv/bin/pip install -e .
cp .env.example .env   # uzupełnij klucz i adres
```

## Konfiguracja

| Zmienna | Wymagana | Opis |
|---|---|---|
| `SELLASIST_API_KEY` | tak | Klucz API (Sellasist → Integracje → Klucze API), wysyłany w nagłówku `apiKey`. |
| `SELLASIST_URL` | tak | Nazwa konta (`mojsklep`) lub adres (`https://mojsklep.sellasist.pl`). Ścieżka `/api/v1` dodawana jest automatycznie. Tylko https. |
| `SELLASIST_MAX_PRODUCTS_PER_CALL` | nie | Limit produktów/pozycji na jedno wywołanie, 1–1000, domyślnie **100**. |
| `SELLASIST_READ_ONLY` | nie | `true` – rejestrowane są wyłącznie narzędzia odczytu. |
| `SELLASIST_TIMEOUT` | nie | Timeout żądań w sekundach, domyślnie 30. |

Zmienne mogą pochodzić ze środowiska albo z pliku `.env` (zmienne środowiskowe mają
pierwszeństwo).

### Claude Code

```bash
claude mcp add sellasist -- "/ścieżka/do/sellasist-mcp/.venv/bin/sellasist-mcp"
```

### Claude Desktop (`claude_desktop_config.json`)

Plik otworzysz w Claude Desktop: Ustawienia → Developer → Edit Config. Zawiera on też
ustawienia samej aplikacji – **dopisz** klucz `mcpServers` do istniejącego obiektu JSON
(albo serwer do istniejącego `mcpServers`), zamiast wklejać drugi obiekt na końcu pliku.
Serwera używaj w zwykłym czacie – tryb Code prosi o folder roboczy, którego ten serwer
nie potrzebuje.

```json
{
  "mcpServers": {
    "sellasist": {
      "command": "/ścieżka/do/sellasist-mcp/.venv/bin/sellasist-mcp",
      "env": {
        "SELLASIST_API_KEY": "…",
        "SELLASIST_URL": "mojsklep"
      }
    }
  }
}
```

## Docker

Obraz domyślnie uruchamia serwer przez **HTTP** (`/mcp`, port 8000). Sekrety podajesz przy
starcie – nie są wbudowane w obraz (`.env` jest w `.dockerignore`).

Dodatkowe zmienne transportu:

| Zmienna | Opis |
|---|---|
| `SELLASIST_MCP_TRANSPORT` | `stdio` (domyślnie poza obrazem) albo `http` (domyślnie w obrazie). |
| `SELLASIST_MCP_HOST` / `SELLASIST_MCP_PORT` | Adres i port HTTP (w obrazie `0.0.0.0:8000`). |
| `SELLASIST_MCP_TOKEN` | Token Bearer, min. 32 znaki (`openssl rand -hex 32`). **Wymagany**, gdy host nie jest adresem localhost – inaczej serwer nie wystartuje. |

### Compose (HTTP)

```bash
cp .env.example .env      # uzupełnij klucz, adres i SELLASIST_MCP_TOKEN
docker compose -f compose.example.yaml up -d --build
claude mcp add --transport http sellasist http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <SELLASIST_MCP_TOKEN>"
```

Port jest wystawiony tylko na `127.0.0.1`. Jeśli udostępniasz serwer w sieci, postaw przed nim
reverse proxy z TLS. `GET /health` służy do healthchecka i nie wymaga tokena.

### Stdio (klient sam uruchamia kontener)

```bash
docker build -t sellasist-mcp .
claude mcp add sellasist -- docker run -i --rm --env-file "/ścieżka/do/.env" \
  -e SELLASIST_MCP_TRANSPORT=stdio sellasist-mcp
```

W kontenerze `add_product_image(image_path=...)` widzi tylko system plików kontenera – aby
dodawać zdjęcia z dysku, zamontuj katalog (przykład w `compose.example.yaml`).

## Limit produktów na wywołanie

- **Odczyt list produktowych** (produkty, warianty, stany, logi, bestsellery, oferty, zestawy):
  zwracają najwyżej `SELLASIST_MAX_PRODUCTS_PER_CALL` pozycji. Większy `limit` jest obniżany,
  a wynik zawiera `note` i `next_offset` do pobrania kolejnej strony.
- **Zapis masowy** (`bulk_update_products`, `update_product_stock`, `relink_product_offers`,
  `add_products_to_set`, `update_product_set`, `bulk_update_product_sets`,
  `bulk_assign_qualities` – liczone w parach produkt + parametr): lista dłuższa niż
  limit jest **odrzucana w całości** – nic nie zostaje wysłane do Sellasist.

## Narzędzia zapisu

- Opis każdego narzędzia zmieniającego dane zaczyna się od `[ZAPIS]`, `[ZAPIS – MASOWY]` albo
  `[USUWANIE – nieodwracalne]` i mówi, który endpoint wywołuje oraz jakie ma skutki
  (np. synchronizację ze sklepami). Serwer nie wystartuje, jeśli narzędzie zapisu nie ma
  takiego oznaczenia.
- Narzędzia mają adnotacje MCP (`readOnlyHint`, `destructiveHint`, `idempotentHint`), więc
  klient może osobno pytać o zgodę na zapis i usuwanie.
- API Sellasist nie udostępnia usuwania produktów, wariantów produktów ani producentów.

## Narzędzia

| Obszar | Odczyt | Zapis / usuwanie |
|---|---|---|
| Produkty | `list_products`, `get_product`, `list_products_bulk`, `list_bestsellers`, `list_product_logs` | `create_product`, `update_product`, `bulk_update_products` |
| Parametry w produkcie | – | `assign_quality_to_product`, `bulk_assign_qualities`, `unassign_quality_from_product` |
| Warianty produktów | `list_product_variants`, `get_product_variant` | `create_product_variant`, `update_product_variant` |
| Słowniki wariantów | `list_/get_variant_groups`, `list_/get_variants`, `list_/get_variant_properties` | `create_variant_group`, `create_variant`, `create_variant_property` |
| Stany i magazyny | `get_product_stock`, `list_storages`, `get_storage` | `update_product_stock`, `create_/update_/delete_storage` |
| Zdjęcia | `list_product_images` | `add_product_image`, `update_product_image`, `delete_product_image` |
| Zestawy | `get_product_set`, `list_product_sets` | `add_products_to_set`, `update_product_set`, `bulk_update_product_sets`, `delete_set_item` |
| Kategorie | `list_categories`, `get_category` | `create_/update_/delete_category` |
| Producenci | `list_manufacturers`, `get_manufacturer` | `create_/update_manufacturer` |
| Dodatkowe pola | `list_product_fields`, `get_product_field` | `create_/update_/delete_product_field` |
| Atrybuty | `list_/get_attribute_groups`, `list_/get_attributes`, `list_/get_attribute_properties` | `create_/update_/delete_` dla każdego |
| Parametry | `list_/get_qualities`, `list_/get_quality_groups`, `list_quality_values`, `get_quality_value` | `create_/update_/delete_` dla parametrów, grup i wartości |
| Oferty | `list_external_accounts`, `list_product_offers` | `link_product_offer`, `relink_product_offers` |
| Pomocnicze | `list_/get_vat_rates`, opcje (`list_/get_options`, `…option_groups`, `…option_properties`), `list_suppliers` | – |
| GPSR | `list_/get_responsible_persons`, `list_/get_responsible_producers` | `create_/update_` dla obu |

## Testy

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

Testy używają zamockowanego HTTP – nie łączą się z prawdziwym kontem.

## ⚠️ Projekt powstał metodą vibecodingu

Kod, testy i dokumentacja zostały w całości wygenerowane przez AI
([Claude Code](https://claude.com/claude-code)) na podstawie poleceń w języku naturalnym
i specyfikacji OpenAPI Sellasist – bez ręcznego pisania kodu. Co to oznacza w praktyce:

- **Co zostało sprawdzone:** testy automatyczne z zamockowanym HTTP (konfiguracja, limity,
  walidacja, obsługa błędów, uwierzytelnianie) oraz wywołania **tylko do odczytu** na
  prawdziwym koncie Sellasist.
- **Czego nie sprawdzono:** narzędzia zapisu i usuwania **nie były uruchamiane na
  prawdziwym API** – ich zgodność wynika ze specyfikacji, która nie zawsze odpowiada
  rzeczywistemu zachowaniu API.
- **Zalecenie:** zacznij od `SELLASIST_READ_ONLY=true`, a zapis testuj na pojedynczym,
  testowym produkcie, zanim użyjesz go na danych produkcyjnych. Przejrzyj kod, zanim mu
  zaufasz.

Oprogramowanie jest dostarczane „tak jak jest”, bez jakiejkolwiek gwarancji (patrz
[licencja](#licencja)).

## Rozwój

Instrukcje dla agentów AI pracujących nad kodem są w [CLAUDE.md](CLAUDE.md). Przy każdym
pushu i pull requeście GitHub Actions uruchamia testy na Pythonie 3.11–3.13 i buduje obraz
Dockera.

## Licencja

Projekt jest udostępniany na licencji [GNU General Public License v3.0](LICENSE) lub
(według Twojego wyboru) dowolnej późniejszej wersji (`GPL-3.0-or-later`). Możesz go
używać, zmieniać i rozpowszechniać, ale zmienione wersje udostępniane innym muszą
pozostać na tej samej licencji i mieć dostępny kod źródłowy.
