# Pre-registration of the December arms and tests (2026-12-04)

This file fixes the new arms, the tests and the decision rules before any new data are collected. The date of fixing is 2026-12-04. A rule changed after this date gets a dated note here and an entry in the README timeline.

## 1. New arms and their purpose

The arms `perftrace`, `ebpfstats` and `bpftrace` use 4 rate levels, 2 blocks and the 3 workloads (nginx, fio, redis). Their ladders and drift rules are the same as in the existing arms. `perftrace` and `bpftrace` run in wide scope only.

The capacity grid and the redis saturation cells are the exceptions:

- The capacity grid uses its own rate lists, given in Task 6 of the implementation plan, not the four-level ladders.
- It runs 6 traced runs per rate, in one block, with one try per cell.
- fio is skipped, because the disk limits it first.
- The redis saturation cells are single-rate, at 55000 req/s.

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

The statistic is the sup-p randomization test, specified in Task 2 of the implementation plan. "Sup-p" means taking the largest p-value over a nuisance parameter, which is an unknown that the test is not about. The test works on the log scale. A and B runs are the untraced and the traced runs of one bracket. The test re-deals them inside each bracket, as the existing per-cell test does, and it treats the two mechanisms as independent samples. The 95 % CI is found by inverting the test.

The estimate is reported as `exp(delta) - 1`, in percent, where delta is the difference of the log ratios.

The verdict reuses the existing two-block floor rule. If the CI excludes 0 but stays within the noise floor, the verdict reads "within floor".

## 4. The capacity rule

- A rate is **clean** only if all 6 traced runs at that rate are clean. The criteria are the existing ones in `capacity_report.py`, lines 28-37.
- **Capacity** is the highest clean rate for which every lower rate is also clean.
- For every rate, report k clean runs out of 6.
- Report the **failure onset**: the lowest rate with at least one failed run.
- As a labelled sensitivity check, also show the result under the looser rule "at least 5 of 6 runs clean".
- A clean result of 6 of 6 has a Wilson 95 % lower bound (Wilson is a confidence interval for a proportion) of 0.61 on the true clean rate. This is stated next to the capacity figure.
- nginx's untraced capacity stays "at least 50000 req/s, limited by the load generator", so its loss stays a lower bound.

## 5. Coordinated omission

Coordinated omission means that a closed-loop client sends fewer requests when the server is slow, so slow periods are under-counted. Closed-loop means that the client waits for a reply before it sends the next request. memtier 2.5.2 is closed-loop per connection. Each run's `memtier.json` already holds a compressed HdrHistogram (a log-bucketed latency histogram). Both bounds below run on this stored data.

- **Bound 1 (the Tene correction).** The correction adds the samples that a closed-loop client would have missed while it waited. The expected interval is I = 50 divided by the rate. For each recorded value v greater than I, add the synthetic values v - I, v - 2I, and so on, down to I. Then recompute p99 and p999 for each run, and recompute the traced divided by untraced ratios for each cell.
- **Guard for Bound 1.** The per-second `Time-Serie` counts must equal the scheduled counts. Any run that falls behind its schedule is flagged.
- **Bound 2 (the burst model).** The burst size is n = rate divided by 2500 requests per tick. A seeded Monte Carlo draws the burst position j uniformly from 1 to n. The corrected latency is the sum of the first j samples. The seed is fixed now at 20261204, and the output header records it.
- **Decision rule.** If Bound 2 changes any redis p99 ratio by more than half of that ratio's estimated effect, an open-loop arm is run on a spare night. It is reported as a labelled sensitivity arm.

## 6. Coverage checks

In each `perftrace` cell, the number of calls counted by `perf trace` should be within +/- 5 % of the system-call total of eBPF (`# total` in `ebpf_syscalls.txt`) in the same cell. A cell that fails this check is reported in the results, not hidden.

## 7. What was chosen after seeing the data

The method of item 3 (section 3) was chosen after the data were seen. The first plan, a permutation test of pooled per-run ratios, was found invalid by a simulation, and the sup-p test replaced it. The family counts in section 2 were fixed on 2026-12-04, before any of the new arms ran.

## Amendments

Amendment 2026-12-04, before any new arm ran, after F1 was computed: the sup-p test uses the Berger-Boos correction (Berger and Boos 1994): nuisance set = intersection of each mechanism's own CI at level 1 - gamma/2, gamma = 0.005 (0.001 is unattainable because the smallest two-block p is 1/784); p = min(1, sup + gamma); empty set gives p = gamma. One nuisance set (nginx wide E4 p99, perf) is truncated at est + 8 (log scale) and flagged. The noise floor for a difference is sqrt(2) times the single-mechanism floor. Reason: the first implementation's union grid gave artificially unbounded CIs and had no size guarantee.

Amendment 2026-12-04, after the existing redis data were analysed, before any new arm ran: exact per-second equality in the Bound 1 guard is unattainable (per-second counts vary by up to 0.8 %), so a run is flagged only if it falls behind by more than one 20 ms interval (rate / 50 requests). Result: 0 of 384 runs flagged; largest shortfall 9.6 ms of schedule (192 requests at 20000 req/s, perf wide E4). Under the literal rule every run would be flagged.
