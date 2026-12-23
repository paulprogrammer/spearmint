# Multi-stage llmlang build -> FROM scratch distroless runtime for Spearmint Storage (/api/v2/storage)
#
# Prerequisite: build the cacheable localhost/llmlang-builder:2.0.3 intermediate once
# (fetches the prebuilt llmlang GitHub release with prebuilt runtime; zero Rust/Cargo):
#   podman build --platform linux/amd64 \
#     -f services/Dockerfile.llmlang-builder \
#     --build-arg LLMLANG_VERSION=v2.0.3 \
#     -t localhost/llmlang-builder:2.0.3 .
#
# Fast inner-loop service build (~14 MB scratch image, 7 shared libs, portable x86-64-v2):
#   podman build --platform linux/amd64 \
#     -f services/storage/Dockerfile \
#     --build-arg LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:2.0.3 \
#     -t localhost/spearmint-storage:0.1.3 .

ARG LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:2.0.3

FROM ${LLMLANG_BUILDER_IMAGE} AS build
WORKDIR /src
COPY services/common/spearmint_common.llm ./common/spearmint_common.llm
COPY services/storage/storage.llm ./storage.llm
RUN LLM_CPU=x86-64-v2 /opt/llmlang/llmlang /src/common/spearmint_common.llm -I /opt/llmlang/lib --emit-sig -o /src/common/spearmint_common.o && \
    LLM_CPU=x86-64-v2 /opt/llmlang/llm-clang -I /opt/llmlang/lib -I /src/common /src/common/spearmint_common.o /src/storage.llm -o /src/spearmint-storage && \
    strip --strip-unneeded /src/spearmint-storage

# Assemble minimal rootfs: stripped binary + exact ldd .so closure + TLS CA bundle + spool dir + minimal /etc
RUN mkdir -p /rootfs/app /rootfs/lib64 /rootfs/etc/ssl/certs /rootfs/etc/pki/tls/certs /rootfs/tmp /rootfs/var/spool/spearmint && \
    chmod 1777 /rootfs/tmp && \
    chmod 0700 /rootfs/var/spool/spearmint && \
    chown 65532:65534 /rootfs/var/spool/spearmint && \
    cp /src/spearmint-storage /rootfs/app/spearmint-storage && \
    ldd /src/spearmint-storage | awk '/=> \// {print $3} /^\t\// {print $1}' | sort -u | while read -r lib; do \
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
ENV STORAGE_PORT=3003
ENV LLM_SPOOL_DIR=/var/spool/spearmint
ENV SSL_CERT_FILE=/etc/pki/tls/certs/ca-bundle.crt
EXPOSE 3003
ENTRYPOINT ["/app/spearmint-storage"]
