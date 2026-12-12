FROM alpine:3.23 AS partition-tools
RUN apk add --no-cache android-tools \
    && mkdir -p /opt/lya-lpunpack \
    && cp -L /usr/bin/lpunpack /lib/ld-musl-x86_64.so.1 \
        /usr/lib/libgcc_s.so.1 /usr/lib/libstdc++.so.6 /usr/lib/libz.so.1 /opt/lya-lpunpack/

FROM debian:trixie-slim
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        android-sdk-libsparse-utils autoconf automake bc bison build-essential \
        ca-certificates curl e2fsprogs erofs-utils file flex fontconfig git git-lfs gnupg \
        libc6-dev-i386 libdeflate-dev libelf-dev libgl1-mesa-dev liblz4-dev liblzma-dev \
        libncurses-dev libssl-dev libtool libx11-dev libxml2-utils libzstd-dev \
        lz4 ninja-build openjdk-21-jdk-headless openssl patch patchelf pkg-config protobuf-compiler \
        python3 python3-pyelftools qemu-user rsync unzip util-linux uuid-dev x11proto-dev xsltproc xz-utils \
        zip zlib1g-dev zstd \
    && rm -rf /var/lib/apt/lists/*

COPY --from=partition-tools /opt/lya-lpunpack /opt/lya-lpunpack
RUN printf '%s\n' '#!/bin/sh' \
        'exec /opt/lya-lpunpack/ld-musl-x86_64.so.1 --library-path /opt/lya-lpunpack /opt/lya-lpunpack/lpunpack "$@"' \
        > /usr/local/bin/lpunpack \
    && chmod 0755 /usr/local/bin/lpunpack

ARG BUILD_UID=1000
ARG BUILD_GID=1000
RUN if [ "$BUILD_UID" != 0 ]; then \
        if ! getent group "$BUILD_GID" >/dev/null; then groupadd -g "$BUILD_GID" lya-build; fi; \
        useradd --no-log-init --no-create-home --non-unique -d /build-home \
            -u "$BUILD_UID" -g "$BUILD_GID" -s /bin/bash lya-build; \
    fi
ENV LC_ALL=C.UTF-8
USER ${BUILD_UID}:${BUILD_GID}
