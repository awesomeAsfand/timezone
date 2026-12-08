# The nightly backup job: pg_dump (the same PostgreSQL version as the database) and rclone
# to upload to DigitalOcean Spaces. Built on the server by docker-compose.prod.yml.
FROM postgres:18

RUN apt-get update \
 && apt-get install -y --no-install-recommends rclone ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

COPY backup.sh /usr/local/bin/backup.sh
RUN chmod 0755 /usr/local/bin/backup.sh

USER postgres
WORKDIR /tmp
HEALTHCHECK --interval=10m --timeout=10s --start-period=1m CMD ["backup.sh", "health"]
CMD ["backup.sh", "schedule"]
