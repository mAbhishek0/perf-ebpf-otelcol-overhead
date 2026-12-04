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
