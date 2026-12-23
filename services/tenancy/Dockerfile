# Multi-stage llmlang build -> FROM scratch distroless runtime for Spearmint Tenancy (/api/v2/tenancy)
#
# Prerequisite: build the cacheable localhost/llmlang-builder:2.0.3 intermediate once
# (fetches the prebuilt llmlang GitHub release with prebuilt runtime; zero Rust/Cargo):
#   podman build --platform linux/amd64 \
#     -f services/Dockerfile.llmlang-builder \
#     --build-arg LLMLANG_VERSION=v2.0.3 \
#     -t localhost/llmlang-builder:2.0.3 .
#
# Fast inner-loop service build (~13 MB scratch image, 7 shared libs, portable x86-64-v2):
#   podman build --platform linux/amd64 \
#     -f services/tenancy/Dockerfile \
#     --build-arg LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:2.0.3 \
#     -t localhost/spearmint-tenancy:0.1.7 .

ARG LLMLANG_BUILDER_IMAGE=localhost/llmlang-builder:2.0.3

FROM ${LLMLANG_BUILDER_IMAGE} AS build
WORKDIR /src
COPY services/common/spearmint_common.llm ./common/spearmint_common.llm
COPY services/tenancy/tenancy.llm ./tenancy.llm
RUN LLM_CPU=x86-64-v2 /opt/llmlang/llmlang /src/common/spearmint_common.llm -I /opt/llmlang/lib --emit-sig -o /src/common/spearmint_common.o && \
    LLM_CPU=x86-64-v2 /opt/llmlang/llm-clang -I /opt/llmlang/lib -I /src/common /src/common/spearmint_common.o /src/tenancy.llm -o /src/spearmint-tenancy && \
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
