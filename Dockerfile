FROM python:3.11-slim AS postgres-runtime

RUN apt-get update \
    && apt-get install --yes --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app


FROM postgres-runtime AS deriver

COPY requirements-derive.txt /app/requirements-derive.txt
RUN pip install --no-cache-dir -r /app/requirements-derive.txt

COPY gamedb/__init__.py gamedb/__main__.py gamedb/cli.py \
    gamedb/config.py gamedb/database.py /app/gamedb/
COPY gamedb/derive /app/gamedb/derive
COPY gamedb/arcade /app/gamedb/arcade
COPY gamedb/history /app/gamedb/history
COPY gamedb/integrated /app/gamedb/integrated
COPY gamedb/exo /app/gamedb/exo
COPY gamedb/rdb /app/gamedb/rdb
COPY gamedb/catalog/__init__.py gamedb/catalog/media.py gamedb/catalog/launchbox_media.py /app/gamedb/catalog/
COPY gamedb/launchbox /app/gamedb/launchbox
COPY reference /app/reference
COPY derive.yml /app/derive.yml

CMD ["python", "-m", "gamedb.derive", "--plan"]


FROM python:3.11-slim AS uade-builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential pkg-config bzip2 curl ca-certificates
WORKDIR /build
COPY gamedb/vgm/uade_decode.c gamedb/vgm/
COPY scripts/build_uade.sh scripts/
RUN sh scripts/build_uade.sh


FROM postgres-runtime AS catalog-runtime

COPY --from=uade-builder /opt/uade /opt/uade

RUN apt-get update \
    && apt-get install --yes --no-install-recommends libarchive13t64 \
    && rm -rf /var/lib/apt/lists/*

RUN if [ "$(uname -m)" = x86_64 ]; then \
        python -c 'import hashlib, io, pathlib, urllib.request, zipfile; \
url = "https://github.com/vgmstream/vgmstream/releases/download/r2168/vgmstream-linux.zip"; \
data = urllib.request.urlopen(url, timeout=30).read(); \
assert hashlib.sha256(data).hexdigest() == "2dfdfddda68e0e36e62f20dc050a4e45f4bc3318c7efeadf8a063df646d57c84"; \
output = pathlib.Path("/usr/local/bin/vgmstream-cli"); \
output.write_bytes(zipfile.ZipFile(io.BytesIO(data)).read("vgmstream-cli")); \
output.chmod(0o755)'; \
    fi


FROM catalog-runtime AS catalog-builder

RUN apt-get update \
    && apt-get install --yes --no-install-recommends xdelta3 7zip mame-tools \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-catalog.txt /app/requirements-catalog.txt
RUN pip install --no-cache-dir -r /app/requirements-catalog.txt

COPY gamedb/__init__.py gamedb/config.py gamedb/database.py /app/gamedb/
COPY gamedb/catalog /app/gamedb/catalog
COPY gamedb/rdb /app/gamedb/rdb
COPY gamedb/exo /app/gamedb/exo
COPY gamedb/vgm /app/gamedb/vgm
COPY gamedb/launchbox /app/gamedb/launchbox
COPY gamedb/derive /app/gamedb/derive
COPY gamedb/arcade /app/gamedb/arcade
COPY reference /app/reference
COPY sql/layers /app/sql/layers
COPY pipeline.yml /app/pipeline.yml

CMD ["python", "-m", "gamedb.catalog", "rebuild", "--plan"]


FROM catalog-runtime AS explorer

RUN apt-get update \
    && apt-get install --yes --no-install-recommends ffmpeg mame-tools poppler-utils xdelta3 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-catalog.txt /app/requirements-catalog.txt
RUN pip install --no-cache-dir -r /app/requirements-catalog.txt

COPY gamedb/__init__.py gamedb/config.py gamedb/database.py /app/gamedb/
COPY gamedb/catalog /app/gamedb/catalog
COPY gamedb/rdb /app/gamedb/rdb
COPY gamedb/exo /app/gamedb/exo
COPY gamedb/vgm /app/gamedb/vgm
COPY gamedb/launchbox /app/gamedb/launchbox
COPY gamedb/derive /app/gamedb/derive
COPY gamedb/arcade /app/gamedb/arcade
COPY gamedb/explorer /app/gamedb/explorer
COPY reference /app/reference
COPY sql/layers /app/sql/layers
COPY sql/queries /app/sql/queries
COPY pipeline.yml /app/pipeline.yml

EXPOSE 8000
CMD ["python", "-m", "gamedb.explorer", "--host", "0.0.0.0", "--port", "8000"]
