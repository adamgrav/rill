# Contributing to Rill

Start with a small loopback example and describe the bytes you expected the caller to receive. Include the operating system, Blood version and failing command. Use synthetic data. Leave live URLs, headers, keys, certificates and local paths out of reports.

## Pick the smallest useful test

Run these commands from the repository root with Nix flakes enabled. Use the pinned shell and a clean checkout. The first Nix invocation fetches its own dependencies.

```sh
export BLOOD_NO_VERDICT_CACHE=1 BLOOD_OFFLINE=1
nix develop .#core -c just test-core
nix develop -c just test
nix develop -c just test-lifetime
```

- **Parser and transport** — Add a focused test in [the decoder](packages/rill/src) or the [loopback fixtures](tests). Check split input, end of stream, early cancellation and the next request on a reused connection where relevant.
- **Consumers** — Keep [Count](examples/count) building from the two independent packages. The core suite copies them to a temporary workspace and exercises single, pooled and event-driven transfers.
- **TLS** — Run the complete suite for adapter changes. It creates a temporary local trust root. Keep the optional OpenSSL adapter separate from the parser.
- **Lifetime** — Run the last command after changes to sockets, buffers or connection reuse. Record the platform and descriptor counts.

Keep the root MIT license and all three package copies identical. Run the independent consumer test after moving package files.

## Performance reports

Follow the [measurement procedure](MEASUREMENTS.md) in a separate shell. Its optional comparison clients need additional downloads. Record the commit, toolchain, TLS backend, file sizes, connection counts and all trials. Report capped and uncapped results separately. Include cases that got slower. Validate output bytes before comparing timings.
