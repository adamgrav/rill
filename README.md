# Rill

A small, experimental HTTP/1.1 download client in Blood. Open a connection, ask for a byte range, inspect the response, and pull a slice only when the sink is ready.

Rill supports GET and single byte ranges. The caller handles DNS, redirects and retries. Read the [limits](#scope) before using it outside the examples.

The [measurements](MEASUREMENTS.md) compare throughput, CPU time and memory with libcurl and [Blood’s HTTP package](https://github.com/anomalyco/blood/blob/v0.0.28/pkg/http/README.md).

## Try it locally

From the repository root, use Blood 0.0.28, Clang, Python 3 and `just`. On macOS, install the Xcode command line tools. The tests use loopback connections and temporary files.

```sh
just test-core
```

For the TLS and lifetime suites, install OpenSSL 3 with its headers and command-line tool. Set `BLOOD_CC` to a compiler that can find the OpenSSL headers and libraries. The [setup notes](CONTRIBUTING.md#test-environment) include a macOS example.

```sh
just test
just test-lifetime
```

**Optional Nix setup.** The default flake includes the TLS tools on Apple silicon macOS and x86-64 Linux. With direnv configured, review `.envrc` and run `direnv allow` once. Otherwise, enter `nix develop` once per shell. For the core suite alone, `nix develop .#core` omits OpenSSL. On NixOS enable `nix-ld` for the upstream compiler.

[Count](examples/count/src/main.blood) is a complete caller. `just consumer` builds it in a fresh workspace with only the two Blood packages, then checks a single connection and a pool of two. It prints the total payload size. [The recovery example](packages/probe/src/recovery.blood) demonstrates a single, conditional suffix request after an interrupted transfer.

## Use it in another workspace

For plain HTTP, copy the complete [rill](packages/rill) and [transport](packages/transport) directories, including their licenses, into a Blood 0.0.28 workspace under `packages/`. Include `"packages/*"` in the workspace members. The package in `transport` is named `rill.net`.

Add these entries to the caller’s `deps` and grant the caller `.Net` and `.Clock`. See [Count’s manifest](examples/count/package.blood) for a runnable example with argument handling and output.

```blood
Dep { name: "rill" }
Dep { name: "rill.net", caps: [.Net, .Clock] }
```

For HTTPS with OpenSSL, also copy [secure](packages/secure), supply the native headers and libraries, and opt into its FFI as in the [TLS probe manifest](packages/probe_tls/package.blood). The probe itself uses [shared test code](packages/probe). Only the example needs that code.

## A pull loop

```blood
fn payload(port: u16) -> u64 needs { rill.net.Network } fails { rill.Error } {
    let source = rill.net.Origin { ip: "127.0.0.1", host: "localhost", port }
    let connection = rill.net.Client.connect(source, rill.net.Limits {}, { => false })?
    defer rill.net.Client.close(move connection)
    let count: u64 = 0
    for target in ["/file", "/chunk"] {
        connection.get(target, .None, { => false })?
        if connection.response().code != 200 { fail rill.Error.Protocol }
        loop {
            let bytes = connection.read({ => false })?
            if bytes.is_empty() { break }
            count += bytes.len()
        }
    }
    count
}
```

The example provides `std.sys.Host` and `rill.net.Tls.Unavailable`. For HTTPS use [the TLS example](packages/probe_tls/src/main.blood), supply a trusted CA file where needed, and set `secure: true`. The app chooses an IP address and an authority separately. The authority supplies the Host header and the TLS peer identity. There is no implicit DNS or redirect.

## Multiple downloads

[Pool](packages/transport/src/pool.blood) keeps **1–16 active and idle connections in total** to a single immutable origin. Open a different pool for a different destination, TLS setup or network path. Never repurpose an existing socket for a new origin. The caller owns the pool and chooses the order in which to service responses. Close it on exit. The [count example](examples/count/src/main.blood) starts two requests and uses one of the returned sockets for a third.

```blood
let pool = rill.net.Pool.new(move source, rill.net.Limits {}, 2, 15000)?
defer rill.net.Pool.close(move pool)
let one = pool.start("/file", .None, { => false })?
let two = pool.start("/chunk", .None, { => false })?
```

* `start` opens a socket when needed, completes any TLS handshake and sends the request. It returns an `Exchange` before waiting for a response. These setup steps are sequential. `headers(id, stop)` waits for the final header. `get` combines both steps. If setup or `get` fails there is no handle to release.
* Check each response before saving. `read` and `read_into` take the handle first. Consume borrowed slices before any other operation on the pool.
* Use a handle only on the pool that issued it. After a successful `start` or `get`, call `release(id)` exactly once, even on failure, or close the entire pool. A fully consumed healthy socket returns to the idle list. Releasing early or after failure closes it. A full pool and an expired handle return `State`.
* The last argument to `new` is the maximum idle age in milliseconds, between 1 and 600,000. Checkout prunes stale connections. Call `prune` to do so earlier. No background timer, automatic retry or unbounded wait for pool capacity.

### Waiting for whichever file can make progress

For independent files, send the requests with `start` and use [`next`](packages/transport/src/progress.blood) in a single pull loop. The [ready example](examples/count/src/main.blood) runs this code in a separate workspace.

```blood
let output = std.bytes.Bytes.new()
let count: u64 = 0
while pool.active() > 0 {
    let event = pool.next(mut output, { => false })?
    if event.id != one && event.id != two { fail rill.Error.State }
    match event.kind {
        .Headers => {
            if pool.response(event.id)?.code != 200 { fail rill.Error.Protocol }
        }
        .Data => { count += output.len() }
        .Complete => { let _ = pool.release(event.id)? }
        .Failed { issue } => fail issue
    }
}
```

Each call reports one exchange. A header event arrives before any body data for a request begun with `start`. If you already obtained headers via `get` or `headers`, `next` continues with the body. The buffer only contains data for the current `Data` event. Use the handle to choose a sink and consume the bytes before calling again. `Complete` and `Failed` are terminal. Release each handle, or close the pool as the example does on failure.

The pool checks buffered bytes in turn and parks on a shared poller when every response needs more input. An exchange failure is local to that handle. Cancelling `next` stops the wait and leaves exchanges live. Release individual handles to abandon them, or call again. Close the pool on a poller error. An empty set of pending responses returns `State`. The caller still performs setup and disk writes synchronously. A slow sink can delay other responses. This loop does not impose file order or validate a final digest.

## Contracts

| Package | Responsibility |
| --- | --- |
| [rill](packages/rill/src) | Pure request serialization, bounded response framing, byte intervals and response checks. No system capabilities. |
| [rill.net](packages/transport/src/client.blood) | A linear client, nonblocking socket, timers and a 128 KiB receive window. Uses the caller’s TLS effect. |
| [rill.openssl](packages/secure) | Optional native adapter. Uses OpenSSL’s [peer verification](https://docs.openssl.org/3.5/man3/SSL_CTX_set_verify/) and [hostname checks](https://docs.openssl.org/3.5/man3/SSL_set1_host/). The caller retains socket ownership. |

* `get` returns after the final response header. Inspect the status before writing. A server delay is available as raw `retry_after`, even if the body stalls. Decide when to retry in the caller.
* Each `read` borrows a slice. Consume it before the next operation. An empty slice means completion. A premature end of a fixed or chunked body fails. A close-delimited response has no independent length guarantee.
* `read_into(mut output, stop)` is optional when doing one file write per small slice costs too much. It clears the supplied `std.bytes.Bytes`, waits for the first payload and collects more **only while available**. It returns fewer than 256 KiB from at most 64 slices. Zero means the response ended. Reuse the output buffer. On failure it can contain a provisional prefix, as shown in the [recovery example](packages/probe/src/recovery.blood). The caller must handle the error, discard the connection and verify any retained bytes before publication.
* Reuse requires a drained, reusable response. A peer can still close an idle socket at any time. Close the client on failure or cancellation. There is no automatic replay.
* Intervals use inclusive endpoints. Supply a previous strong ETag and representation size when resuming. Require 206 and verify the completed file before publishing. A full 200 in response to a range fails. The application decides how to handle 416 and whether to discard an old partial.
* The default budgets are 15 s to connect, 45 s idle and 300 s per request. Poll waits check cancellation at intervals up to 50 ms. Time spent in caller work counts against the request budget. Cancellation is cooperative. A blocking sink or trust-store operation can delay it.
* The decoder permits up to eight provisional responses, 32 KiB of aggregate response headers, 8 KiB per line, and 8 KiB of trailers. It supports a strict subset of the [HTTP/1.1 framing rules](https://www.rfc-editor.org/rfc/rfc9112.html). It discards unneeded header fields. The caller must enforce any disk-space or total-output limit.

## Scope

GET only. ASCII DNS names and IPv4 literals for the authority, origin-form request targets, identity coding, one outstanding request per socket, one contiguous range. No cookies, authentication, POST, proxies, HTTP/2 or HTTP/3, background scheduling, durable journal, redirects, file publication, or automatic conversion of date-valued waits. There has been no public interoperability campaign or independent release review.

[The Blood 0.0.28 comparison](MEASUREMENTS.md#blood-0028-and-https) includes first-party HTTP and HTTPS streaming. The optional benchmark uses a native AWS-LC provider from Blood’s package catalog. [Measurements and reproduction](MEASUREMENTS.md) include the 15-case client comparison, negative results and test limitations. Keep the existing application transport while these gaps remain.


## Contributing and license

See [Contributing](CONTRIBUTING.md) for the test matrix and how to report a comparison. Rill’s original code is [MIT licensed](LICENSE) by Countermatter. Each reusable package carries a copy. The optional TLS adapter links against OpenSSL. The separate comparison tools use libcurl and Blood’s optional AWS-LC provider. Those dependencies retain their own licenses.
