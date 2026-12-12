# Android 17 for the Huawei Mate 20 Pro

This project brings Android 17 to the Huawei Mate 20 Pro (LYA-L29) through
LineageOS, a community-built version of Android. It is still experimental.

## What you need to build

- A 64-bit Intel or AMD PC with Linux and Docker running locally. On Windows,
  use Ubuntu in WSL 2 with Docker Desktop.
- 64 GB of RAM is recommended.
- Plan for 500 GiB of free disk space if you build both Vanilla and GApps.
  Full Android builds need substantial disk space because they compile the
  operating system and keep large intermediate files for later builds.

## Build it

Open a terminal in this folder and choose one command.

```sh
# Without Google apps
bash scripts/build_docker.sh vanilla

# With Google apps
bash scripts/build_docker.sh gapps
```

Allow several hours for the first build. The script downloads the LineageOS
source code and Huawei firmware before compiling Android.

The [build guide](docs/build.md) covers signing and preparing the images for
installation. Follow progress in the [project roadmap](docs/project-roadmap.md).

## License

Original project files are available under the [Apache License 2.0](LICENSE)
unless otherwise noted. Linux kernel code and other upstream material retain
their respective licenses.
