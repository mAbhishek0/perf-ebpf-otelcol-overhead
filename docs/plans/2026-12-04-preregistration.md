# Pre-registration of the December arms and tests (2026-12-04)

This file fixes the new arms, the tests and the decision rules before any new data are collected. The date of fixing is 2026-12-04. A rule changed after this date gets a dated note here and an entry in the README timeline.

## 1. New arms and their purpose

Every arm below uses 4 rate levels, 2 blocks and the 3 workloads (nginx, fio, redis). The ladders and the drift rules are the same as in the existing arms.

- **`perftrace` (wide scope only).** `perf trace` alone, with no sampling. It answers whether the old perf wide cost came from sampling or from tracing the system calls. The old perf wide cells stay, labelled "sampling plus tracing".
- **`ebpfstats` (both scopes).** The eBPF arm with kernel BPF statistics switched on for the untraced and traced runs alike. It measures the in-kernel time of our probes. It is not an unbiased overhead estimate.
- **`bpftrace` (wide scope only).** bpftrace as a second eBPF tool, with the same tracepoint, the same CPU filter and one event per `sys_enter`. It tests whether the eBPF result belongs to BCC or to eBPF in general.
- **The capacity grid.** A fixed grid of rates, not a bisection. nginx uses a step of 1000 req/s. redis uses a step of 2500 req/s, because its rates must be multiples of 2500. fio is skipped, because the disk limits it first. Each rate gets 6 traced runs.
- **The redis saturation cells.** One cell per mechanism at 55000 req/s. They measure redis's capacity directly, as its plateau.

## 2. Test families

Each family uses the Benjamini-Hochberg (BH) false-discovery-rate correction at q = 0.05. The correction is applied inside the family only, never across families. The four metrics are workload CPU, p50, p99 and p999.

| Family | Comparison | Count | Data |
|---|---|---|---|
| F1 | perf versus eBPF | 3 workloads x 2 scopes x 4 levels x 4 metrics = **96 tests** | existing data |
| F2 | `perftrace` versus eBPF, wide scope | 3 x 4 x 4 = **48 tests** | new data |
| F3 | `bpftrace` versus eBPF, wide scope | 3 x 4 x 4 = **48 tests** | new data |

- The collector is in no family. It gets a descriptive row only.
- `ebpfstats` is descriptive. It reports the in-kernel time per cell, with a 95 % confidence interval (CI) taken from the spread within the cell.

## 3. The statistic

The statistic is the sup-p randomization test, specified in Task 2 of the implementation plan. "Sup-p" means taking the largest p-value over a nuisance parameter. The test works on the log scale. It re-deals the A and B runs inside each bracket, as the existing per-cell test does, and it treats the two mechanisms as independent samples. The 95 % CI is found by inverting the test.

The estimate is reported as `exp(delta) - 1`, in percent, where delta is the difference of the log ratios.

The verdict reuses the existing two-block floor rule. If the CI excludes 0 but stays within the noise floor, the verdict reads "within floor".

## 4. The capacity rule

- A rate is **clean** only if all 6 traced runs at that rate are clean. The criteria are the existing ones in `capacity_report.py`, lines 28-37.
- **Capacity** is the highest clean rate for which every lower rate is also clean.
- For every rate, report k clean runs out of 6.
- Report the **failure onset**: the lowest rate with at least one failed run.
- As a labelled sensitivity check, also show the result under the looser rule "at least 5 of 6 runs clean".
- A clean result of 6 of 6 has a Wilson 95 % lower bound of 0.61 on the true clean rate. This is stated next to the capacity figure.
- nginx's untraced capacity stays "at least 50000 req/s, limited by the load generator", so its loss stays a lower bound.

## 5. Coordinated omission

Coordinated omission means that a closed-loop client sends fewer requests when the server is slow, so slow periods are under-counted. memtier 2.5.2 is closed-loop per connection. Each run's `memtier.json` already holds a compressed HdrHistogram (a log-bucketed latency histogram).

- **Bound 1** applies the standard correction (the "Tene correction") to the stored histogram, with an expected interval of 50 divided by the rate.
- **Bound 2** is a seeded burst model.
- **Decision rule:** if Bound 2 changes any redis p99 ratio by more than half of that ratio's estimated effect, an open-loop arm is run on a spare night. It is reported as a labelled sensitivity arm.

## 6. Coverage checks

In each `perftrace` cell, the number of calls counted by `perf trace` should be within +/- 5 % of the system-call total of eBPF (`# total` in `ebpf_syscalls.txt`) in the same cell. A cell that fails this check is reported in the results, not hidden.

## 7. What was chosen after seeing the data

The method of item 3 (section 3) was chosen after the data were seen. The first plan, a permutation test of pooled per-run ratios, was found invalid by a simulation, and the sup-p test replaced it. The family counts in section 2 were fixed on 2026-12-04, before any of the new arms ran.
