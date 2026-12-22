# Multi-stage llmlang build -> FROM scratch distroless runtime for Spearmint Identity (/api/v2/identity)
#
# Prerequisite: build the cacheable localhost/llmlang-builder:1.1.1 intermediate once
# (fetches the prebuilt llmlang GitHub release with prebuilt runtime; zero Rust/Cargo):
#   podman build --platform linux/amd64 \
#     -f services/Dockerfile.llmlang-builder \
#     --build-arg LLMLANG_VERSION=v1.1.1 \
#     -t localhost/llmlang-builder:1.1.1 .
#
# Fast inner-loop service build (~13 MB scratch image, 7 shared libs, portable x86-64-v2):
#   podman build --platform linux/amd64 \
#     -f services/identity/Dockerfile \
#     --build-arg LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:1.1.1 \
#     -t localhost/spearmint-identity:0.1.2 .

ARG LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:1.1.1

FROM ${LLMLANG_BUILDER_IMAGE} AS build
WORKDIR /src
COPY services/common/spearmint_common.llm ./common/spearmint_common.llm
COPY services/identity/identity.llm ./identity.llm
RUN LLM_CPU=x86-64-v2 /opt/llmlang/llmlang /src/common/spearmint_common.llm -I /opt/llmlang/lib --emit-sig -o /src/common/spearmint_common.o && \
    LLM_CPU=x86-64-v2 /opt/llmlang/llm-clang -I /opt/llmlang/lib -I /src/common /src/common/spearmint_common.o /src/identity.llm -o /src/spearmint-identity && \
    strip --strip-unneeded /src/spearmint-identity

# Assemble minimal rootfs: stripped binary + exact ldd .so closure + TLS CA bundle + minimal /etc
RUN mkdir -p /rootfs/app /rootfs/lib64 /rootfs/etc/ssl/certs /rootfs/etc/pki/tls/certs /rootfs/tmp && \
    chmod 1777 /rootfs/tmp && \
    cp /src/spearmint-identity /rootfs/app/spearmint-identity && \
    ldd /src/spearmint-identity | awk '/=> \// {print $3} /^\t\// {print $1}' | sort -u | while read -r lib; do \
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
ENV IDENTITY_PORT=3004
ENV SSL_CERT_FILE=/etc/pki/tls/certs/ca-bundle.crt
EXPOSE 3004
ENTRYPOINT ["/app/spearmint-identity"]
