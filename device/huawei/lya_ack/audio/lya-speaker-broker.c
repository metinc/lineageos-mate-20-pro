// SPDX-License-Identifier: Apache-2.0
// Keep raw audio device access outside the audio HAL.
#define _GNU_SOURCE
#include <cutils/sockets.h>
#include <errno.h>
#include <fcntl.h>
#include <private/android_filesystem_config.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>

#define FRAME_BYTES 4
#define MAX_PACKET (1024 * FRAME_BYTES)
#define LYA_VOICE_SET_MUTE _IOW('L', 0x07, uint32_t)

static bool reply(int peer, int result)
{
    int32_t status = result;
    return send(peer, &status, sizeof(status), MSG_NOSIGNAL) == sizeof(status);
}

static bool is_audio_peer(int peer)
{
    struct ucred cred;
    socklen_t size = sizeof(cred);
    return !getsockopt(peer, SOL_SOCKET, SO_PEERCRED, &cred, &size) &&
           size == sizeof(cred) && cred.uid == AID_AUDIOSERVER;
}

static void play(int peer)
{
    int speaker = open("/dev/lya-speaker", O_WRONLY | O_CLOEXEC);
    if (!reply(peer, speaker < 0 ? -errno : 0) || speaker < 0)
        goto done;

    for (;;) {
        uint8_t pcm[MAX_PACKET];
        ssize_t size = recv(peer, pcm, sizeof(pcm), MSG_TRUNC);
        if (size <= 0)
            break;
        if (size > MAX_PACKET || size % FRAME_BYTES) {
            reply(peer, -EINVAL);
            break;
        }
        ssize_t written;
        do {
            written = write(speaker, pcm, size);
        } while (written < 0 && errno == EINTR);
        int status = written < 0 ? -errno : written == size ? 0 : -EIO;
        if (!reply(peer, status) || status)
            break;
    }
done:
    if (speaker >= 0)
        close(speaker);
}

/* Each capture request carries a uint32_t frame count. A zero status is
 * followed by exactly that many stereo S16_LE frames in a second packet. */
static void record(int peer)
{
    int mic = open("/dev/lya-microphone", O_RDONLY | O_CLOEXEC);
    if (mic < 0) {
        reply(peer, -errno);
        return;
    }
    if (!reply(peer, 0))
        goto done;

    for (;;) {
        uint32_t frames;
        ssize_t size = TEMP_FAILURE_RETRY(recv(peer, &frames, sizeof(frames), MSG_TRUNC));
        if (size <= 0)
            break;
        if (size != sizeof(frames) || !frames || frames > MAX_PACKET / FRAME_BYTES) {
            reply(peer, -EINVAL);
            break;
        }

        uint8_t pcm[MAX_PACKET];
        size_t bytes = frames * FRAME_BYTES;
        size_t filled = 0;
        while (filled < bytes) {
            ssize_t n = TEMP_FAILURE_RETRY(read(mic, pcm + filled, bytes - filled));
            if (n <= 0) {
                reply(peer, n < 0 ? -errno : -EIO);
                goto done;
            }
            filled += n;
        }
        if (!reply(peer, 0) ||
            TEMP_FAILURE_RETRY(send(peer, pcm, bytes, MSG_NOSIGNAL)) != (ssize_t)bytes)
            break;
    }
done:
    close(mic);
}

static void voice_call(int peer)
{
    int voice = open("/dev/lya-voice", O_RDONLY | O_CLOEXEC);
    if (voice < 0) {
        reply(peer, -errno);
        return;
    }
    if (reply(peer, 0)) {
        uint32_t mute;
        ssize_t size;
        while ((size = TEMP_FAILURE_RETRY(recv(peer, &mute, sizeof(mute), MSG_TRUNC))) > 0) {
            int status = -EINVAL;
            if (size == sizeof(mute) && mute <= 1)
                status = ioctl(voice, LYA_VOICE_SET_MUTE, &mute) < 0 ? -errno : 0;
            if (!reply(peer, status) || status)
                break;
        }
    }
    close(voice);
}

int main(int argc, char **argv)
{
    const bool capture = argc == 2 && !strcmp(argv[1], "capture");
    const bool voice = argc == 2 && !strcmp(argv[1], "voice");
    if (argc != 1 && !capture && !voice)
        return 1;
    const char *name = voice ? "lya-voice" : capture ? "lya-microphone" : "lya-speaker";
    int listener = android_get_control_socket(name);
    if (listener < 0 || listen(listener, 1)) {
        perror("lya-speaker-broker listen");
        return 1;
    }

    for (;;) {
        int peer = accept4(listener, NULL, NULL, SOCK_CLOEXEC);
        if (peer < 0) {
            if (errno == EINTR)
                continue;
            perror("lya-speaker-broker accept");
            break;
        }
        if (is_audio_peer(peer)) {
            if (voice)
                voice_call(peer);
            else if (capture)
                record(peer);
            else
                play(peer);
        }
        close(peer);
    }
    return 1;
}
