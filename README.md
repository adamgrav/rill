# Rill

A small, experimental HTTP/1.1 download client in Blood. Open a connection, ask for a byte range, inspect the response, and pull a slice only when the sink is ready.

This is a local research project. The question is whether a small client can make streaming, cancellation and resumption cheap and predictable enough to justify maintaining a second implementation alongside [Blood’s HTTP package](https://github.com/anomalyco/blood/blob/v0.0.25/pkg/http/README.md).

## Try it locally

The workspace pins Blood 0.0.25 for Apple Silicon macOS and x86-64 Linux. The first Nix invocation needs access to its inputs. Once cached, the normal tests run entirely on loopback with generated files and temporary certificates.

```sh
nix develop .#core -c just test-core
nix develop -c just test
nix develop -c just test-lifetime
```

[Count](examples/count/src/main.blood) is a complete caller. `just consumer` builds it in a fresh workspace with only the two Blood packages, then serves two requests on one connection. It prints the total payload size. [The recovery example](packages/probe/src/recovery.blood) demonstrates a single, conditional suffix request after an interrupted transfer.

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

GET only. ASCII DNS names and IPv4 literals for the authority, origin-form request targets, identity coding, one outstanding request per client, one contiguous range. No cookies, authentication, POST, proxies, HTTP/2 or HTTP/3, pooled scheduling, durable journal, redirects, file publication, or automatic conversion of date-valued waits. There has been no public interoperability campaign or independent release review.

[Measurements and reproduction](MEASUREMENTS.md) include all workload medians, negative results, and what the tests leave open. Keep the existing application transport while these gaps remain.
