# Official OpenBao 2.7.3, MPL-2.0; source revision 0439ef5812538733afb277b4445a54706edc1db7.
FROM ghcr.io/openbao/openbao:2.7.3@sha256:ba4b133eb9586630024e71a617e66f37f29cc3534cdd46a6233e098ceded8dc9
USER root
RUN mkdir -p /openbao/file /openbao/logs \
    && chown 100:1000 /openbao/file /openbao/logs \
    && chmod 0700 /openbao/file /openbao/logs
COPY --chmod=0444 docker/openbao/server.hcl /openbao/config/server.hcl
COPY --chmod=0444 docker/openbao/github-policy.hcl docker/openbao/recovery-policy.hcl /openbao/config/
USER 100:1000
# Bypass the vendor entrypoint/default dev-server command explicitly.
ENTRYPOINT ["/usr/bin/bao"]
CMD ["server", "-config=/openbao/config/server.hcl"]
