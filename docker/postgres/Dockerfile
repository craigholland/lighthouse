# Package the one-time role hook so deployment needs no source bind mounts.
FROM postgres:17.12-bookworm@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
COPY --chmod=0755 docker/postgres/initialize-roles.sh /docker-entrypoint-initdb.d/10-lighthouse-roles.sh
