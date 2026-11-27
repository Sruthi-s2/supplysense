# SupplySense PostgreSQL image: PostgreSQL 16 + pgvector + our first-run setup script.
# The script is copied into the image (not mounted from the host), so permissions are set
# inside Linux. Mode 644 (not executable) makes the entrypoint read (source) the script instead of
# executing it, which avoids exec-permission problems seen with Docker Desktop on macOS.
FROM pgvector/pgvector:pg16

COPY init/ /docker-entrypoint-initdb.d/
RUN chmod 644 /docker-entrypoint-initdb.d/*.sh
