// Compare three HTTP/1.1 connections in one curl multi handle with the
// Rill pool. Loopback only. Direct, exclusive files and an ordered sync.
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#include <curl/curl.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static uint64_t now_ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec;
}

struct file { int fd; size_t n; };
static uint64_t begin, first;

static size_t receive(char *bytes, size_t width, size_t n, void *ctx) {
    struct file *part = ctx;
    if (!n || width != 1 || n > 524288 - part->n) return 0;
    if (!first) first = now_ns() - begin;
    for (size_t pos = 0; pos < n;) {
        ssize_t written = write(part->fd, bytes + pos, n - pos);
        if (written == -1 && errno == EINTR) continue;
        if (written <= 0) return 0;
        pos += written;
    }
    part->n += n;
    return n;
}

#define SET(name, value) do { if (curl_easy_setopt(e, CURLOPT_##name, value)) return 3; } while (0)
#define MULTI(call) do { if ((call) != CURLM_OK) return 4; } while (0)

int main(int argc, char **argv) {
    if (argc != 5) return 2;
    int port = atoi(argv[1]), rounds = atoi(argv[3]), tls = strcmp(argv[4], "-") != 0;
    if (port < 1 || port > 65535 || rounds < 1 || rounds > 128) return 2;
    struct file out[3] = {0};
    for (int i = 0; i < 3; i++) {
        char path[2048];
        int n = snprintf(path, sizeof path, "%s/%d", argv[2], i);
        if (n <= 0 || (size_t)n >= sizeof path) return 2;
        out[i].fd = open(path, O_CREAT|O_EXCL|O_WRONLY, 0600);
        if (out[i].fd < 0) return 2;
    }
    begin = now_ns();
    if (curl_global_init(CURL_GLOBAL_DEFAULT)) return 3;
    CURLM *pool = curl_multi_init();
    if (!pool) return 3;
    MULTI(curl_multi_setopt(pool, CURLMOPT_MAX_TOTAL_CONNECTIONS, 3L));
    MULTI(curl_multi_setopt(pool, CURLMOPT_MAX_HOST_CONNECTIONS, 3L));
    char address[64];
    snprintf(address, sizeof address, "localhost:%d:127.0.0.1", port);
    struct curl_slist *resolve = curl_slist_append(NULL, address);
    if (!resolve) return 3;
    CURL *handles[3];
    for (int i = 0; i < 3; i++) {
        CURL *e = handles[i] = curl_easy_init();
        if (!e) return 3;
        SET(PROXY, "");
        SET(HTTP_VERSION, (long)CURL_HTTP_VERSION_1_1);
        SET(IPRESOLVE, (long)CURL_IPRESOLVE_V4);
        SET(RESOLVE, resolve);
        SET(ACCEPT_ENCODING, "identity");
        SET(NOSIGNAL, 1L);
        SET(BUFFERSIZE, 131072L);
        SET(TIMEOUT, 45L);
        SET(WRITEFUNCTION, receive);
        SET(WRITEDATA, &out[i]);
        if (tls) SET(CAINFO, argv[4]);
    }
    uint64_t total = 0;
    for (int wave = 0; wave < rounds; wave++) {
        for (int i = 0; i < 3; i++) {
            CURL *e = handles[i];
            char url[128];
            snprintf(url, sizeof url, "%s://localhost:%d/%d/%d", tls ? "https" : "http", port, wave, i);
            SET(URL, url);
            out[i].n = 0;
            MULTI(curl_multi_add_handle(pool, e));
        }
        int active;
        for (;;) {
            MULTI(curl_multi_perform(pool, &active));
            if (!active) break;
            MULTI(curl_multi_poll(pool, NULL, 0, 1000, NULL));
        }
        int pending, finished = 0;
        CURLMsg *event;
        while ((event = curl_multi_info_read(pool, &pending))) {
            if (event->msg != CURLMSG_DONE || event->data.result != CURLE_OK) return 4;
            long code = 0;
            if (curl_easy_getinfo(event->easy_handle, CURLINFO_RESPONSE_CODE, &code) || code != 200) return 4;
            finished++;
        }
        if (finished != 3) return 4;
        for (int i = 0; i < 3; i++) {
            MULTI(curl_multi_remove_handle(pool, handles[i]));
            if (out[i].n != 524288) return 4;
            total += out[i].n;
        }
    }
    for (int i = 0; i < 3; i++) {
#ifdef __APPLE__
        if (fcntl(out[i].fd, F_BARRIERFSYNC, 0) != 0) return 5;
#else
        if (fdatasync(out[i].fd) != 0) return 5;
#endif
    }
    uint64_t elapsed = now_ns() - begin;
    printf("ok %" PRIu64 " %" PRIu64 " %" PRIu64 " true\n", total, first, elapsed);
    for (int i = 0; i < 3; i++) {
        if (close(out[i].fd)) return 5;
        curl_easy_cleanup(handles[i]);
    }
    curl_multi_cleanup(pool);
    curl_slist_free_all(resolve);
    curl_global_cleanup();
    return 0;
}
