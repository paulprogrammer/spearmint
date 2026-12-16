# Multi-stage llmlang build -> FROM scratch distroless runtime for Spearmint Tenancy (/api/v2/tenancy)
#
# Prerequisite: build the cacheable localhost/llmlang-builder:latest intermediate once:
#   podman build --platform linux/amd64 \
#     -f services/Dockerfile.llmlang-builder \
#     -t localhost/llmlang-builder:latest \
#     ../llmlang
#
# Fast inner-loop service build (~15s, ~35 MB scratch image with zero shell/package manager):
#   podman build --platform linux/amd64 \
#     -f services/tenancy/Dockerfile \
#     --build-arg LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:latest \
#     -t localhost/spearmint-tenancy:0.1.0 .

ARG LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:latest

FROM ${LLMLANG_BUILDER_IMAGE} AS build
WORKDIR /src
COPY services/tenancy/tenancy.llm ./tenancy.llm
RUN /opt/llmlang/llm-clang -I /opt/llmlang/lib /src/tenancy.llm -o /src/spearmint-tenancy && \
    strip --strip-unneeded /src/spearmint-tenancy

# Assemble minimal rootfs: stripped binary + exact ldd .so closure + TLS CA bundle + minimal /etc
RUN mkdir -p /rootfs/app /rootfs/lib64 /rootfs/etc/ssl/certs /rootfs/etc/pki/tls/certs /rootfs/tmp && \
    chmod 1777 /rootfs/tmp && \
    cp /src/spearmint-tenancy /rootfs/app/spearmint-tenancy && \
    ldd /src/spearmint-tenancy | awk '/=> \// {print $3} /^\t\// {print $1}' | sort -u | while read -r lib; do \
      cp -L "$lib" "/rootfs/lib64/$(basename "$lib")"; \
    done && \
    cp -L /etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem /rootfs/etc/pki/tls/certs/ca-bundle.crt && \
    ln -s /etc/pki/tls/certs/ca-bundle.crt /rootfs/etc/ssl/certs/ca-certificates.crt && \
    printf 'hosts: files dns\n' > /rootfs/etc/nsswitch.conf && \
    printf 'nonroot:x:65532:65534:nonroot:/app:/sbin/nologin\n' > /rootfs/etc/passwd && \
    printf 'nogroup:x:65534:\n' > /rootfs/etc/group

FROM scratch AS runner
COPY --from=build /rootfs /
USER 65532:65534
WORKDIR /app
ENV TENANCY_PORT=3002
ENV SSL_CERT_FILE=/etc/pki/tls/certs/ca-bundle.crt
EXPOSE 3002
ENTRYPOINT ["/app/spearmint-tenancy"]
