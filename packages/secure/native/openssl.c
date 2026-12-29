// Optional TLS provider. Blood owns the socket, readiness waits, timeouts
// and HTTP protocol. Closing SSL never transfers the descriptor to C.
#include <arpa/inet.h>
#include <errno.h>
#include <limits.h>
#include <openssl/err.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>
#include <stdint.h>
#include <sys/socket.h>

enum { WANT_INPUT = -1, WANT_OUTPUT = -2, UNTRUSTED = -3, BROKEN = -4 };

// Neither a closed peer nor a late close_notify may kill the host process.
// Use a per-socket option on Darwin. On Linux, only the OpenSSL write BIO
// needs a send flag. Never change signal disposition for other threads.
#if defined(__APPLE__)
static int attach(SSL *s, int fd) {
    int yes = 1;
    return setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &yes, sizeof yes) == 0 &&
           SSL_set_fd(s, fd) == 1;
}
#elif defined(__linux__)
static BIO_METHOD *output;
static CRYPTO_ONCE once = CRYPTO_ONCE_STATIC_INIT;

static int transmit(BIO *b, const char *data, int n) {
    BIO_clear_retry_flags(b);
    if (!data || n <= 0) return 0;
    int fd = (int)(intptr_t)BIO_get_data(b);
    ssize_t sent;
    do { sent = send(fd, data, (size_t)n, MSG_NOSIGNAL); } while (sent < 0 && errno == EINTR);
    if (sent < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) BIO_set_retry_write(b);
    return (int)sent;
}

static long control(BIO *b, int command, long number, void *arg) {
    (void)number;
    if (command == BIO_CTRL_FLUSH) return 1;
    if (command != BIO_C_GET_FD) return 0;
    int fd = (int)(intptr_t)BIO_get_data(b);
    if (arg) *(int *)arg = fd;
    return fd;
}

static void prepare_output(void) {
    int index = BIO_get_new_index();
    if (index < 0) return;
    BIO_METHOD *m = BIO_meth_new(index | BIO_TYPE_SOURCE_SINK, "Rill socket");
    if (m && BIO_meth_set_write(m, transmit) && BIO_meth_set_ctrl(m, control)) output = m;
    else BIO_meth_free(m);
}

static int attach(SSL *s, int fd) {
    if (!CRYPTO_THREAD_run_once(&once, prepare_output) || !output) return 0;
    BIO *in = BIO_new_socket(fd, BIO_NOCLOSE);
    if (!in) return 0;
    SSL_set0_rbio(s, in);
    BIO *out = BIO_new(output);
    if (!out) return 0;
    BIO_set_data(out, (void *)(intptr_t)fd);
    BIO_set_init(out, 1);
    SSL_set0_wbio(s, out);
    return 1;
}
#else
#error "Provide a socket-local SIGPIPE policy for this platform"
#endif

uint64_t rill_open(int32_t fd, const char *host, const char *trust) {
    ERR_clear_error();
    if (fd < 0 || !host || !*host || !trust) return 0;
    SSL_CTX *ctx = SSL_CTX_new(TLS_client_method());
    if (!ctx) return 0;
    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
    if (!SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION) ||
        !(*trust ? SSL_CTX_load_verify_locations(ctx, trust, NULL)
                 : SSL_CTX_set_default_verify_paths(ctx))) {
        SSL_CTX_free(ctx);
        return 0;
    }
    SSL *s = SSL_new(ctx);
    SSL_CTX_free(ctx);
    if (!s) return 0;
    SSL_set_hostflags(s, X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS |
                         X509_CHECK_FLAG_NEVER_CHECK_SUBJECT);
    struct in_addr addr;
    if (inet_pton(AF_INET, host, &addr) == 1) {
        if (!X509_VERIFY_PARAM_set1_ip_asc(SSL_get0_param(s), host)) goto fail;
    } else if (!SSL_set_tlsext_host_name(s, host) || !SSL_set1_host(s, host)) {
        goto fail;
    }
    if (!attach(s, fd)) goto fail;
    SSL_set_connect_state(s);
    return (uint64_t)(uintptr_t)s;
fail:
    SSL_free(s);
    return 0;
}

static int result(SSL *s, int n) {
    if (n > 0) return n;
    int e = SSL_get_error(s, n);
    if (e == SSL_ERROR_WANT_READ) return WANT_INPUT;
    if (e == SSL_ERROR_WANT_WRITE) return WANT_OUTPUT;
    if (e == SSL_ERROR_ZERO_RETURN) return 0;
    return SSL_get_verify_result(s) == X509_V_OK ? BROKEN : UNTRUSTED;
}

int32_t rill_handshake(uint64_t id) {
    SSL *s = (SSL *)(uintptr_t)id;
    ERR_clear_error();
    return result(s, SSL_connect(s));
}

int32_t rill_read(uint64_t id, uint8_t *buf, size_t n) {
    if (!n || n > INT_MAX) return BROKEN;
    SSL *s = (SSL *)(uintptr_t)id;
    ERR_clear_error();
    return result(s, SSL_read(s, buf, (int)n));
}

int32_t rill_send(uint64_t id, const uint8_t *buf, size_t n) {
    if (!n || n > INT_MAX) return BROKEN;
    SSL *s = (SSL *)(uintptr_t)id;
    ERR_clear_error();
    return result(s, SSL_write(s, buf, (int)n));
}

void rill_free(uint64_t id, int32_t graceful) {
    SSL *s = (SSL *)(uintptr_t)id;
    // Do not call SSL_shutdown after a fatal result, pending write or
    // incomplete handshake. A clean close gets one nonblocking attempt.
    if (!s) return;
    if (graceful && SSL_is_init_finished(s)) (void)SSL_shutdown(s);
    SSL_free(s);
}
