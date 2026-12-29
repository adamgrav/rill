// The OpenSSL adapter neither owns the descriptor nor changes SIGPIPE
// disposition in an embedding process. A peer can leave before ClientHello.
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/socket.h>
#include <unistd.h>

uint64_t rill_open(int32_t, const char *, const char *);
int32_t rill_handshake(uint64_t);
void rill_free(uint64_t, int32_t);

int main(void) {
    int pair[2];
    assert(signal(SIGPIPE, SIG_DFL) != SIG_ERR);
    for (int i = 0; i < 8; ++i) {
        assert(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0);
        uint64_t client = rill_open(pair[0], "localhost", "");
        if (!client) { perror("open"); return 1; }
        assert(close(pair[1]) == 0);
        assert(rill_handshake(client) < 0);
        rill_free(client, 0);
        assert(fcntl(pair[0], F_GETFD) != -1);
        assert(close(pair[0]) == 0);
        struct sigaction action;
        assert(sigaction(SIGPIPE, NULL, &action) == 0);
        assert(action.sa_handler == SIG_DFL);
    }
    puts("Early peer closure, SIGPIPE and descriptor ownership passed");
    return 0;
}
