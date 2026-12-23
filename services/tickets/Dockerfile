# Multi-stage llmlang build -> FROM scratch distroless runtime for Spearmint Tickets (/api/v2/tickets)
#
# Prerequisite: build the cacheable localhost/llmlang-builder:2.0.3 intermediate once:
#   podman build --platform linux/amd64 \
#     -f services/Dockerfile.llmlang-builder \
#     --build-arg LLMLANG_VERSION=v2.0.3 \
#     -t localhost/llmlang-builder:2.0.3 .
#
# Fast inner-loop service build (~13 MB scratch image, 7 shared libs, portable x86-64-v2):
#   podman build --platform linux/amd64 \
#     -f services/tickets/Dockerfile \
#     --build-arg LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:2.0.3 \
#     -t localhost/spearmint-tickets:0.1.3 .

ARG LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:2.0.3

FROM ${LLMLANG_BUILDER_IMAGE} AS build
WORKDIR /src
COPY services/common/spearmint_common.llm ./common/spearmint_common.llm
COPY services/tickets/tickets.llm ./tickets.llm
RUN LLM_CPU=x86-64-v2 /opt/llmlang/llmlang /src/common/spearmint_common.llm -I /opt/llmlang/lib --emit-sig -o /src/common/spearmint_common.o && \
    LLM_CPU=x86-64-v2 /opt/llmlang/llm-clang -I /opt/llmlang/lib -I /src/common /src/common/spearmint_common.o /src/tickets.llm -o /src/spearmint-tickets && \
    strip --strip-unneeded /src/spearmint-tickets

# Assemble minimal rootfs: stripped binary + exact ldd .so closure + TLS CA bundle + minimal /etc
RUN mkdir -p /rootfs/app /rootfs/lib64 /rootfs/etc/ssl/certs /rootfs/etc/pki/tls/certs /rootfs/tmp && \
    chmod 1777 /rootfs/tmp && \
    cp /src/spearmint-tickets /rootfs/app/spearmint-tickets && \
    ldd /src/spearmint-tickets | awk '/=> \// {print $3} /^\t\// {print $1}' | sort -u | while read -r lib; do \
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
ENV TICKETS_PORT=3005
ENV SSL_CERT_FILE=/etc/pki/tls/certs/ca-bundle.crt
EXPOSE 3005
ENTRYPOINT ["/app/spearmint-tickets"]
