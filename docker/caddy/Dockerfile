# Official standard distribution, Apache-2.0; no custom modules or builder.
FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
RUN addgroup -g 10002 lighthouse-proxy \
    && adduser -D -H -u 10002 -G lighthouse-proxy lighthouse-proxy \
    && mkdir -p /var/log/caddy /run/caddy \
    && chown 10002:10002 /var/log/caddy /run/caddy \
    && chmod 0700 /var/log/caddy /run/caddy
COPY --chmod=0444 docker/caddy/Caddyfile /etc/caddy/Caddyfile
USER 10002:10002
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
