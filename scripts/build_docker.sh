#!/usr/bin/env bash
# Run the Android userspace build in a local Docker container.
set -euo pipefail

usage() {
    cat <<'HELP'
Usage: bash scripts/build_docker.sh COMMAND

  image                   Build the Docker toolchain image.
  doctor                  Check the container's tools and host storage.
  sync                    Initialize and sync the pinned Android checkout.
  stock [EXTRACTOR_ARGS]  Prepare or verify the Huawei files needed for the build.
  bootstrap               Prepare the shared R18 build inputs.
  vanilla [--check]       Set up and build Vanilla, or check its prepared configuration.
  gapps [--check]         Set up and build GApps, or check its prepared configuration.
HELP
}

case "${1:-}" in
    -h|--help) usage; exit 0 ;;
    image|doctor|sync|stock|bootstrap|vanilla|gapps) action=$1; shift ;;
    *) usage >&2; exit 2 ;;
esac
case "$action" in
    stock) ;;
    vanilla|gapps)
        if (( $# > 1 )) || [[ $# == 1 && $1 != --check ]]; then usage >&2; exit 2; fi
        ;;
    *)
        if (( $# )); then usage >&2; exit 2; fi
        ;;
esac

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
    echo 'Use a local Docker daemon on an x86-64 Linux host.' >&2
    exit 1
fi
command -v docker >/dev/null || { echo 'Docker is required.' >&2; exit 1; }
endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
if [[ $endpoint != unix://* ]]; then
    echo 'Use a local Docker Unix socket so the container can mount this checkout.' >&2
    exit 1
fi
docker info --format '{{.ServerVersion}}' >/dev/null
uid=$(id -u)
gid=$(id -g)
dockerfile_sha=$(sha256sum "$root/docker/Dockerfile")
image="lya-android-build:${dockerfile_sha:0:16}-$uid-$gid"
if [[ $action == image ]] || ! docker image inspect "$image" >/dev/null 2>&1; then
    # A Dockerfile on stdin has no filesystem context. The checkout and its
    # private build inputs are never sent to the image builder.
    docker build --platform linux/amd64 --tag "$image" \
        --build-arg "BUILD_UID=$uid" --build-arg "BUILD_GID=$gid" - < "$root/docker/Dockerfile"
fi
if [[ $action == image ]]; then exit 0; fi

user_state="$root/work/docker-build"
mkdir -p -- "$user_state/home" "$user_state/tmp"
stock=(python3 scripts/prepare_lya_stock.py --camera-if-available
       --dump-erofs /usr/bin/dump.erofs --fsck-erofs /usr/bin/fsck.erofs)

case "$action" in
    doctor)
        command=(bash -euc '
            for tool in python3 git git-lfs java keytool cc autoreconf pkg-config debugfs mke2fs \
                dump.erofs fsck.erofs simg2img lpunpack patchelf protoc qemu-aarch64; do
                command -v "$tool"
            done
            python3 -c "import sys; assert sys.version_info >= (3, 11)"
            java -version
            dump.erofs --help 2>&1 | grep -- --path
            fsck.erofs --help 2>&1 | grep -- --extract
            fsck.erofs --help 2>&1 | grep -F -- "--[no-]preserve"
            lpunpack -h 2>&1 | grep -i usage
            test -w "$PWD/work" && test -w "$HOME" && test -w /tmp
            df -h "$PWD/work"
        ')
        ;;
    sync) command=(bash -ec 'bash scripts/init_sources.sh; bash scripts/sync.sh') ;;
    stock) command=("${stock[@]}" "$@") ;;
    bootstrap) command=(bash scripts/build_ack_user.sh bootstrap) ;;
    vanilla|gapps)
        if [[ ${1:-} == --check ]]; then
            command=(bash scripts/build_ack_user.sh "$action" --check)
        else
            command=(bash -ec '
                variant=$1
                shift
                bash scripts/init_sources.sh
                if [[ ! -f work/source-sync-complete ]]; then bash scripts/sync.sh; fi
                "$@"
                bash scripts/build_ack_user.sh bootstrap
                bash scripts/build_ack_user.sh "$variant"
            ' lya-build "$action" "${stock[@]}")
        fi
        ;;
esac

exec docker run --rm --init --platform linux/amd64 \
    --mount "type=bind,source=$root,target=$root" \
    --mount "type=bind,source=$user_state/home,target=/build-home" \
    --mount "type=bind,source=$user_state/tmp,target=/tmp" \
    --workdir "$root" --env HOME=/build-home --env LYA_USER_CONTAINER_BUILD=1 \
    --env SYNC_JOBS --env GOMEMLIMIT --env NINJA_HIGHMEM_NUM_JOBS \
    "$image" "${command[@]}"
