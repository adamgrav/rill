// Loopback-only control. One easy handle, HTTP/1.1, identical ordered sync.
// No application credentials, redirect handling or default curl settings.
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

struct Sink { int fd; uint64_t count, begin, first; };

static uint64_t now_ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec;
}

static size_t receive(char *bytes, size_t size, size_t n, void *ctx) {
    struct Sink *s = ctx;
    if (!n || size != 1) return 0;
    if (!s->first) s->first = now_ns() - s->begin;
    for (size_t pos = 0; pos < n;) {
        ssize_t written = write(s->fd, bytes + pos, n - pos);
        if (written == -1 && errno == EINTR) continue;
        if (written <= 0) return 0;
        pos += (size_t)written;
    }
    s->count += n;
    return n;
}

#define SET(name, value) do { if (curl_easy_setopt(e, CURLOPT_##name, value)) return 3; } while (0)

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts(curl_version());
        return 0;
    }
    if (argc != 6 || argv[2][0] != '/' || strchr(argv[2], '\r') || strchr(argv[2], '\n')) return 2;
    int port = atoi(argv[1]);
    int count = atoi(argv[4]);
    if (port < 1 || port > 65535 || count < 1 || count > 10000) return 2;
    int tls = strcmp(argv[5], "-") != 0;
    char url[512], address[64];
    int length = snprintf(url, sizeof url, "%s://localhost:%d%s", tls ? "https" : "http", port, argv[2]);
    if (length <= 0 || (size_t)length >= sizeof url) return 2;
    snprintf(address, sizeof address, "localhost:%d:127.0.0.1", port);
    struct Sink s = { .fd = open(argv[3], O_CREAT|O_EXCL|O_WRONLY, 0600) };
    if (s.fd == -1) return 2;
    s.begin = now_ns();
    if (curl_global_init(CURL_GLOBAL_DEFAULT)) return 2;
    CURL *e = curl_easy_init();
    if (!e) return 2;
    struct curl_slist *resolve = curl_slist_append(NULL, address);
    if (!resolve) return 2;
    SET(URL, url);
    SET(RESOLVE, resolve);
    SET(IPRESOLVE, (long)CURL_IPRESOLVE_V4);
    SET(HTTP_VERSION, (long)CURL_HTTP_VERSION_1_1);
    SET(PROXY, "");
    SET(NOSIGNAL, 1L);
    SET(ACCEPT_ENCODING, "identity");
    SET(BUFFERSIZE, 131072L);
    SET(TIMEOUT, 60L);
    SET(WRITEFUNCTION, receive);
    SET(WRITEDATA, &s);
    if (tls) SET(CAINFO, argv[5]);
    for (int i = 0; i < count; ++i) {
        CURLcode code = curl_easy_perform(e);
        long response = 0;
        curl_easy_getinfo(e, CURLINFO_RESPONSE_CODE, &response);
        if (code != CURLE_OK || response != 200) {
            fprintf(stderr, "control failed %s, HTTP %ld\n", curl_easy_strerror(code), response);
            return 4;
        }
    }
#ifdef __APPLE__
    if (fcntl(s.fd, F_BARRIERFSYNC, 0) != 0) return 5;
#else
    if (fdatasync(s.fd) != 0) return 5;
#endif
    uint64_t elapsed = now_ns() - s.begin;
    printf("ok %" PRIu64 " %" PRIu64 " %" PRIu64 " true\n", s.count, s.first, elapsed);
    curl_easy_cleanup(e);
    curl_slist_free_all(resolve);
    curl_global_cleanup();
    return close(s.fd) ? 5 : 0;
}
