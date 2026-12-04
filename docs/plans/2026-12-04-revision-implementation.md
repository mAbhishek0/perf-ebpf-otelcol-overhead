# Revision implementation plan (December 2026)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Answer the 2026-12-03 review of the paper at tag `course-v1.1` by 2026-12-31, using new measurement arms on the laptop, one new test between mechanisms, and a rewrite of the paper.

**Architecture:** Three new mechanisms join the existing harness as plugins: `perftrace`, `ebpfstats` and `bpftrace`. Each lives in `common/mech/<name>.sh` with pair folders `<workload>/<name>/`. Two opt-in harness hooks carry their extra columns and their window timing. New analysis scripts follow the existing pattern: standard library only, exact or seeded, `--check` mode, and a provenance header. The paper changes come last, once the new data exist.

**Tech stack:** bash (the harness), Python 3.14.4 in WSL (the analysis, standard library only), LaTeX built with pdflatex and bibtex in Git Bash (the paper), perf 7.0.14, BCC, bpftrace (version to be recorded), memtier 2.5.2.

**Inputs:** [2026-12-03-revision-plan.md](2026-12-03-revision-plan.md) (the review items and the "Decisions" section). The five review reports of 2026-12-04 are summarised under "Corrections from the review" below.

## Global constraints

- **Hard deadline:** 2026-12-31. The target venue is ICPE, but the professor's review is fixed first. Converting to the ACM template and anonymising the paper come after that, and only if time is left (Task 13).
- **Publication standard** (`laptop/CLAUDE.md`): every number must be regenerable by a committed script; no number is changed quietly; superseded results get a dated correction next to them.
- **Gate after every harness change:** `MSYS_NO_PATHCONV=1 wsl.exe -d Ubuntu -- bash /mnt/c/Users/abmandal/Downloads/PE/laptop/.superpowers/sdd/gate.sh`. A clean result is `N passed, 0 failed`, 64 rows per nginx pair and **0 changed files**.
- **Analysis runs only in WSL, with Python 3.14.4**, using `python3 -I`. Outputs are regenerated only in a fresh WSL clone, never in this Windows checkout.
- **The existing results stay as they are.** Do not change `MECHS` in `analysis/outputs.py`, `figures.py`, `paper_tex.py` or `drift_table.py`. The new arms get their own scripts.
- **Pre-registration:** Task 1 fixes every new test, test family and decision rule before any new arm runs. A rule changed after that gets a dated note and a README timeline entry.
- **Commits:** prefixes `testbed:`, `analysis:`, `paper:` and `docs:`. No AI attribution trailer. Set the execute bit on new scripts with `git update-index --chmod=+x`.
- **Laptop runs** are started by the user: `sudo bash <script>` in `~/Downloads/perf-ebpf-otelcol-overhead`, after `git pull`. Each run needs AC power, Telegram and gnome-software closed, and `fwupd-refresh.timer` stopped. If a run stops partway: `sudo bash revert.sh`, push the log, and never re-run cells by hand.
- **README timeline and `CLAUDE.md` State** are updated in the same commit as each finished task.

## Corrections from the review (2026-12-04)

The five reviews changed these decisions. Task 1 records them in the revision plan.

1. **Item 3 (the test between mechanisms).** Pooling per-run ratios and shuffling the mechanism labels is invalid. The six traced runs of a bracket share their two baselines, and in a simulation such a test rejected 27 % of the time at a nominal 5 %. Use a **sup-p randomization test** instead (described in Task 2). It re-deals A and B runs inside each bracket, as the existing per-cell test does, and treats the two mechanisms as independent samples. The test is on the log scale, and the CI is found by inverting the test. The collector stays out of the test family.
2. **Item 1 (`perf trace` alone).** eBPF wide is not purely aggregated in the kernel: it sends one 24-byte record per `sys_enter` to user space and keeps counts (`nginx-wrk2/ebpf/scripts/nginx_probes.c:117-161`). `perf trace --summary` handles enter and exit events in user space. The two tools therefore cover the same system calls on the same CPUs, but their output differs. Add a per-run **coverage check**: perf trace's total call count against eBPF's `# total` in `ebpf_syscalls.txt`. The old perf wide cells stay, labelled "sampling plus tracing".
3. **Item 4 (`bpf_stats`).** It cannot be symmetric: statistics are charged only when a BPF program runs, and A runs attach none of ours. The arm therefore measures **in-kernel probe time**, not an unbiased overhead. Its own disturbance is bounded by comparing its traced-run CPU with the main eBPF arm's, cell by cell. Background BPF programs (from systemd and docker cgroups) are measured once and recorded.
4. **Item 6 (bpftrace).** Use bpftrace in its normal style, with the same tracepoint, the same CPU filter and one event per `sys_enter`. bpftrace cannot count drops inside the kernel. Its loss is therefore the "Lost N events" lines on stderr plus (kernel count − lines delivered), always shown with a note and never in the BCC column. A smoke cell runs first.
5. **Item 8 (capacity).** Use a fixed grid, not bisection, because the harness runs one try per cell and bisection is not monotone for nginx eBPF. nginx gets a step of 1000 req/s. **redis cannot use 1000:** its rates must be multiples of 2500 (`redis-memtier/workload.sh:45-53`). redis therefore gets a step of 2500 plus one **saturation cell** at 55000 req/s per mechanism, which measures redis's capacity directly as its plateau. The capacity rule is fixed in Task 1 (all 6 runs clean). nginx's untraced capacity stays "at least 50000, generator-limited", so its loss stays a lower bound.
6. **Item 9 (coordinated omission).** memtier 2.5.2 is closed-loop per connection, and each run's `memtier.json` already holds a compressed HDR histogram (an HdrHistogram, a log-bucketed latency histogram). **Bound 1** applies the standard coordinated-omission correction (the "Tene correction") with an expected interval of 50 ÷ rate. **Bound 2** is a seeded burst model. An open-loop client is built only if Bound 2 moves the ratios by more than the effect sizes.
7. **Writing.** The caveat "a comparison of estimates" appears 8 times. Once Task 2 exists, each instance is replaced by a test result, and one definition stays in the Method. The co-location paragraph appears 4 times; one sentence stays in the Method, and the "sign may differ" caveat moves to Threats only. The collector is reframed in about 20 places (the list is in Task 11).

## Night schedule (the laptop is the bottleneck)

| Night | Run | About |
|---|---|---|
| 1 (Dec 6) | `perftrace` check + block 1 (3 workloads, wide) | 6 h |
| 2 (Dec 7) | `perftrace` block 2 | 5 h |
| 3 (Dec 8) | background-BPF check + `ebpfstats` check + block 1, part 1 | 9 h |
| 4 (Dec 9) | `ebpfstats` block 1, rest + block 2, part 1 | 10 h |
| 5 (Dec 10) | `ebpfstats` block 2, rest | 8 h |
| 6 (Dec 12) | capacity grid + redis saturation cells | 8.5 h |
| 7 (Dec 13) | `bpftrace` smoke + block 1 | 6 h |
| 8 (Dec 14) | `bpftrace` block 2 | 5 h |
| 9–11 | spare: retries, a coordinated-omission send capture, or an open-loop arm | — |

**If nights fail, cut in this order:** (1) the capacity grid shrinks to the nginx eBPF re-test only; (2) bpftrace; (3) the narrow scope of `ebpfstats`; (4) the two investigations, which are then reported as open. Items 1 and 3 are never cut.

## File map

| File | Status | Responsibility |
|---|---|---|
| `docs/plans/2026-12-04-preregistration.md` | new | Hypotheses, test families, decision rules; fixed before any new run |
| `analysis/mech_diff_stats.py` | new | Item 3: sup-p test and CI on the difference between two mechanisms |
| `analysis/test_mech_diff_stats.py` | new | Its tests |
| `common/collect.sh`, `common/run_one.sh`, `common/host.sh` | modify | Opt-in hooks `mech_csv_columns`, `mech_window_open`, `mech_window_close`; the `bpf_stats` sysctl from a variable |
| `common/mech/perftrace.sh` and `<wl>/perftrace/{scripts,docs}` | new | Item 1 |
| `common/mech/ebpfstats.sh`, `<wl>/ebpfstats/…`, `common/bpf_bg_check.sh` | new | Item 4 |
| `common/mech/bpftrace.sh`, `common/mech/bpftrace_wide.bt`, `<wl>/bpftrace/…` | new | Item 6 |
| `run_workload.sh` | modify | `--capacity-reps N`, `--capacity-tag TAG` |
| `analysis/capacity_report.py` | modify | k/6 per rate, failure onset, saturation cells |
| `analysis/hdr.py`, `analysis/redis_co_bound.py` | new | Item 9: HDR decoding (standard library) and the two bounds |
| `analysis/ebpfstats_report.py` | new | Item 4: in-kernel probe time per cell |
| `analysis/paper_tex.py` | modify | New macros from the new outputs |
| `paper/sections/*.tex`, `paper/main.tex` | modify | Items 2, 7 and 10, and the new results |

---

### Task 1: Pre-registration and corrected decisions

**Files:**
- Create: `docs/plans/2026-12-04-preregistration.md`
- Modify: `docs/plans/2026-12-03-revision-plan.md` ("Decisions", add "Corrections 2026-12-04")

- [ ] **Step 1: Write the pre-registration.** It contains exactly these sections:
  1. **New arms and their purpose.** `perftrace` (wide only), `ebpfstats` (both scopes), `bpftrace` (wide only), the capacity grid and the redis saturation cells. Each uses 4 levels, 2 blocks, 3 workloads, the same ladders and the same drift rules as now.
  2. **Test families**, each with BH at q = 0.05 inside the family only:
     - F1: perf versus eBPF, 3 workloads × 2 scopes × 4 levels × 4 metrics = **96 tests**, on the existing data.
     - F2: perftrace versus eBPF wide, 3 × 4 × 4 = **48 tests**.
     - F3: bpftrace versus eBPF wide, **48 tests**.
     - The metrics are workload CPU, p50, p99 and p999.
     - The collector is in no family; it gets a descriptive row only.
     - `ebpfstats` is descriptive: in-kernel time per cell, with a 95 % CI from the within-cell spread.
  3. **The statistic:** the sup-p randomization test (Task 2), with the estimate given as `exp(δ) − 1` in percent. The verdict reuses the existing two-block floor rule: a CI that excludes 0 but stays within the noise floor reads "within floor".
  4. **The capacity rule:** a rate is clean only if all 6 traced runs are clean (the existing criteria in `capacity_report.py:28-37`). Capacity is the highest clean rate with every lower rate clean. Report k/6 per rate and the failure onset (the lowest rate with at least one failure). Show "at least 5 of 6" as a labelled sensitivity check. State that 6 of 6 has a Wilson 95 % lower bound of 0.61.
  5. **Coordinated omission:** Bound 1 and Bound 2 as defined in Task 9. Decision rule: if Bound 2 changes any redis p99 ratio by more than half its estimated effect, an open-loop arm is run on a spare night, as a labelled sensitivity arm.
  6. **Coverage checks:** perftrace's calls should be within ±5 % of eBPF's syscall total in the same cell. A failure is reported, not hidden.
  7. **Labelled as chosen after seeing data:** item 3's method was chosen after the data were seen. The family counts above were fixed on 2026-12-04.
- [ ] **Step 2:** Add the seven corrections from "Corrections from the review" above to the revision plan, under "Corrections 2026-12-04", one paragraph each.
- [ ] **Step 3: Commit.** `docs: pre-registration of the December arms and tests; review corrections to the revision decisions`

### Task 2: Item 3, the test between mechanisms (`analysis/mech_diff_stats.py`)

**Files:**
- Create: `analysis/mech_diff_stats.py`, `analysis/test_mech_diff_stats.py`
- Read first: `analysis/nginx_stats.py` (`_cell_arrangements` around line 259, `strata_perm_p` at 332, `perm_ci` at 348, `bh`), `analysis/twoblock_stats.py` (`inputs` at 75, `load` at 81, `ab` at 122), `analysis/outputs.py` (`header` at 35, `write_or_check` at 60, `csv_path`)

**Interfaces:**
- Produces: the CLI `python3 -I analysis/mech_diff_stats.py --workload {nginx,fio,redis} --pair A,B [--scopes narrow,wide] [--check]`. The outputs are `analysis/results/{wl}_L_mechdiff_{A}_{B}.{csv,md}`, with CSV columns `scope,level,metric,est_A_pct,est_B_pct,diff_pct,ci_lo_pct,ci_hi_pct,p,q_bh,verdict`.
- Functions:
  - `bracket_dist(A: list[float], B: list[float], shift: float) -> list[float]`: every log(mean B′ ÷ mean A′) over the C(8,2) = 28 re-dealings of the 8 runs, after dividing B by exp(shift). The values are sorted.
  - `cell_dist(brackets, shift) -> list[float]`: the block-averaged statistic over the product of the brackets' distributions. Two blocks give 784 values, sorted.
  - `diff_p(cell_A, cell_B, delta, theta_grid) -> float`: the sup over θ of the two-sided p of D_obs = R_A − R_B against D* = R_A*(θ) − R_B*(θ − δ).
  - `diff_ci(cell_A, cell_B, alpha=0.05) -> (lo, hi)`: bisection on δ where `diff_p ≥ alpha`.

- [ ] **Step 1: Write the failing tests**, with tiny inputs (two blocks, each bracket with A = [a1, a2] and B = [b1..b6]):
  1. `test_equal_effects`: both mechanisms have A = [1, 1] and B = [2]*6 in both blocks, so `diff_pct == 0` and `p == 1.0`.
  2. `test_bracket_dist_size`: `len(bracket_dist([1, 1], [2]*6, 0)) == 28`, and with two blocks `len(cell_dist(...)) == 784`.
  3. `test_label_swap`: swapping A and B flips the sign of `diff_pct` and leaves `p` unchanged (to 1e-12).
  4. `test_sup_ge_point`: `diff_p` with a 3-point θ grid is at least the p of each single θ.
  5. `test_bh_matches`: the BH q-values match `nginx_stats.bh` on `[0.01, 0.02, 0.03, 0.5]`.
  6. `test_ci_excludes_zero`: perf B = 4 and eBPF B = 2 (A = 1, small noise added by hand: A = [0.99, 1.01], B = 4 × [0.98, 0.99, 1.0, 1.0, 1.01, 1.02]) gives a CI that contains log 2 and excludes 0.
  7. `test_check_mode_roundtrip`: write, then `--check` returns 0. A one-character edit to the output returns non-zero.
- [ ] **Step 2:** `MSYS_NO_PATHCONV=1 wsl.exe -d Ubuntu -- bash -c 'cd /mnt/c/Users/abmandal/Downloads/PE/laptop && python3 -I analysis/test_mech_diff_stats.py'`. Expected: failures with `ModuleNotFoundError` or `AttributeError`.
- [ ] **Step 3: Implement.** The core:

```python
def bracket_dist(A, B, shift):
    runs = list(A) + [b / math.exp(shift) for b in B]
    out = []
    for ai in itertools.combinations(range(len(runs)), len(A)):
        a = [runs[i] for i in ai]; b = [runs[i] for i in range(len(runs)) if i not in ai]
        out.append(math.log(statistics.fmean(b) / statistics.fmean(a)))
    return sorted(out)

def cell_dist(brackets, shift):
    dists = [bracket_dist(A, B, shift) for A, B in brackets]
    return sorted(statistics.fmean(c) for c in itertools.product(*dists))

def two_sided_p(obs, null):            # null: sorted values of D*
    centre = statistics.median(null)
    k = sum(1 for d in null if abs(d - centre) >= abs(obs - centre) - 1e-12)
    return k / len(null)
```

`diff_p` builds D* as all pairwise differences of the two `cell_dist` lists (784 × 784, about 615,000 values). It counts the tail with sorted lists and `bisect`, as `nginx_stats.stratified_perm_p` does, and never builds the full list. The θ grid has 21 points spanning each mechanism's own 95 % CI (from `perm_ci`). Log the grid in the output header. The p-value is the maximum over the grid.
- [ ] **Step 4:** Run the tests. Expected: 7 passed.
- [ ] **Step 5:** Write the module docstring. It must give the method, the reason the pooled test was rejected (the 27 % simulation), the family counts from Task 1, and "chosen after the data were seen, 2026-12-04".
- [ ] **Step 6:** Run F1 in a fresh WSL clone (`git clone /mnt/c/... /tmp/rev && cd /tmp/rev`), for each workload: `python3 -I analysis/mech_diff_stats.py --workload nginx --pair perf,ebpf` (and fio, redis). Apply BH across all 96 tests of F1: the script takes `--family-out analysis/results/L_mechdiff_F1.csv` and computes q over the union. Copy the outputs back with LF line endings.
- [ ] **Step 7:** `--check` on all three workloads passes. Commit: `analysis: mech_diff_stats.py tests the difference between two mechanisms (sup-p randomization test, CI by inversion); F1 perf vs eBPF results`.

### Task 3: Opt-in harness hooks (mechanism columns, window timing, sysctl variable)

**Files:**
- Modify: `common/collect.sh` (beside `wl_csv_columns`, lines 57-79; schema units around 139-158), `common/run_one.sh` (around `sample_start`/`sample_stop`, lines 41-44), `common/host.sh` (line 152 sets `kernel.bpf_stats_enabled` to 0; save at 31, restore at 218)
- Test: `common/tests/run_tests.sh`

**Interfaces:**
- Produces:
  - `mech_csv_columns`: prints `name:KEY:unit` lines, exactly like `wl_csv_columns`. Values are read from the run's `mech.meta`. The columns are appended after the workload columns, and only when the function is defined.
  - `mech_window_open` and `mech_window_close`: called right before `sample_start` and right after `sample_stop`, only when defined.
  - `BPF_STATS_ENABLED`: 0 by default. `host_setup` writes it instead of the literal 0.

- [ ] **Step 1: Failing tests.** (a) A stub mechanism defining `mech_csv_columns` gives a CSV header ending in its columns, and `schema.json` gets their units. (b) Without the function, the header is byte-identical to now. (c) A stub `mech_window_open` writes a marker file that comes before the sampler's start marker. (d) `BPF_STATS_ENABLED=1` makes the host stub receive `sysctl -w kernel.bpf_stats_enabled=1`; unset, it receives 0.
- [ ] **Step 2:** `bash common/tests/run_tests.sh` in WSL. Expected: the 4 new tests fail.
- [ ] **Step 3:** Implement each hook as a `declare -F name >/dev/null && name` guard. No other behaviour changes.
- [ ] **Step 4:** Run the gate. Expected: all tests pass, 64 rows per nginx pair, **0 changed files**.
- [ ] **Step 5:** `bash -n` on every touched script. Commit: `testbed: opt-in mechanism hooks (mech_csv_columns, mech_window_open/close) and BPF_STATS_ENABLED for host setup`.

### Task 4: Item 1, the `perftrace` mechanism

**Files:**
- Create: `common/mech/perftrace.sh`; `{nginx-wrk2,fio,redis-memtier}/perftrace/scripts/{mech.sh,run.sh}`; `{…}/perftrace/docs/README.md`
- Modify: `common/tests/run_tests.sh`, `run_workload.sh` (default scope `wide` for `perftrace`, as `--capacity` does at line 54)
- Read first: `common/mech/perf.sh` (the command at 42-43; readiness `_perf_ready` at 54; `mech_stats` at 106-126 and 157-160), `nginx-wrk2/perf/scripts/mech.sh`

**Interfaces:**
- Consumes: `mech_csv_columns` from Task 3.
- Produces: `MECH_NAME=perftrace`, results in `<wl>/perftrace/results{,-block2}/`, plus a `perftrace_calls` column (count) holding the total from the `--summary` table, for the coverage check.

- [ ] **Step 1: Failing tests,** using PATH-stubbed `perf` and `taskset`:
  - `mech_attach narrow` dies with "perftrace is wide only".
  - `mech_attach wide` runs exactly `taskset -c 8,10 perf trace --summary -m 512 -C 0,2,4,6 -o <dir>/perf_trace.out`, with no `perf record`.
  - `mech_stats` on a fixture summary sets `MECH_EVENTS` to the sum of "(tid), N events", `MECH_LOST` to the sum of "LOST n events", and the `MECH_REC_*` counts to 0. It does not require `perf.data`.
  - `perftrace_calls` equals the sum of the `calls` column of the fixture summary.
  - The readiness check needs the process alive and `perf_trace.out` present, and no `perf.data`.
- [ ] **Step 2:** Run the tests. Expected: they fail.
- [ ] **Step 3: Implement `common/mech/perftrace.sh`.** Copy the trace parts of `perf.sh`. Do **not** source `perf.sh`, because its `mech_stats` dies when `perf.data` is missing. Keep `PERF_TRACE_MMAP_PAGES`, the SIGINT stop and `PERF_DETACH_TIMEOUT_S`, and record `DETACH_S` in `mech.meta`. Header comment: "Wide only. Same command as perf wide's trace part (perf.sh:42-43) without perf record. Not identical to eBPF wide: perf trace pairs enter and exit in user space; eBPF sends enter records and counts exits. Coverage check: perftrace_calls vs eBPF's # total."
- [ ] **Step 4:** Write the pair wrappers by copying `<wl>/perf/scripts/mech.sh` with `PERF_TARGET_DESC` kept, and a pair README stating the purpose, the scope and the coverage check.
- [ ] **Step 5:** Run the gate. Expected: all tests pass and 0 changed files. Commit: `testbed: perftrace mechanism (perf trace alone, wide only) for the equal-information comparison`.
- [ ] **Step 6: The laptop part (user):**

```bash
git pull
# (correction, 2026-12-04: the --smoke line that stood here is refused by the
#  harness, "perftrace has no smoke cell"; <wl>/perftrace/scripts/check.sh is
#  the setup check instead. All nights run as one systemd-run chain unit:)
sudo systemd-run --unit=bench-chain --collect -p WorkingDirectory="$PWD" bash -c 'bash run_workload.sh nginx --mech perftrace && bash run_workload.sh fio --mech perftrace && bash run_workload.sh redis --mech perftrace'
# next night:
sudo systemd-run --unit=bench-chain --collect -p WorkingDirectory="$PWD" bash -c 'bash run_workload.sh nginx --mech perftrace --block 2 && bash run_workload.sh fio --mech perftrace --block 2 && bash run_workload.sh redis --mech perftrace --block 2'
```

  Then `git add` the results and logs, commit, and push.
- [ ] **Step 7 (here):** `bash sync.sh pull`. Check that each pair has 32 rows per block, and record the losses and the coverage ratio (perftrace_calls ÷ eBPF total) per cell. README timeline entry and State update. Commit: `docs: perftrace blocks 1 and 2 recorded`.

### Task 5: Item 4, the `ebpfstats` mechanism and the background-BPF check

**Files:**
- Create: `common/mech/ebpfstats.sh` (sources `common/mech/ebpf.sh`, sets `MECH_NAME=ebpfstats` and `BPF_STATS_ENABLED=1`); `{wl}/ebpfstats/scripts/{mech.sh,run.sh}` (copies of the eBPF wrappers); `{wl}/ebpfstats/docs/README.md`; `common/bpf_bg_check.sh`
- Modify: `run_workload.sh` (refuse `ebpfstats` mixed with another mechanism in one call), `revert.sh` (no change expected; verify that `host.sh`'s restore covers the sysctl)
- Test: `common/tests/run_tests.sh`

**Interfaces:**
- Consumes: all three Task 3 hooks.
- Produces: the columns `bpf_run_time_ns` (ns), `bpf_run_cnt` (count) and `bpf_stats_enabled` (0/1, on every row; NA allowed on A rows for the first two).

- [ ] **Step 1: Failing tests.**
  - With a stub `/proc/<pid>/fdinfo/<fd>` tree, `mech_window_open` and `mech_window_close` sum `run_time_ns` and `run_cnt` over the tracer's `anon_inode:bpf-prog` fds, and `mech.meta` gets the deltas.
  - `--mech ebpfstats,perf` is refused.
  - Host setup gets `BPF_STATS_ENABLED=1`.
  - The CSV ends with the three columns.
- [ ] **Step 2:** Run them. Expected: they fail.
- [ ] **Step 3: Implement.** Read fdinfo (no bpftool) for the tracer PID from `pids.tracer`. Taking the deltas at window open and close removes attach and gate time. `common/bpf_bg_check.sh` enables stats, waits 60 s on the idle host, lists every program with `bpftool prog show --json`, and writes the sums of `run_cnt` and `run_time_ns` to `logs/bpf-bg_<ts>.txt`. It restores the sysctl on exit.
- [ ] **Step 4:** Run the gate: 0 changed files. Commit: `testbed: ebpfstats mechanism (in-kernel probe time with bpf_stats_enabled=1) and background-BPF check`.
- [ ] **Step 5: The laptop part (user):** `sudo bash common/bpf_bg_check.sh`, then block 1 and block 2 over three nights (`--mech ebpfstats`, both scopes, three workloads). Push after each night.
- [ ] **Step 6:** Create `analysis/ebpfstats_report.py` (with tests and `--check`). It reports in-kernel cores per cell (= `bpf_run_time_ns` ÷ window ns) with a 95 % CI over the 12 traced runs, the share of the workload-CPU increase this explains, the stats disturbance (ebpfstats B CPU ÷ ebpf B CPU per cell), and the background-BPF numbers. Commit: `analysis: ebpfstats_report.py, in-kernel probe time per cell`.

### Task 6: Item 8, the capacity grid and the redis saturation cells

**Files:**
- Modify: `run_workload.sh` (lines 42-56): add `--capacity-reps N` (default `CAPACITY_REPS`) and `--capacity-tag TAG`, which writes to `<wl>/<m>/capacity-<TAG>/` with run ids `L_cap<TAG>_…`, so there is no collision with the November runs
- Modify: `analysis/capacity_report.py`, `analysis/test_capacity_report.py`

- [ ] **Step 1: Failing tests.**
  - `--capacity-tag dec --capacity-reps 6` gives 6 B runs and the new directory.
  - In `capacity_report.py`, a fixture with 5 of 6 clean runs at one rate gives "not clean", k = 5, and the failure onset at that rate. The "at least 5 of 6" sensitivity column says clean.
  - A saturation-cell fixture gives the untraced capacity = the median achieved A throughput and the traced capacity = the median achieved B throughput, and the loss is computed as a value, not a bound.
- [ ] **Step 2:** Implement the changes, run the tests, then the gate (0 changed files). Re-generating the November capacity reports must leave their numbers unchanged.
- [ ] **Step 3:** Commit: `testbed: --capacity-reps and --capacity-tag; analysis: capacity_report k/6, failure onset and saturation cells`.
- [ ] **Step 4: The laptop part (user), one night:**

```bash
sudo bash run_workload.sh nginx --mech perf  --capacity 44000,45000,46000,47000 --capacity-reps 6 --capacity-tag dec
sudo bash run_workload.sh nginx --mech ebpf  --capacity 44000,45000,46000,47000,48000,49000,50000 --capacity-reps 6 --capacity-tag dec
sudo bash run_workload.sh redis --mech perf  --capacity 20000,22500,25000,55000 --capacity-reps 6 --capacity-tag dec
sudo bash run_workload.sh redis --mech ebpf  --capacity 30000,32500,35000,37500,55000 --capacity-reps 6 --capacity-tag dec
```

  Chain them as one `systemd-run` unit, as on 2026-11-13. They take about 8.5 h.
- [ ] **Step 5 (here):** Run the reports with `--capacity-tag dec`. Then write the README timeline entry, with a dated correction next to the November capacity figures wherever they are superseded.

### Task 7: Item 6, the `bpftrace` mechanism

**Files:**
- Create: `common/mech/bpftrace.sh`, `common/mech/bpftrace_wide.bt`, `{wl}/bpftrace/scripts/{mech.sh,run.sh,check.sh}`, `{wl}/bpftrace/docs/README.md`
- Modify: `common/provenance.sh:31` (add `BPFTRACE_VERSION` for new runs only; no backfill)

- [ ] **Step 0 (user, 1 minute):** `bpftrace --version` on the laptop. Paste the output here; it is recorded in the pair README.
- [ ] **Step 1: The script** (`common/mech/bpftrace_wide.bt`). The CPU list is written into it from `WORKLOAD_CPUS` at attach time:

```
tracepoint:raw_syscalls:sys_enter /cpu == 0 || cpu == 2 || cpu == 4 || cpu == 6/ {
  @sc[args->id] = count(); @n = count();
  printf("%llu %d %d %d\n", nsecs, pid, cpu, args->id);
}
tracepoint:raw_syscalls:sys_exit /cpu == 0 || cpu == 2 || cpu == 4 || cpu == 6/ { @sec = count(); }
```

- [ ] **Step 2: Failing tests** with a stub `bpftrace`:
  - Attach runs `BPFTRACE_PERF_RB_PAGES=512 setsid taskset -c 8,10 bpftrace -q -o <dir>/bpftrace_out.txt <script>`.
  - Detach sends SIGTERM, then KILL after `EBPF_DETACH_TIMEOUT_S`, and waits for the process to exit before the stats are read.
  - `mech_stats`: `MECH_EVENTS` is the number of lines; `MECH_LOST` is the stderr "Lost N" sum plus max(0, `@n` − lines); `BPFTRACE_LOST_STDERR` and `BPFTRACE_LOST_GAP` are kept apart in `mech.meta`.
  - Narrow scope dies.
- [ ] **Step 3:** Implement, run the gate (0 changed files), then commit: `testbed: bpftrace mechanism (wide only, same tracepoint and CPU filter as BCC)`.
- [ ] **Step 4: The laptop part (user):** `sudo bash nginx-wrk2/bpftrace/scripts/check.sh`, then the smoke cell (`--smoke`, which checks the attach time against the warm-up and fio's 2.0 s gate), then block 1 and block 2 on two nights.
- [ ] **Step 5 (here):** F3 with `mech_diff_stats.py --pair bpftrace,ebpf --scopes wide`, and the loss compared with Machado et al., with a note.

### Task 8: F2 and F3 analysis

- [ ] Run `mech_diff_stats.py --pair perftrace,ebpf --scopes wide` for all three workloads, with BH over the 48 tests of F2. Add a coverage table: perftrace calls ÷ eBPF total, per cell.
- [ ] Do the same for F3 once the bpftrace data exist.
- [ ] Add `paper_tex.py` readers and macros: `mechdiff(wl, pair)`, `ebpfstats(wl)`, `capacity(wl, tag)` and `cobound(wl)`. Add their inputs to `input_paths()` (line 393), and extend `test_paper_tex.py`.
- [ ] Commit: `analysis: F2/F3 results and paper macros for the December arms`.

### Task 9: Item 9, the coordinated-omission bounds (`analysis/hdr.py`, `analysis/redis_co_bound.py`)

This task runs on existing data, in the daytime, during week 1 or 2.

- [ ] **Step 1:** `analysis/hdr.py` decodes the compressed HdrHistogram V2 form found in `memtier.json` with the standard library only. The steps are: base64; the header (compressed cookie 0x1c849304, length); zlib; the inner header (cookie 0x1c849303, payload length, normalising offset, significant digits, lowest and highest trackable value, unit ratio); then the ZigZag LEB128 counts, where a negative count means a run of zeros. Its tests: decode one real histogram from `redis-memtier/*/results/raw/` into `analysis/tests/fixtures/`, check that the total count equals memtier's request count for that run, and check that p50, p99 and p999 match memtier's reported percentiles to within the histogram's precision.
- [ ] **Step 2:** `analysis/redis_co_bound.py`:
  - **Bound 1 (Tene correction):** for each recorded value v > I, with I = 50 ÷ rate, add synthetic values v − I, v − 2I, … down to I. Then recompute p99 and p999 per run, and the traced ÷ untraced ratios per cell.
  - **Guard:** confirm that the per-second `Time-Serie` counts equal the scheduled counts; flag any run that falls behind.
  - **Bound 2 (burst model):** with a burst size of n = rate ÷ 2500 requests per tick, a seeded Monte Carlo assigns burst positions j uniformly on 1..n, and the corrected latency is the sum of the first j samples. Record the seed in the header.
  - **Output:** `analysis/results/redis_L_co_bound.{csv,md}` with, per cell, the original, Bound 1 and Bound 2 ratios and their differences. Apply the Task 1 decision rule.
- [ ] **Step 3:** Tests, `--check`, then commit: `analysis: coordinated-omission bounds for redis from memtier's HDR histograms`.

### Task 10: The two investigations (time-boxed, existing data only)

- [ ] **Collector nginx p99 at E3 (half a day).** Look at the untraced p99 at E3 against E2 and E4, the run order within the block, the CPU frequency columns and the interrupt-split columns, for both blocks. Write `analysis/results/nginx_L_collector_e3.md`, with a verdict of "explained", "narrowed to …" or "open".
- [ ] **Redis two latency levels (1 to 1.5 days).** Use the event-loop cycle columns against the latency level and against the burst arithmetic of memtier's rate limiter (read its source at 2.5.2: the timer start and the refill). Write `analysis/results/redis_L_levels_cause.md`. Report only what is supported.
- [ ] Commit each as `analysis: …`, with a timeline entry.

### Task 11: Item 2, reframing the collector as a control (writing)

Change every place in this list, from the adversarial review:
- `main.tex:11` (the title)
- `abstract.tex:3,13`
- `introduction.tex:10,11,13,16-20 (RQ1–RQ5),25-26,34`
- `results.tex:13,22,29` (captions), `131,145,154,157-158`
- `discussion.tex:58-62`
- `conclusion.tex:7,20`
- `related.tex:52-58,74-75,98`
- `method.tex:84`
- `threats.tex:52`
- `background.tex:59-67`
- the collector labels in `paper/generated/*`, via `paper_tex.py`

- [ ] **Proposed title:** "When Is eBPF Observability Cheap? perf and eBPF Measured on Three Services, with a Metrics Collector as a Control". The user approves the title before it is changed.
- [ ] **RQs:** RQ1–RQ5 name "perf and eBPF". The collector appears as a control row: "rate-invariant by construction; its cost is reported, not compared".
- [ ] Build, lint, then commit: `paper: the collector is reframed as a control (review item 2)`.

### Task 12: Items 7 and 10 and the new results (writing)

- [ ] **Caveats:** replace the 8 instances of "a comparison of estimates" (`abstract.tex:12`, `introduction.tex:41,43`, `discussion.tex:31,34,39`, `results.tex:61`, `conclusion.tex:6`) with F1/F2 results. Keep one definition in the Method.
- [ ] **Co-location:** keep one sentence in `method.tex:25-27`; move "sign may differ" to `threats.tex:55-57`; delete `discussion.tex:68-72`; remove contribution 2 (`introduction.tex:45`).
- [ ] **One platform:** in Threats, state that the results are from one 8-core laptop with SMT and boost off, one kernel and one NVMe drive; that no claim is made about other CPUs, core counts, kernels or storage; that absolute CPU figures and capacities are specific to this machine; and that only the direction and rough size of effects on this platform are claimed. Mark the abstract's advice and the bottleneck principle "on this platform".
- [ ] **Results:** new subsections for F2 (equal information), the in-kernel time from `ebpfstats`, F3 (bpftrace), the capacity grid and the coordinated-omission bound, all through macros.
- [ ] **Abstract:** at most three findings, chosen after F1 and F2 are in.
- [ ] **The two investigations:** one paragraph each in the Discussion.
- [ ] Commit per section: `paper: …`.

### Task 13: Final release (Dec 24–31)

- [ ] In a fresh WSL clone: every `--check` (the 16 existing plus the new ones), every `analysis/test_*.py`, the number lint and its tests, and the build (15 pages or the venue limit, 0 errors, no overfull box).
- [ ] A final whole-branch review on the main model; fix and re-check.
- [ ] Tag `revision-v1`, push the tag, and create a Zenodo DOI for the tag. Record the DOI in the paper's Appendix and README.
- [ ] **Only if time remains:** convert to the ACM template (ICPE), and make an anonymised copy of the repository for double-blind review.

## Self-review

- **Coverage:** item 1 is Task 4 (+ 8); item 2 Task 11; item 3 Task 2; item 4 Task 5; item 5 was done on 2026-12-04; item 6 Task 7; item 7 Task 12; item 8 Task 6; item 9 Task 9; item 10 Tasks 14 and 16. The pre-registration is Task 1 and the release Task 13.
- **Names used across tasks:** `mech_csv_columns`, `mech_window_open`, `mech_window_close`, `BPF_STATS_ENABLED`, `perftrace_calls`, `bpf_run_time_ns`, `bpf_run_cnt`, `--capacity-reps`, `--capacity-tag`, and the `mech_diff_stats.py` CLI. Each is defined in exactly one task and used with the same name later.
- **Known gaps, stated rather than hidden:** the bpftrace version is unknown until Step 0 of Task 7. The memtier source has not yet been read for Task 10. The sup-p test's run time with a 21-point θ grid is an estimate (seconds per test).

### Task 14: Item 9 follow-up, the open-loop redis arm (added 2026-12-04)

**Why:** the pre-registered decision rule (Task 9) fired on perf wide E4: Bound 2 moves its p99 ratio by +33.73 percentage points against a half-effect of 26.28 points, with a Monte Carlo standard error of 0.01 points. The pre-registration therefore requires an open-loop arm, reported as a labelled sensitivity arm. Eight further triggers are on cells whose effect is near 0, where the rule is degenerate; they are reported, not run.

**Scope:** two cells, perf wide E4 and perf narrow E4 (the second as a control with almost no effect), at 20000 req/s, two blocks. This is about 1 h per block on one spare night.

**Files:**
- Create: `redis-openloop/client/olredis.c` (+ `Makefile`), `redis-openloop/workload.sh`, `redis-openloop/perf/scripts/{mech.sh,run.sh}`, `redis-openloop/perf/docs/README.md`, `redis-openloop/README.md`, `redis-openloop/tests/test_openloop.sh`
- Modify: `run_workload.sh` (accept workload `redis-ol` mapped to `redis-openloop/`), `install_build.sh` (build the client with a pinned compiler flag set and record its sha256 in provenance)

**Design:**
- **The client.** A single-threaded C program using epoll. It holds 50 connections to redis, the same as memtier.
- **Scheduling.** Each connection sends GET or SET in memtier's ratio, with the same key space and value size as `redis-memtier/workload.sh`, at a fixed per-connection interval of 50 ÷ rate seconds. Send times are computed from a schedule that is fixed in advance, independent of replies, so the client is open-loop.
- **Pipelining.** A connection may have several requests in flight (pipelining). The pipeline depth is capped at 64 per connection, and each refused send is counted as a "late send", never silently dropped.
- **Latency.** Each request's latency runs from its **scheduled** send time to its reply. All latencies are kept in memory: 2.4 million values at 20000 req/s for 120 s.
- **Output.** At the end the client writes JSON with the count, the achieved rate, p50, p99, p999, max, the late-send count and the window start and end.
- **Plugin.** `redis-openloop/workload.sh` sources `redis-memtier/workload.sh` for the container and preflight, and overrides only `wl_measure` and `wl_parse`. The CSV columns stay the same names, plus one column, `ol_late_sends`.
- **Run ids.** They start with `L_redisol_…`, so nothing collides with memtier's results.

- [ ] **Step 1:** Write the client, with unit tests in `redis-openloop/tests/test_openloop.sh`:
  - its schedule generator gives exactly rate × duration sends;
  - its percentile code matches a known list;
  - a fake server that replies after a fixed 5 ms delay gives latency of about 5 ms at a low rate. At a rate above what the fake server can serve, latency must grow over time; that growth is the open-loop property.
- [ ] **Step 2:** Write the plugin and wire it into `run_workload.sh`. Run the gate (0 changed files).
- [ ] **Step 3: Laptop validation (user, about 30 min).** `sudo bash redis-openloop/check.sh` runs untraced at 2500 and 20000 req/s, once with memtier and once with the client. Pass if both reach the rate within 1 %, p50 agrees within 10 %, and late sends are 0.
- [ ] **Step 4: Laptop runs (user):** `sudo bash run_workload.sh redis-ol --mech perf --levels 4`, then the same with `--block 2`.
- [ ] **Step 5 (here):** Run `twoblock_stats` for the two cells, and compare the open-loop p99 ratio of perf wide E4 with memtier's ratio and with Bounds 1 and 2. Write a README timeline entry. The paper reports the result as a sensitivity arm.
