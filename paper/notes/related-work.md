# Related work: reading notes

Written 2026-11-14 (paper Task 7). These notes back the entries in `paper/references.bib`.

## How to read these notes

- **Verified** means the DOI resolved (Crossref API and doi.org BibTeX service) to the exact paper, and title, authors, venue, year and pages were compared with the entry. All 15 entries of task 7 are verified; the 5 added in task 9 (Cluster A) have no DOI and are verified against their official sources, as written in each note.
- **Read** says how much of the paper was actually read:
  - "full PDF": read from the PDF itself.
  - "full text, author-hosted preprint": the author's own PDF, which is not the published version.
  - "abstract only": only the abstract was read. The publisher site (ACM DL) answered HTTP 403 to a script, and the abstract text was taken from the Semantic Scholar record for the same DOI. Writers must not cite a number, table or figure from these papers until the full paper is read.
  - "not read": only the DOI record was checked.
- Page numbers are those printed in the published volume, taken from the PDF (not from the markdown conversions in the outer repo).
- Clusters follow the paper plan: A eBPF fundamentals, B eBPF overhead studies, C perf/ftrace and tracer comparisons, D collector and agent overhead, E measurement methodology and statistics. Cluster A had no entry after task 7; task 9 added one paper and four documentation entries (below).
- "Claim we cite: TBD after full read" means no claim may be written yet.

## Cluster A: eBPF fundamentals and mechanism documentation

Added 2026-11-14 (paper task 9, Background). None of these has a DOI. Each was fetched from its official source on 2026-11-14; the read level says how much was read.

## mccanne1993bpf
- Verified: against the scan of the proceedings pages hosted by USENIX (`usenix.org/legacy/publications/library/proceedings/sd93/mccanne.pdf`, 12 pages). Page 259 shows the title, both authors (Lawrence Berkeley Laboratory) and the footer "1993 Winter USENIX - January 25-29, 1993 - San Diego, CA". The scan runs from printed page 259 to 270; page 270 is blank. A web search found 259-270 in one listing and 259-269 in many citations; the entry uses the printed range of the scan. DBLP was not reachable (bot challenge).
- Read: abstract and introduction (p. 259) only.
- Claim we cite: BPF is a kernel agent (the "packet filter") that discards unwanted packets as early as possible, so that they are not copied across the kernel/user-space boundary (abstract, p. 259). Used only for the origin of eBPF's in-kernel filtering idea.
- Cluster: A.

## bccrefguide
- Verified: fetched from `raw.githubusercontent.com/iovisor/bcc/master/docs/reference_guide.md` (the official BCC repository); cited by its GitHub URL with the access date. No version or date is printed in the file.
- Read: the sections used: "Events & Arguments" 1 (kprobes: "dynamic tracing of a kernel function call"), 3 (tracepoints), 4 (uprobes); "Maps" ("Maps are BPF data stores"), BPF_HASH; "Output" 2 (BPF_PERF_OUTPUT: "pushing out custom event data to user space via a perf ring buffer"); and the Python `open_perf_buffer()` entry ("If the callback is not processing data fast enough, some submitted data may be lost. lost_cb will be called to log / monitor the lost count").
- Claim we cite: those definitions, in Background.
- Cluster: A.

## perfrecordman
- Verified: man7.org rendering of perf-record(1), footer "perf 2026-01-13".
- Read: options -F/--freq ("Profile at this frequency"; throttles down to `kernel.perf_event_max_sample_rate`), -g (call graphs), -p/--pid ("Record events on existing process ID"), -C/--cpu ("Collect samples only on the list of CPUs provided"), -m/--mmap-pages.
- Claim we cite: sampling at a set frequency with call stacks; attach-time filtering by process or CPU.
- Cluster: C (documentation).

## perfeventopenman
- Verified: man7.org rendering of perf_event_open(2), "Linux man-pages 6.19, 2026-05-04".
- Read: "MMAP layout" (sampled events are logged into a ring buffer created and accessed through mmap(2)) and PERF_RECORD_LOST ("This record indicates when events are lost"; field `lost` is the number of events lost).
- Claim we cite: the per-CPU ring buffer mapped into the reader's memory, and the lost record.
- Cluster: C (documentation).

## otelcolarch
- Verified: opentelemetry.io "Architecture" page of the Collector documentation, "Last modified March 14, 2026" (commit 714d6cc9c).
- Read: the whole page.
- Claim we cite: the Collector receives, processes and exports telemetry; a pipeline runs receivers, processors and exporters; "Receivers typically listen on a network port and receive telemetry data. They can also actively obtain data, like scrapers."
- Cluster: D (documentation).

## Cluster C: perf, ftrace and tracer comparisons

## gebai2018survey
- Verified: DOI 10.1145/3158644 (Crossref and PDF title page; volume 51, issue 2, article 26, pp. 26:1-26:33, March 2018).
- Read: full PDF (the sections used here: 6.1, 6.2.1-6.2.5, 7.1, 7.4, 7.5, and Tables 3 and 6).
- What they measured: the cost of one tracepoint hit for LTTng, ftrace, perf, eBPF, SystemTap and others, in kernel and in user space, with performance counters sampled around each tracepoint.
- Method: microbenchmarks only. They say they "focus on the cost of individual tracepoints, rather than analyzing the impact on more general workloads" (Section 6.1, p. 26:15). Test machine: Intel i7-3770 at 3.40 GHz, Linux 4.5.0 (4.7.0 for the built-in eBPF tracing), frequency scaling controlled (Sections 6.2.2 and 6.2.3).
- Claim we cite: average latency of a kernel-space tracepoint (Table 3, p. 26:19, in ns, average with standard deviation): no tracer 17; LTTng 92 (std 5); ftrace 116 (std 7); perf 121 (std 1); LTTng-Kprobe 123; eBPF-tracing 128 (std 5); SystemTap 130; eBPF 140 (std 10). Table 6 (p. 26:30) repeats these with the user-space tracers. Use the table labels exactly as printed; we have not worked out which eBPF variant each label means.
- How we differ: end-to-end cost on three workloads (CPU, tail latency, capacity), same harness for three mechanisms, modern kernel; they give per-event cost only and no workload.
- Cluster: C.

## Cluster B: eBPF overhead studies

## volpert2025quantification
- Verified: DOI 10.1145/3680256.3721311 (Crossref and PDF; ICPE '25 Companion, pp. 122-129).
- Read: full PDF.
- What they measured: relative performance degradation of eBPF (via bpftrace) and SystemTap, with ftrace as a plausibility reference, for kprobe, kretprobe, tracepoint, uprobe and uretprobe on the `open` and `mmap` system calls, with and without writing data to a map.
- Method: a fixed-time benchmark (count how many wrapper calls complete in a fixed time, Section 3.2, p. 125). Two servers with dual Xeon E5-2630 v3, Fedora CoreOS, kernel 6.9.7, bpftrace 0.20.1 (Section 5 and Table 3, p. 127).
- Claim we cite (Section 6.1, p. 127, and Section 6.2, p. 128):
  - Both eBPF and SystemTap show measurable overhead, and user-space probes are the most expensive.
  - Data transfer adds little for eBPF but a lot for SystemTap.
  - Validation: probe counts from the benchmark agree with the kernel's own eBPF statistics to below 1.5 % at the median (Section 6.2).
  - The text says the overhead of a probe is relative to the cost of the syscall it instruments (Section 6.1, p. 127).
  - We do not quote their percentage figures: the text extraction lost the comparison symbols, so check the PDF figures before quoting any number.
- How we differ: they use a synthetic syscall loop; we use three real services and rate ladders, report tail latency and capacity, and add perf and a collector.
- Cluster: B (also C, because it compares eBPF with other tracers).

## machado2025snowflakes
- Verified: DOI 10.1145/3748355.3748364 (Crossref and PDF; eBPF '25, pp. 31-37).
- Read: full PDF.
- What they measured: five eBPF libraries (bpftrace, BCC, libbpf, ebpf-go, Aya) running three tools (`syscount`, `rw-tracer`, `rw-tracer-all`) under fio read-only, write-only and mixed workloads. Metrics: runtime, throughput, latency, lost events, CPU, memory and energy.
- Method: five identical servers (i5-9500, Ubuntu 24.04, kernel 6.8.0), 4 fio processes, 3 repetitions each, average and standard deviation (Section 2, p. 33).
- Claim we cite:
  - Event loss differs a lot between libraries. In the read-only workload with `rw-tracer`, BCC captured 47.45 % of events and bpftrace 13.64 %, while libbpf captured all (Section 3.1, p. 33; Fig. 2, p. 34).
  - With `rw-tracer-all` (4 KiB payloads) every library captured under 1 % of events in the read-only case (Section 3.1 summary, p. 33).
  - CPU use nearly doubled (1.79x to 2.35x) for `rw-tracer` and `rw-tracer-all` in the read-only workload (Section 3.1, p. 33).
  - The mixed-workload results are not in the paper (Section 3.3, p. 35); they are in the authors' repository.
- How we differ: they compare libraries on storage I/O only; we compare mechanisms (perf, eBPF with BCC, a collector) on three workloads. They test BCC as one of five libraries; we use BCC for our eBPF arm, so this paper is the closest evidence that the library choice matters for loss.
- Cluster: B.

## domaschka2023ebpf
- Verified: DOI 10.1145/3578245.3584313 (Crossref; ICPE '23 Companion, pp. 311-317).
- Read: abstract only (publisher site blocked; abstract from the Semantic Scholar record).
- What they measured: eBPF-based approaches to tracing the workload of PostgreSQL and MySQL, compared with the databases' built-in tracing.
- Method: TBD after full read.
- Claim we cite: TBD after full read. From the abstract only: eBPF caused lower overhead than the built-in mechanisms, and "additional optimisation and fine-tuning is needed to further lower the performance overhead". No number may be quoted.
- How we differ: database tracing for replay against our three-mechanism, three-workload overhead map.
- Cluster: B.

## rezvani2024ispass
- Verified: DOI 10.1109/ISPASS61541.2024.00013 (Crossref; ISPASS 2024, pp. 24-35, 2024-05-05). The record comes from IEEE via Crossref, not from IEEE Xplore directly (the skill-based Xplore page was not opened).
- Read: full text of the author-hosted preprint (`danielwong.org/files/eBPF-ISPASS2024.pdf`, 13 pages). That is not necessarily the published text.
- What they measured: whether eBPF system-call tracing can rebuild request-level metrics (request rate, saturation, tail-latency failure) for latency-sensitive services: five TailBench applications, Memcached and Web Search from CloudSuite, and the Triton inference server.
- Method: system-call statistics collected with eBPF, related to application metrics; network delay and loss added in a separate experiment.
- Claim we cite: only as an example of eBPF tracing described as low overhead. Section VI ("Low overhead estimation", preprint p. 10) says the authors measured the eBPF program's overhead on tail latency and that "the median and upper quartile overhead remains significantly below 1 % (typically below 0.5 %)". The same paragraph says "We will incorporate these values into the final paper version", so the preprint does not show the measurement. Do not cite this number until it is checked in the published version (IEEE Xplore, which needs the AMD subscription).
- How we differ: they use eBPF as a measuring tool for services; we measure the cost of the tracer itself against the traced service at several rates, in two scopes.
- Cluster: B.

## naas2026cheops
- Verified: DOI 10.1145/3805687.3806254 (Crossref; CHEOPS '26, pp. 1-8, April 2026).
- Read: abstract only (publisher site blocked; abstract from the Semantic Scholar record).
- What they measured: eBPF I/O tracing overhead on the storage I/O path, split into pipeline stages.
- Method: TBD after full read (the abstract says components are enabled step by step to isolate each cost).
- Claim we cite: TBD after full read. From the abstract only: overhead depends heavily on the workload, up to 41 % for small I/O requests at high concurrency; userspace event retrieval and probe triggering are the main bottlenecks, up to 24 % and 11 % of the overall overhead. Treat both as unchecked until the full paper is read.
- How we differ: fio is one of our three workloads and our eBPF narrow scope for fio filters by device; we also compare mechanisms and measure capacity.
- Cluster: B. Closest paper for the fio results.

## craun2024untraced
- Verified: DOI 10.1145/3672197.3673431 (Crossref; SIGCOMM Workshop on eBPF and Kernel Extensions, 2024, pp. 16-22).
- Read: abstract only (publisher site blocked; abstract from the Semantic Scholar record).
- What they measured: overhead that eBPF tracing puts on processes that are not traced.
- Method: TBD after full read.
- Claim we cite: TBD after full read. From the abstract only: untraced processes also pay a cost; three per-process filtering designs (post-eBPF, in-eBPF, pre-eBPF) all "result in excessive overhead on untraced processes", and they propose a design with none.
- How we differ: our narrow scope filters to the workload and our baselines are untraced runs; this paper explains why a narrow scope may still cost something on other processes. Check the full paper before using it that way.
- Cluster: B.

## Cluster D: collector and agent overhead

## nou2025tracing
- Verified: DOI 10.1145/3680256.3721316 (Crossref; ICPE '25 Companion, pp. 162-166).
- Read: abstract only (publisher site blocked; abstract from the Semantic Scholar record).
- What they measured: overhead of OpenTelemetry and Elastic APM distributed tracing on microservice and serverless workloads.
- Method: TBD after full read.
- Claim we cite: TBD after full read. From the abstract only: throughput reductions of 19-80 % and latency increases up to 175 %; serializing trace data for export is the largest cause. Unchecked.
- How we differ: they trace in the application (spans); our collector arm is a sidecar that scrapes metrics and is rate-invariant by construction, so it is not comparable in kind (this is a stated limit of our paper).
- Cluster: D.

## reichelt2026agents
- Verified: DOI 10.1145/3777884.3797004 (Crossref; ICPE 2026, pp. 147-161, May 2026).
- Read: abstract only (publisher site blocked; abstract from the Semantic Scholar record).
- What they measured: overhead of seven Java tracing agents (Elastic APM, inspectIT, Kieker, OpenTelemetry, Pinpoint, Scouter, SkyWalking) with the MooBench microbenchmark.
- Method: TBD after full read.
- Claim we cite: TBD after full read. From the abstract only: the OpenTelemetry agent is comparably slow, Kieker has the lowest overhead among the agents that behave correctly, and Pinpoint and Scouter do not store all records. Unchecked.
- How we differ: Java method-level agents in a microbenchmark against system-level tracers on three services.
- Cluster: D.

## Cluster E: measurement methodology and statistics

## hoefler2015benchmarking
- Verified: DOI 10.1145/2807591.2807644 (Crossref and doi.org BibTeX; SC '15, pp. 1-12, November 2015). Full title includes the subtitle "Twelve Ways to Tell the Masses When Reporting Performance Results".
- Read: not read.
- Claim we cite: TBD after full read. Intended use: rules for reporting performance results.
- How we differ: we apply such rules to a tracing study; no claim yet.
- Cluster: E.

## mytkowicz2009wrong
- Verified: DOI 10.1145/1508244.1508275 (Crossref; ASPLOS '09, pp. 265-276).
- Read: not read.
- Claim we cite: TBD after full read. Intended use: measurement bias from setup details (to support our threats-to-validity text).
- Cluster: E.

## georges2007rigorous
- Verified: DOI 10.1145/1297027.1297033 (Crossref; OOPSLA '07, pp. 57-76).
- Read: not read.
- Claim we cite: TBD after full read. Intended use: statistically sound performance comparison.
- Cluster: E.

## kalibera2013rigorous
- Verified: DOI 10.1145/2464157.2464160 (Crossref; ISMM '13, pp. 63-74).
- Read: not read. Note: Gebai and Dagenais cite this paper in Section 6.2.3 (seen in the PDF), which supports using it for low-level benchmarking practice, but that is not a claim from Kalibera and Jones themselves.
- Claim we cite: TBD after full read. Intended use: repetition design and confidence intervals for benchmarks.
- Cluster: E.

## benjamini1995fdr
- Verified: DOI 10.1111/j.2517-6161.1995.tb02031.x (Crossref; J. R. Stat. Soc. B, vol. 57, no. 1, pp. 289-300, 1995). Crossref gives the journal by its current name (Series B: Statistical Methodology).
- Read: not read.
- Claim we cite: the false discovery rate procedure (the Benjamini-Hochberg step-up procedure) used in our analysis. Intended use only; page of the procedure to be added after reading.
- Cluster: E.

## wilcoxon1945
- Verified: DOI 10.2307/3001968 (Crossref; Biometrics Bulletin, vol. 1, no. 6, December 1945, pp. 80-83). Crossref and OpenAlex give only the start page (80). The end page 83 was confirmed from the JSTOR cover page of a scanned copy of the paper (sci2s.ugr.es/keel/pdf/algorithm/articulo/wilcoxon1945.pdf, 5 PDF pages: cover plus 4), which reads "Biometrics Bulletin, Vol. 1, No. 6. (Dec., 1945), pp. 80-83". JSTOR's own page itself was blocked (bot challenge).
- Read: not read.
- Claim we cite: the signed-rank test used in our pre-registered per-cell test. Intended use only.
- Cluster: E.

## Not verified

None. Every key in the brief resolved. The one key without a DOI in the brief, `rezvani2024ispass`, was found by web search and then verified by Crossref (title, three authors, venue and pages match the author-hosted PDF).

## Concerns for the writing tasks

- Five entries are abstract-only and six are not read. Related-work text may describe them only at the level written above.
- Cluster A (eBPF fundamentals) had no entry after task 7. Task 9 added McCanne and Jacobson (1993) and documentation entries for BCC, perf and the Collector.
- The Rezvani numbers come from a preprint that says the measurement will be added later.
