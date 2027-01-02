# busybox gives the health checks a wget, which the official images lack.
# The musl build is static-pie linked, so it needs no libc from these near-scratch images.
FROM busybox:1.38.0-musl AS busybox

FROM grafana/loki:3.7.7 AS loki
COPY --from=busybox /bin/busybox /bin/busybox

# /ready reports 503 until the ingester finishes joining the ring and 200
# once Loki can accept writes; start_period covers that window so otel-
# collector's depends_on: condition: service_healthy doesn't start log
# export against a 503.
HEALTHCHECK --interval=5s --timeout=3s --retries=10 --start-period=30s \
    CMD ["/bin/busybox", "wget", "-q", "-O", "/dev/null", "http://localhost:3100/ready"]

FROM grafana/mimir:3.2.0 AS mimir
COPY --from=busybox /bin/busybox /bin/busybox

# /ready reports 503 until the ingester/store-gateway/compactor rings settle;
# start_period covers that window.
HEALTHCHECK --interval=5s --timeout=3s --retries=10 --start-period=15s \
    CMD ["/bin/busybox", "wget", "-q", "-O", "/dev/null", "http://localhost:8080/ready"]

FROM grafana/pyroscope:2.1.1 AS pyroscope
COPY --from=busybox /bin/busybox /bin/busybox

# /ready gates on the metastore, then the ingester, then the segment writer
# in turn, each with its own settle delay after its own dependencies are
# met; start_period covers the full chain, not just the first component.
HEALTHCHECK --interval=5s --timeout=3s --retries=10 --start-period=45s \
    CMD ["/bin/busybox", "wget", "-q", "-O", "/dev/null", "http://localhost:4040/ready"]

FROM grafana/tempo:3.0.0 AS tempo
COPY --from=busybox /bin/busybox /bin/busybox

# A single instance reports ready almost immediately, no ring to join;
# start_period only covers process startup, matching grafana's own value.
HEALTHCHECK --interval=5s --timeout=3s --retries=10 --start-period=10s \
    CMD ["/bin/busybox", "wget", "-q", "-O", "/dev/null", "http://localhost:3200/ready"]
