# The image of hereabouts for linux/amd64 and linux/arm64 (PLAN §2.2). From the root of the repository:
#
#   docker buildx build -f image/Dockerfile --platform linux/arm64 -t hereabouts --load .
#
# The last stage is the image. The other targets check it (PLAN §5.3):
#
#   --target check   looks for instructions that old processors lack
#   --target old     the image, on an emulated old processor

# The compiler runs on the native platform and builds for the other one, never in emulation.
FROM --platform=$BUILDPLATFORM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS toolchain
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
ENV DEBIAN_FRONTEND=noninteractive
# The packages of the two architectures come from different servers.
RUN rm /etc/apt/sources.list.d/ubuntu.sources; \
    for source in "amd64 http://archive.ubuntu.com/ubuntu" "arm64 http://ports.ubuntu.com/ubuntu-ports"; do \
      read -r arch uri <<<"$source"; \
      dpkg --add-architecture "$arch"; \
      for suite in noble noble-updates noble-security; do \
        echo "deb [arch=$arch signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] $uri $suite main universe"; \
      done; \
    done >/etc/apt/sources.list
# Clang needs the libgcc of the target too, which comes with its GCC.
RUN apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates clang curl git lld llvm \
      gcc-aarch64-linux-gnu gcc-x86-64-linux-gnu musl-dev:amd64 musl-dev:arm64; \
    rm -rf /var/lib/apt/lists/*
ARG BUILDARCH
ENV BLOOD_VERSION=0.0.25 BLOOD_TOOLCHAIN=local PATH=/opt/blood:$PATH
RUN case "$BUILDARCH" in \
      amd64) name=x86_64 sha256=0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84 ;; \
      arm64) name=arm64 sha256=68a0dd09f4386ee8a39c4120857e015fc94afa1830ca98341bb7a0fb294b2249 ;; \
      *) echo "Blood does not run on $BUILDARCH" >&2; exit 1 ;; \
    esac; \
    archive="$(mktemp)"; \
    curl -fsSL --retry 3 -o "$archive" \
      "https://github.com/anomalyco/blood/releases/download/v$BLOOD_VERSION/blood-$BLOOD_VERSION-linux-$name.tar.gz"; \
    echo "$sha256  $archive" | sha256sum --check; \
    mkdir /opt/blood; \
    tar -xzf "$archive" -C /opt/blood; \
    rm "$archive"
WORKDIR /src
COPY package.blood package.lock ./
RUN grep -F "toolchain: \"$BLOOD_VERSION\"" package.blood; \
    blood pkg fetch

FROM toolchain AS build
COPY . .
ARG TARGETARCH
# An empty value gives the default build, which old processors cannot run. Only to see the checks fail.
ARG BLOOD_CPU=generic
# The binary with names of functions is the one that is checked, and the image gets the same one
# without the names.
RUN case "$TARGETARCH" in \
      amd64) target=x86_64-unknown-linux-musl ;; \
      arm64) target=aarch64-unknown-linux-musl ;; \
      *) echo "there is no image for $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    if [ -z "$BLOOD_CPU" ]; then unset BLOOD_CPU; fi; \
    BLOOD_MUSL_SYSROOT=/usr blood build --release --symbols --target "$target" -o /out/symbols; \
    mkdir -p /out/image/run /out/image/data; \
    llvm-strip --strip-all -o /out/image/hereabouts /out/symbols

FROM build AS check
RUN image/check-instructions.sh "$TARGETARCH" /out/symbols

FROM scratch AS image
# With the empty directories `/run` and `/data`, which Docker does not create.
COPY --from=build /out/image/ /
LABEL org.opencontainers.image.title="hereabouts" \
      org.opencontainers.image.description="A dashboard for the services behind nginx-proxy on a few servers in one local network" \
      org.opencontainers.image.source="https://github.com/mateuszsikora/hereabouts" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="0.1.0-rc.1" \
      hereabouts.dashboard="true"
# Exactly one port, so that nginx-proxy finds it without `VIRTUAL_PORT`.
EXPOSE 8080
# Longer than the 3 seconds of the subcommand, so that its message arrives.
HEALTHCHECK --timeout=5s CMD ["/hereabouts", "healthcheck"]
ENTRYPOINT ["/hereabouts"]

FROM --platform=$BUILDPLATFORM toolchain AS qemu
RUN apt-get update; \
    apt-get install -y --no-install-recommends qemu-user-static

FROM image AS old-arm64
COPY --from=qemu /usr/bin/qemu-aarch64-static /qemu
HEALTHCHECK --timeout=5s CMD ["/qemu", "-cpu", "cortex-a53", "/hereabouts", "healthcheck"]
ENTRYPOINT ["/qemu", "-cpu", "cortex-a53", "/hereabouts"]

FROM image AS old-amd64
COPY --from=qemu /usr/bin/qemu-x86_64-static /qemu
HEALTHCHECK --timeout=5s CMD ["/qemu", "-cpu", "Nehalem", "/hereabouts", "healthcheck"]
ENTRYPOINT ["/qemu", "-cpu", "Nehalem", "/hereabouts"]

FROM old-$TARGETARCH AS old

FROM image
