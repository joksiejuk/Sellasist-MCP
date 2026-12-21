# syntax=docker/dockerfile:1

# --- Etap 1: instalacja pakietu do osobnego virtualenva ----------------------------------
FROM python:3.13-slim AS build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install .

# --- Etap 2: obraz uruchomieniowy ----------------------------------------------------------
FROM python:3.13-slim

LABEL org.opencontainers.image.title="sellasist-mcp" \
      org.opencontainers.image.description="Serwer MCP dla API Sellasist (produkty i powiązane zasoby)"

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # Domyślnie HTTP – kontener jest usługą sieciową. Dla klienta stdio (docker run -i)
    # ustaw SELLASIST_MCP_TRANSPORT=stdio.
    SELLASIST_MCP_TRANSPORT=http \
    SELLASIST_MCP_HOST=0.0.0.0 \
    SELLASIST_MCP_PORT=8000

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin mcp
COPY --from=build /opt/venv /opt/venv

USER mcp
WORKDIR /app
EXPOSE 8000

# Klucz API, adres konta i token NIE są wbudowane w obraz – podaj je przy uruchomieniu
# (env_file / -e). Przy SELLASIST_MCP_HOST=0.0.0.0 serwer wymaga SELLASIST_MCP_TOKEN.
ENTRYPOINT ["sellasist-mcp"]
