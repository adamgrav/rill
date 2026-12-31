# Rill measurements

Under a shared bandwidth limit the readers often finish at about the same speed. On uncapped local connections the order depends on the platform, the sink and when the test runs. The [buffered read comparison](#choosing-a-read-method) includes two runs of identical Mac binaries with very different results. These are small, local experiments.

## Benchmark setup

Start with the [TLS test environment](CONTRIBUTING.md#test-environment). The comparison also needs libcurl headers and libraries. Set `RILL_CURL_INCLUDE` to the directory containing `curl/curl.h` and `RILL_CURL_LIB` to the library directory. The macOS control also uses the system libcurl.

For the pinned comparison builds, enter `nix develop .#bench` once. This adds the libcurl paths to the normal test environment. Use a shell with network access for the first fetch of optional packages.

## Blood 0.0.28 and HTTPS

The [optional reactor control](tests/upstream) now accepts HTTPS using Blood’s [tls.awslc](https://github.com/anomalyco/blood/blob/v0.0.28/pkg/tls/awslc/README.md) with its pinned native AWS-LC library. HTTP continues to use `tls.Disabled`. The control accepts only a fixed loopback resource and takes the temporary CA on the command line. The [smoke check](tests/check_reactor.py) verifies HTTP and HTTPS reuse, payloads and rejection of the wrong authority or address. This dependency and the temporary trust store are confined to the comparison. The normal Rill packages have no new dependencies.

On the same Apple Silicon host, 12 rounds of each of the 15 cases produced 720 checked downloads or groups of downloads. Each client appeared in each position three times, with each immediate predecessor equally represented. The table shows median throughput in MiB/s and process CPU time in milliseconds. “System” means macOS libcurl. “Pinned” means the Nix libcurl using OpenSSL. Rill uses OpenSSL here. The Blood column includes the native TLS provider on HTTPS.

| Case | Rill | Blood | System | Pinned |
| --- | ---: | ---: | ---: | ---: |
| 64 MiB HTTP | 1954.5 / 20.6 | 863.9 / 63.6 | 1162.9 / 43.1 | 947.3 / 55.7 |
| 64 MiB chunked HTTP | 1683.2 / 26.5 | 856.2 / 64.3 | 1111.6 / 45.2 | 961.3 / 55.3 |
| 32 × 256 KiB HTTP (reuse) | 534.7 / 5.3 | 380.2 / 10.7 | 329.7 / 11.2 | 241.4 / 20.8 |
| 6 × 1 MiB HTTP (40 ms delay) | 21.2 / 9.4 | 20.3 / 18.9 | 20.0 / 18.3 | 19.6 / 29.8 |
| 3 × 32 MiB HTTP | 2239.5 / 47.3 | 1836.3 / 119.8 | 1815.1 / 104.1 | 1528.8 / 131.3 |
| 3 × 32 MiB chunked HTTP | 1921.9 / 77.8 | 1307.8 / 157.1 | 1348.5 / 138.8 | 1170.3 / 173.5 |
| 3 × 12 × 256 KiB HTTP (reuse) | 552.7 / 12.7 | 486.6 / 20.6 | 311.9 / 30.7 | 223.5 / 66.1 |
| 32 MiB HTTPS | 733.1 / 35.2 | 610.7 / 43.7 | 118.9 / 256.2 | 587.5 / 44.1 |
| 16 × 256 KiB chunked HTTPS (reuse) | 214.8 / 10.7 | 240.9 / 8.4 | 82.9 / 37.2 | 138.1 / 19.3 |
| 3 × 16 MiB HTTPS | 1080.7 / 87.9 | 1115.5 / 90.6 | 305.8 / 416.1 | 905.8 / 112.4 |
| 48 MiB HTTP at 64 MiB/s | 62.9 / 36.5 | 62.0 / 86.6 | 62.4 / 57.4 | 61.1 / 73.6 |
| 3 × 16 MiB HTTP sharing 64 MiB/s | 61.9 / 48.3 | 61.5 / 111.4 | 60.7 / 101.9 | 57.1 / 153.2 |
| 48 MiB HTTPS at 64 MiB/s | 61.9 / 103.3 | 62.5 / 142.5 | 62.0 / 503.6 | 61.0 / 122.8 |
| 3 × 16 MiB HTTPS sharing 64 MiB/s | 61.9 / 162.3 | 62.2 / 156.8 | 61.6 / 535.5 | 60.5 / 189.0 |
| 256 MiB HTTP | 2713.1 / 71.7 | 893.5 / 244.2 | 1333.8 / 166.4 | 1268.6 / 166.6 |

For the capped single HTTPS file the median maximum resident set was 7.36 MiB for Rill, 3.88 for Blood, 7.53 for system curl and 13.45 for pinned curl. The CPU measurements include process startup, the read loop and file writes. In three-file cases CPU sums three processes. The controls differ in TLS backend and startup cost. The first-party client uses a loopback IP while the others use the same address with a localhost authority. The generated certificate covers both. These observations cannot isolate the cost of the parser or predict Internet download rates, battery lifetime or end-to-end app performance. The Mac also did other work during this run.

Run from the repository root on Apple silicon after the [benchmark setup](#benchmark-setup). The first fetch of Blood's optional packages and AWS-LC archive needs network access.

```sh
just plain tls controls reactor
python3 -Bu tests/bench.py --nix --blood --rounds 12 > .work/clients28.jsonl
python3 -B tests/results.py --expect 720 .work/clients28.jsonl > .work/clients28.csv
```

## Earlier measurements with Blood 0.0.25

The 2026-12-30 run used source `743165a` with Blood 0.0.25, release builds, generated payloads and a Python loopback server. [The runner](tests/bench.py) verifies the HTTP version, identity coding, request and connection counts, file length and SHA-256 before emitting a row. Each process writes a new file, issues an ordered flush and exits. Three-file cases launch **three processes** behind a barrier. They do not measure an integrated scheduler.

* Apple Silicon, macOS 27.3.1. System libcurl 8.14.1 reports LibreSSL 3.3.6 and SecureTransport. Pinned libcurl 8.23.0 and Rill use OpenSSL 3.5.9. Blood’s separately pinned HTTP reactor is a cleartext control. Eight rounds in four balanced orders for each cleartext case and six permutations for each TLS case produced 410 measurements.
* x86-64 Linux guest. Pinned libcurl 8.23.0 and Rill share OpenSSL 3.5.9. Four alternating rounds produced 120 measurements. VM load and server cost are uncontrolled across machines. Compare clients within one machine.

The wall clock spans process start through exit, including the wrapper. CPU is summed across the child processes. Each result also records time to first payload, longest setup-through-flush time and maximum single-process resident memory. macOS adds summed peak footprints, interrupt wakeups and a process energy estimate. Summed peaks need not coincide. No server cost is charged to the clients. Energy and wakeups depend strongly on scheduling.

## Median delivered MiB/s

| Workload | Mac Rill | Mac system | Mac pinned | Mac Blood | Linux Rill | Linux pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `fixed` | 1708.9 | 1202.2 | 1034.5 | 877.6 | 1017.1 | 859.2 |
| `chunked` | 1566.5 | 1159.2 | 998.6 | 880.5 | 828.9 | 752.9 |
| `large` | 2781.9 | 1549.8 | 1455.1 | 917.6 | 1171.7 | 990.5 |
| `reuse` | 484.1 | 358.5 | 259.5 | 395.7 | 276.6 | 238.5 |
| `latency` | 19.5 | 18.4 | 17.4 | 18.0 | 21.8 | 21.3 |
| `three` | 2134.7 | 1711.5 | 1465.8 | 1778.8 | 1163.6 | 932.4 |
| `three-chunked` | 1931.4 | 1638.2 | 1391.1 | 1829.6 | 1059.6 | 1016.8 |
| `three-reuse` | 553.3 | 437.4 | 289.3 | 538.1 | 269.5 | 232.0 |
| `tls` | 747.9 | 130.1 | 625.6 | — | 512.5 | 543.7 |
| `tls-reuse` | 206.6 | 89.2 | 138.3 | — | 142.5 | 131.4 |
| `tls-three` | 1266.6 | 324.8 | 996.2 | — | 751.1 | 696.9 |
| `paced` | 62.5 | 61.8 | 61.0 | 62.3 | 60.5 | 59.6 |
| `paced-three` | 62.1 | 61.6 | 60.7 | 62.1 | 59.7 | 59.8 |
| `paced-tls` | 61.8 | 61.8 | 60.8 | — | 59.6 | 59.5 |
| `paced-tls-three` | 61.5 | 61.2 | 60.6 | — | 59.8 | 59.4 |

## Median CPU milliseconds

| Workload | Mac Rill | Mac system | Mac pinned | Mac Blood | Linux Rill | Linux pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `fixed` | 19.1 | 36.0 | 45.0 | 59.3 | 22.9 | 30.4 |
| `chunked` | 24.2 | 38.0 | 47.4 | 60.0 | 24.2 | 32.2 |
| `large` | 58.1 | 134.0 | 144.0 | 234.1 | 87.8 | 129.6 |
| `reuse` | 5.7 | 9.3 | 17.9 | 9.8 | 5.3 | 10.6 |
| `latency` | 14.4 | 29.6 | 45.7 | 35.7 | 7.8 | 14.6 |
| `three` | 37.7 | 83.9 | 111.3 | 104.9 | 38.5 | 78.8 |
| `three-chunked` | 51.1 | 91.7 | 120.4 | 108.8 | 42.2 | 64.1 |
| `three-reuse` | 10.4 | 20.2 | 48.4 | 16.3 | 7.8 | 23.3 |
| `tls` | 31.6 | 232.4 | 38.7 | — | 23.9 | 24.4 |
| `tls-reuse` | 10.3 | 34.0 | 18.3 | — | 9.3 | 11.7 |
| `tls-three` | 66.7 | 388.9 | 93.8 | — | 46.8 | 51.1 |
| `paced` | 90.9 | 190.2 | 174.9 | 262.7 | 48.1 | 67.7 |
| `paced-three` | 113.0 | 225.2 | 263.3 | 281.8 | 64.9 | 95.7 |
| `paced-tls` | 169.0 | 468.3 | 205.3 | — | 90.6 | 88.9 |
| `paced-tls-three` | 279.3 | 642.8 | 314.2 | — | 125.1 | 131.2 |

## Reading the numbers

* `fixed` and `chunked` transfer 64 MiB. `large` transfers 256 MiB. The respective three-process tests use 32 MiB per process. Each chunk is 64 KiB.
* `reuse` sends 32 requests of 256 KiB. `three-reuse` sends 12 per process. `latency` sends six 1 MiB responses with a 40 ms server delay each.
* `tls` is a 32 MiB download. `tls-reuse` sends 16 chunked responses of 256 KiB. `tls-three` transfers 16 MiB per process. Each paced case divides a 64 MiB/s limit equally among the clients over 48 MiB total.
* All cold outliers remain. The first fixed Rill trial on macOS delivered 328.85 MiB/s. The fastest reached 1,871.15 MiB/s. The 32 MiB TLS range was 668.80–769.91 MiB/s on macOS. In Linux the Rill range of 493.91–556.75 overlapped the control’s 491.66–560.19. These medians are descriptive.
* Rill’s median peak RSS in the 64 and 256 MiB single-process plain cases was 2.125 MiB in both on the Mac and 2.512 MiB in both on Linux. Both clients use a 128 KiB receive setting. Actual callback and write sizes differ. Library initialization, TLS implementation, file system and process startup all matter. The largest apparent macOS gain shrinks from roughly 5.8× to 1.2× when the TLS library is matched. This experiment cannot isolate the cause to a language, a cipher or a specific library version.

## Reproduce

Follow the [benchmark setup](#benchmark-setup) and run from the repository root. The optional upstream comparison uses the committed package lock. The initial fetch can require network access. The test server itself binds only to loopback.

```sh
just test
just controls
.work/control --version
.work/control-nix --version
```

On macOS, continue in the same environment.

```sh
just reactor
python3 -Bu tests/bench.py --nix --blood --rounds 8 --cases fixed chunked reuse latency three three-chunked three-reuse paced paced-three large > .work/http.jsonl
python3 -Bu tests/bench.py --nix --rounds 6 --cases tls tls-reuse tls-three paced-tls paced-tls-three > .work/tls.jsonl
python3 -B tests/results.py --expect 410 .work/http.jsonl .work/tls.jsonl > .work/mac.csv
```

On Linux the default curl control is already the pinned build.

```sh
python3 -Bu tests/bench.py --rounds 4 > .work/linux.jsonl
python3 -B tests/results.py --expect 120 .work/linux.jsonl > .work/linux.csv
```

The [summary tool](tests/results.py) checks matching work and pairing. It emits medians, observed speed ranges and the median per-round Rill/control throughput ratio. Use separate input files per machine.

## Longevity

With the test added in `6be3333`, `just test-lifetime` handled 8,192 fixed, chunked, interim and bodyless responses per connection. Each of four runs (TCP and TLS on each platform) delivered exactly 63,587,172 verified bytes on one socket. Nine samples per process held six descriptors throughout. Plain and TLS RSS spans were 16 KiB and 16 KiB on macOS, 16 KiB and 0 KiB on Linux. Sampling after 512 requests excludes startup. The same test also withholds the TLS handshake to check timeout and cancellation. This is a bounded test, with no claim about indefinite lifetimes.

## Choosing a read method

The follow-up at `3d15477` compares borrowed slices with `read_into`. The latter waits for the first slice, then collects only what is ready. This can let a file sink make fewer calls. An extra copy can also cost more than it saves. For a parser that consumes views, start with `read`. For file output, measure both on representative arrivals.

We used one host per platform, the same payload and flush checks as above, and all six program orders per case. Each column covers 144 observations. Three simultaneous files still means three processes. The reuse case makes sixteen requests on one connection. The paced cases have a shared 64 MiB/s ceiling.

**Each cell contains median MiB/s in the order pinned libcurl / Rill slices / Rill buffered.**

| Case | macOS first | macOS repeat | Linux |
| --- | ---: | ---: | ---: |
| 64 MiB HTTP | 20.86 / 140.26 / 137.09 | 1,044.84 / 1,919.39 / 1,865.68 | 841.27 / 1,109.63 / 1,061.39 |
| 64 MiB chunked | 22.59 / 56.60 / 160.74 | 1,030.14 / 1,677.27 / 1,703.84 | 816.08 / 956.40 / 989.59 |
| 3 × 32 MiB HTTP | 103.93 / 594.88 / 746.01 | 1,513.13 / 1,926.74 / 2,019.39 | 1,032.44 / 1,133.20 / 1,119.85 |
| 32 MiB HTTPS | 34.60 / 45.31 / 241.81 | 630.67 / 772.65 / 892.89 | 581.83 / 615.68 / 669.41 |
| 3 × 16 MiB HTTPS | 290.18 / 486.78 / 758.26 | 1,059.88 / 1,353.72 / 1,330.69 | 696.55 / 715.27 / 722.34 |
| 16 × 256 KiB HTTPS | 42.14 / 68.95 / 93.56 | 137.34 / 209.92 / 206.71 | 145.48 / 152.67 / 152.46 |
| 48 MiB paced HTTPS | 59.11 / 57.09 / 61.69 | 60.80 / 61.96 / 61.90 | 60.09 / 60.67 / 60.58 |
| 3 × 16 MiB paced HTTPS | 61.25 / 62.03 / 62.18 | 60.75 / 61.72 / 61.81 | 59.48 / 59.74 / 59.77 |

A separate test suite was finishing on the Mac during the first series. Less than four minutes separated the two starts. Both used the same executable hashes. On the first 32 MiB HTTPS comparison, the median interrupt wakeup counts were 2,051, 2,050 and 258.5. On the repeat they were 1, 0.5 and 0. These measurements do not identify the cause. Neither set of absolute rates should be treated as a general performance guarantee.

On Linux, the buffered method improved the HTTPS median while costing throughput on the fixed HTTP case. In the first Linux grid above the control led the single HTTPS case. In this grid it trailed. Keep the two grids separate. They were run at different times with different Rill revisions and orders. First-payload latency for `read_into` is measured when the first block becomes available to the sink.

On both hosts the [loopback checks](tests/loopback.py) tested each method on two stepped sources. The server withheld the next tiny piece until the destination contained the last one. Both methods also passed the [conditional restart tests](tests/interruption.py). Each completed one 8,192-response session per transport with six descriptors in every sample. The largest observed RSS spread was 80 KiB across these eight sessions.

Run these commands on either platform after the [benchmark setup](#benchmark-setup). Record each pass in a separate file.

```sh
just test test-lifetime controls
python3 -Bu tests/bench.py --nix --buffered --rounds 6 --cases fixed chunked three tls tls-three tls-reuse paced-tls paced-tls-three > .work/readers.jsonl
python3 -B tests/results.py --expect 144 .work/readers.jsonl > .work/readers.csv
```

## Three active files in one process

The earlier `three` cases launched three independent processes. At `f332f05`, [an additional reader](packages/probe/src/waves.blood) used a single pool with three sockets to a single origin. Each file received eight 512 KiB responses, 12 MiB across all three files. The server varied bytes by file and request number. The harness required exactly three sockets and validated all 24 paths and three SHA-256 digests after each run. Each program ran once in every possible order per cell. All 144 runs per host passed.

These are **median milliseconds**, from opening the network pool through the last ordered file flush. Destination setup precedes this timer. Whole-process throughput in the CSV includes startup. The `get` reader waits for each response header before it sends the next request. The `start` reader sends all three requests first. Both read in turns using `read_into`. The control uses [libcurl multi](tests/multi.c) with the pinned TLS stack.

| Host | HTTPS condition | Wait each | Send all | libcurl multi |
| --- | --- | ---: | ---: | ---: |
| Mac | Local | 23.48 | 21.77 | 24.70 |
| Mac | 25 ms before each header | 802.01 | 306.44 | 300.10 |
| Mac | 16 MiB/s per socket | 285.09 | 288.23 | 282.16 |
| Mac | One late body | 364.96 | 363.18 | 362.78 |
| Linux VM | Local | 58.00 | 56.83 | 56.09 |
| Linux VM | 25 ms before each header | 689.30 | 273.72 | 271.85 |
| Linux VM | 16 MiB/s per socket | 310.19 | 310.39 | 310.74 |
| Linux VM | One late body | 348.90 | 351.52 | 344.11 |

With delayed headers, the median time between the first and last GET arriving at the server in a warm group fell from 65.10 to 0.18 ms on the Mac and from 51.71 to 0.25 ms on Linux. That is the useful result. At a fixed delivery cap, neither reader improved overall throughput. The late-body condition delayed one response by 35 ms and paced the other two. Whole-batch time does not measure how quickly either of the faster files can make progress individually.

Run these commands on either platform after the [benchmark setup](#benchmark-setup). The output also covers plain HTTP and includes CPU time, memory, first payload and arrival times for each group.

```sh
just plain tls controls
python3 -Bu tests/pool_bench.py > .work/pool.jsonl
python3 -B tests/pool_results.py .work/pool.jsonl > .work/pool.csv
```

### Make progress when another response stalls

At `e4d017a` I kept the same three files, three sockets and origin and compared the `start` reader with [`Pool.next`](packages/transport/src/progress.blood) and libcurl multi. Each program sent all three GETs. In two conditions the first response went quiet for 80 ms, before the header or before the first body byte. The server observed the two other destinations before releasing that response. Each group offered two opportunities to finish an unaffected 512 KiB response, for 96 opportunities per program, condition, host and protocol.

**All 768 unaffected responses** finished in time with `next` and all 768 with multi, across both operating systems, HTTP and HTTPS and both delays. None finished in time when the reader explicitly waited in file order. The observation measures file size at the time of the check. It excludes the final sync and hash comparison, which happened later. All files and paths passed those checks. Each host completed 144 trials.

| Host | HTTPS condition | First data, in order | First data, next ready | First data, multi |
| --- | --- | ---: | ---: | ---: |
| Mac | Late header | 92.83 ms | 8.31 ms | 7.99 ms |
| Mac | Late body | 93.19 ms | 11.07 ms | 8.31 ms |
| Linux VM | Late header | 85.02 ms | 5.46 ms | 3.42 ms |
| Linux VM | Late body | 84.11 ms | 5.80 ms | 3.15 ms |

Finishing the entire batch still requires the slow file. With the Mac HTTPS header delay, the three median batch times were 736.84, 724.84 and 740.02 ms. Sending all the requests is useful. Waiting for the right response is a separate choice.

[The pool tests](tests/pool.py) cover 22 cases per transport, including an incomplete chunk, an interim and partial final header, timeout, cancellation, release, rejecting a handle from a different pool, and socket retirement. In each of two 3,072-request checks, 64 of 66 sockets retired during the trial. Descriptor samples stayed at ten in both modes and on both hosts. Readiness is still cooperative. It cannot protect other files against a long blocking write or a slow connect or handshake.

```sh
just test test-lifetime controls
python3 -Bu tests/pool_bench.py --events > .work/events.jsonl
python3 -B tests/pool_results.py .work/events.jsonl > .work/events.csv
```
