# Contributing to Rill

Start with a small loopback example and describe the bytes you expected the caller to receive. Include the operating system, Blood version and failing command. Use synthetic data. Leave live URLs, headers, keys, certificates and local paths out of reports.

## Test environment

See [Try it locally](README.md#try-it-locally) for the basic tools and optional Nix setup. If you use the default flake, the compiler and OpenSSL paths are already configured.

For a manual TLS setup, set `BLOOD_CC` to a compiler that can find the OpenSSL headers and libraries. Blood can clear compiler search paths before compiling the native adapter. If OpenSSL is outside the system paths, use a small wrapper to set them when Clang runs.

For example, on macOS with Homebrew’s `openssl@3` installed, run this from the repository root.

```sh
mkdir -p .work
openssl_prefix="$(brew --prefix openssl@3)"
export PATH="$openssl_prefix/bin:$PATH"
cat > .work/openssl-cc <<SH
#!/bin/sh
export CPATH="$openssl_prefix/include"
export LIBRARY_PATH="$openssl_prefix/lib"
exec /usr/bin/clang "\$@"
SH
chmod +x .work/openssl-cc
export BLOOD_CC="$PWD/.work/openssl-cc"
```

The wrapper stays in the ignored `.work` directory. In a new shell, set `PATH` and `BLOOD_CC` again or use the default flake.

## Pick the smallest useful test

Run from the repository root. To force a fresh offline test run, set `BLOOD_NO_VERDICT_CACHE=1` and `BLOOD_OFFLINE=1` in the test shell.

```sh
just test-core
just test
just test-lifetime
```

- **Parser and transport** — Add a focused test in [the decoder](packages/rill/src) or the [loopback fixtures](tests). Check split input, end of stream, early cancellation and the next request on a reused connection where relevant.
- **Consumers** — Keep [Count](examples/count) building from the two independent packages. The core suite copies them to a temporary workspace and exercises single, pooled and event-driven transfers.
- **TLS** — Run the complete suite for adapter changes. It creates a temporary local trust root. Keep the optional OpenSSL adapter separate from the parser.
- **Lifetime** — Run the last command after changes to sockets, buffers or connection reuse. Record the platform and descriptor counts.

Keep the root MIT license and all three package copies identical. Run the independent consumer test after moving package files.

## Performance reports

Follow the [measurement procedure](MEASUREMENTS.md) in a separate shell. Its optional comparison clients need additional downloads. Record the commit, toolchain, TLS backend, file sizes, connection counts and all trials. Report capped and uncapped results separately. Include cases that got slower. Validate output bytes before comparing timings.
