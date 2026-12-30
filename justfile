default:
    @just --list

# Works in the core shell, without a TLS adapter or curl.
plain:
    mkdir -p .work
    blood lint packages/rill
    blood lint packages/transport
    blood lint packages/probe
    blood test packages/rill
    blood lint packages/probe_plain
    blood build probe_plain.main --release -o .work/plain

consumer:
    python3 -B tests/consumer.py

test-core: plain consumer
    python3 -Bu tests/loopback.py .work/plain
    python3 -Bu tests/interruption.py .work/plain
    python3 -Bu tests/pool.py .work/plain

tls:
    mkdir -p .work
    blood lint packages/secure
    blood lint packages/probe_tls
    "$BLOOD_CC" -std=c17 -Wall -Wextra -Werror packages/secure/native/openssl.c tests/close.c -lssl -lcrypto -o .work/close-test
    .work/close-test
    blood build probe_tls.main --release -o .work/secure

test: plain tls consumer
    blood check
    python3 -Bu tests/loopback.py .work/plain .work/secure
    python3 -Bu tests/interruption.py .work/plain .work/secure
    python3 -Bu tests/pool.py .work/plain .work/secure

# Read RSS and descriptor counts for just the local probe process.
test-lifetime: plain tls
    python3 -Bu tests/lifetime.py .work/plain .work/secure

# TLS + development headers for the matched curl control are in .#bench.
controls:
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p .work
    flags=(-std=c17 -O3 -Wall -Wextra -Werror)
    "$BLOOD_CC" "${flags[@]}" tests/measure.c -o .work/measure
    "$BLOOD_CC" "${flags[@]}" -I"$RILL_CURL_INCLUDE" -L"$RILL_CURL_LIB" -Wl,-rpath,"$RILL_CURL_LIB" tests/control.c -lcurl -o .work/control-nix
    "$BLOOD_CC" "${flags[@]}" -I"$RILL_CURL_INCLUDE" -L"$RILL_CURL_LIB" -Wl,-rpath,"$RILL_CURL_LIB" tests/multi.c -lcurl -o .work/multi
    if [[ $(uname -s) == Darwin ]]; then
        /usr/bin/clang "${flags[@]}" tests/control.c -lcurl -o .work/control
        otool -L .work/control .work/control-nix .work/multi
    else
        cp .work/control-nix .work/control
        ldd .work/control .work/multi
    fi

# Optional upstream control uses Blood’s pinned HTTP reactor and tls.awslc.
reactor:
    python3 -B tests/build_reactor.py
    python3 -B tests/check_reactor.py .work/control-blood

bench rounds="6": plain tls controls
    #!/usr/bin/env bash
    set -euo pipefail
    extra=()
    if [[ $(uname -s) == Darwin ]]; then extra+=(--nix); fi
    python3 -Bu tests/bench.py --rounds {{quote(rounds)}} "${extra[@]}"

# All three connections live in one process. A full grid has 144 rows.
bench-pool: plain tls controls
    python3 -Bu tests/pool_bench.py
