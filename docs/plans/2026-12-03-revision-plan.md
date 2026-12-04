# Revision plan after the review of course-v1.1 (2026-12-03)

The paper released as tag `course-v1.1` was reviewed, and the review arrived on 2026-12-03. This file records the ten review items, what was checked against the code, and the plan agreed so far. The detailed plan for each week is written at the start of that week.

## Constraints

- **Hard deadline: the end of December 2026.**
- The venue is deliberately left open for now. The reviewer named ICPE (the ACM/SPEC International Conference on Performance Engineering) or one of its workshops as the natural target once items 1 to 7 are done.
- **Item 7 (a second platform) is not possible for now.** The paper will scope its claims to the one laptop and state the limitation once in Threats to Validity. Platform S stays on hold.

## The review items

Required:

1. **The eBPF-versus-perf comparison is confounded.** In wide scope, perf does two jobs: 999 Hz call-graph sampling and tracing every system call. eBPF only traces system calls. So "eBPF adds less CPU than perf" may only mean that it was asked to do less. The reviewer asks for a configuration with equal information, for example `perf trace` alone against BCC.
   - *Checked, correct:* `common/mech/perf.sh` (header, lines 10–16) runs `perf record -F PERF_FREQ_WIDE -g` plus `perf trace --summary` in wide scope; `common/mech/ebpf.sh` (line 12) traces `raw_syscalls` only.
2. **The collector is not a like-for-like alternative.** In scraper mode its cost does not follow the event rate, so it is in effect a constant-cost control. Either measure push mode (OTLP, the OpenTelemetry protocol in which the application sends its own spans), or reframe the collector as a control in the title and abstract.
3. **The central claims are untested.** Each mechanism is tested against its own baseline, but every comparison between mechanisms is a comparison of estimates. Add a direct test of the difference, or at least a confidence interval on it.
   - *Checked:* this needs analysis only; the paired per-run data exist.
4. **eBPF's cost is only a lower bound.** Run one extra set with `kernel.bpf_stats_enabled=1` (on the baseline and the traced runs alike) so that the in-kernel probe time is measured. This belongs in the paper, not in future work.

Items that decide how strong a venue can be targeted:

5. **Read the five related papers in full.** Table I has "abstract only" and "n/r" (not read) cells, which cannot go into a submission. Naas et al. is the closest work to the fio results.
   - *Checked:* `paper/notes/related-work.md` forbids citing a number from a paper that was not read in full. The ACM site blocked scripted downloads, so the full texts need the user's library access.
6. **"eBPF" means BCC only.** The paper cites evidence that the library changes the result, so add libbpf or bpftrace.
7. **Add a second platform**, preferably a server-class machine. Not possible for now (see Constraints).

Also:

8. **Capacity.** The losses are lower bounds from a coarse rate grid with three traced runs per rate, and the nginx eBPF figure rests on one failed run. Search more finely around each limit and report actual capacities.
9. **Redis tail latency may be understated**, because memtier does not correct for coordinated omission. (Coordinated omission: a closed-loop client waits for a slow response before sending the next request, so the slow period is under-sampled and tail latency looks better than it is.) Use an open-loop generator, or bound the effect.
10. **Writing.** The caveat "a comparison of estimates, not a tested difference" appears about eight times and the co-location paragraph three times; state each once. Cut the abstract to three findings. The first "measurement lesson" (co-located generators) is an untested argument: analyse the earlier shared-core data or drop it as a contribution. Try to explain, or at least investigate, the collector's nginx p99 effect and redis's two latency levels.

## Plan (proposed 2026-12-03, about four weeks)

Lab runs happen overnight on the laptop, so roughly one arm fits in one night.

- **Week 1 (December 3–9):** item 3 (confidence intervals on the difference between mechanisms, analysis only); item 1 (`perf trace`-only cells, wide scope, all three workloads); start item 4 (the BPF statistics arm).
- **Week 2 (December 10–16):** finish item 4; item 8 (finer capacity search); item 9 (bound the coordinated-omission effect for redis).
- **Week 3 (December 17–23):** item 6 (bpftrace, wide scope only); item 5 (read the five papers); item 2.
- **Week 4 (December 24–31):** item 10 (writing); item 7 written as a limitation; final review and release, with a few days of slack.

## Open decisions (ask the user at the start of the next session)

1. **Item 2:** reframe the collector as a control (recommended: OTLP push mode needs a span source in nginx and span counters in the stats, and fio has no natural span source, so it probably does not fit in December), or measure OTLP?
2. **Item 5:** can the user download the five papers through the institute library? Week 3 depends on it.

## Decisions (2026-12-04)

Both open decisions above are settled, along with the choices for the other items.

- **Item 2:** reframe the collector as a control in the title, abstract and text. OTLP push mode is stated as a limitation.
- **Item 5:** the user downloaded the five papers through the library. All five were read in full on 2026-12-04. `paper/notes/related-work.md`, Related Work and Table I are updated, so no "abstract only" or "n/r" is left.
- **Item 1:** `perf trace` alone, wide scope only, at all four rates, in two blocks, on all three workloads.
- **Item 4:** the `bpf_stats` arm runs in both scopes and two blocks, with statistics enabled on the untraced and traced runs alike. If time runs short, narrow scope is dropped first.
- **Item 6:** bpftrace as the second eBPF tool, wide scope only.
- **Item 8:** nginx and redis with a grid step of 1000 req/s and six traced runs per rate. fio is skipped, because the disk limits it first. The nginx eBPF limit is re-tested, because it rests on one run.
- **Item 9:** bound the coordinated-omission effect from the existing data first. An open-loop generator runs for one night only if the bound is too loose.
- **Item 10, the co-location lesson:** dropped as a contribution. One sentence stays, explaining why the load generator has its own cores.
- **Item 10, the two unexplained effects:** the collector's nginx p99 at E3, and redis's two latency levels. Whether to investigate them waits for a time estimate.
- **Item 3:** an exact stratified permutation test on the difference between mechanisms' per-run ratios, with a 95 % confidence interval and the Benjamini-Hochberg correction.
- **Venue:** the target is ICPE (the ACM/SPEC International Conference on Performance Engineering). The professor's review is fixed first, and venue-specific cutting comes after.
- **Zenodo DOI:** yes, at the final release.

## Not yet recorded

**Update 2026-12-04:** both points below are now settled. The course version was submitted with both authors named; the submission date was not recorded. The author change is committed as `26d48871` (README timeline 95).


- Whether the course submission (paper task 16, step 6) was made. The review suggests the paper reached a reader, but the submission itself is not recorded in the timeline.
- `paper/main.tex` has an uncommitted change by the user that adds a second author and full affiliations. It was left untouched on 2026-12-03.

## Corrections 2026-12-04

Five reviews of this plan changed seven decisions. The pre-registration is in [2026-12-04-preregistration.md](2026-12-04-preregistration.md). The "Decisions" above stay as written. Where they differ from a paragraph below, the paragraph wins.

**Item 3, the test between mechanisms.** Pooling per-run ratios and shuffling the mechanism labels is invalid. The six traced runs of one bracket share their two baselines. Such a test rejected 27 % of the time in a simulation, at a nominal 5 %. The replacement is a sup-p randomization test (it takes the largest p-value over a nuisance parameter, an unknown that the test is not about). It re-deals the A and B runs (the untraced and traced runs of a bracket) inside each bracket, as the existing per-cell test does, and it treats the two mechanisms as independent samples. The test is on the log scale, and the confidence interval comes from inverting the test. The collector stays out of the test family.

**Item 1, `perf trace` alone.** eBPF wide is not purely aggregated in the kernel. It sends one 24-byte record per `sys_enter` to user space and keeps counts (`nginx-wrk2/ebpf/scripts/nginx_probes.c`, lines 117-161). `perf trace --summary` handles enter and exit events in user space. The two tools cover the same system calls on the same CPUs, but their output differs. A per-run coverage check is added: the total call count of `perf trace` against the `# total` line in `ebpf_syscalls.txt`. The old perf wide cells stay, labelled "sampling plus tracing".

**Item 4, `bpf_stats`.** It cannot be made symmetric. The kernel charges statistics only when a BPF program runs, and the untraced runs attach none of ours. The arm therefore measures in-kernel probe time, not an unbiased overhead. Its own disturbance is bounded by comparing its traced-run CPU with the main eBPF arm's, cell by cell. Background BPF programs (from systemd and docker cgroups) are measured once and recorded.

**Item 6, bpftrace.** bpftrace is used in its normal style, with the same tracepoint, the same CPU filter and one event per `sys_enter`. bpftrace cannot count drops inside the kernel. Its loss is the "Lost N events" lines on stderr plus the kernel count minus the lines delivered. This loss is always shown with a note and never in the BCC column. A smoke cell runs first.

**Item 8, capacity.** The method is a fixed grid, not a bisection. The harness runs one try per cell, and a bisection is not monotone for nginx eBPF. nginx gets a step of 1000 req/s. redis cannot use 1000, because its rates must be multiples of 2500 (`redis-memtier/workload.sh`, lines 45-53). redis therefore gets a step of 2500 req/s, plus one saturation cell at 55000 req/s per mechanism, which measures its capacity directly as the plateau. The capacity rule is fixed in the pre-registration: a rate is clean only if all 6 traced runs are clean. nginx's untraced capacity stays "at least 50000 req/s, limited by the load generator", so its loss stays a lower bound.

**Item 9, coordinated omission.** memtier 2.5.2 is closed-loop per connection (the client waits for a reply before the next request). Each run's `memtier.json` already holds a compressed HdrHistogram. Bound 1 applies the standard correction (the "Tene correction") with an expected interval of 50 divided by the rate. Bound 2 is a seeded burst model. An open-loop client is built only if Bound 2 moves the ratios by more than the effect sizes.

**Item 10, writing.** The caveat "a comparison of estimates" appears 8 times. Once the new test exists, each instance is replaced by a test result, and one definition stays in the Method. The co-location paragraph appears 4 times. One sentence stays in the Method, and the "sign may differ" caveat moves to Threats only. The collector is reframed as a control in about 20 places (the list is in Task 11).
