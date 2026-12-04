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
- Read: full PDF (2026-12-04). Title as printed: "Using eBPF for Database Workload Tracing: An Explorative Study" (p. 311).
- What they measured: whether eBPF can capture database query traces for replay (RQ1), its performance impact (RQ2), and how that compares with the databases' built-in logging (RQ3) (p. 311).
- Method: a modified BCC `dbslower` ("ANTtrail", BCC v0.26.0, uprobes and uretprobes; p. 313). AWS EC2: database on m5.large, YCSB 0.17.0 load generator on a separate c5.4xlarge (Table 2, p. 314). MySQL 8.0.30 and PostgreSQL 13.9; one YCSB instance, 50 threads, 30 min, read-heavy (90 % reads) and write-heavy (90 % writes) (Table 3, p. 315). One load level per workload. Five scenarios: Baseline, DBMS-Native, EBPF-Active (detect only), EBPF-Process, EBPF-Persist (Section 4.1, p. 314). Three runs; median and mean throughput and their percentage change (Tables 4-5, p. 316); no tests or confidence intervals. Kernel version not stated.
- Claim we cite (checked against Tables 4-5, p. 316): median throughput loss with EBPF-Persist was 3.6 % and 9.4 % on MySQL (read-heavy, write-heavy) and 16.4 % and 12.6 % on PostgreSQL; built-in logging cost 14.2 %, 8.6 %, 21.6 % and 63.5 %. Note: the abstract says eBPF "causes lower overhead than the built-in mechanisms" and the text says "always less or equal" (p. 315), but for MySQL write-heavy Table 4 shows eBPF-Persist (9.4 %) above built-in logging (8.6 %). The conclusion softens this to "a similar or a lower impact" (Section 6, p. 317). Cite the table, not the abstract. They could not explain why EBPF-Active cost as much as EBPF-Persist (Section 4.3.3, p. 315).
- Not measured: event loss, capacity, latency results (recorded but not reported), library comparison, in-kernel probe cost.
- How we differ: database tracing for replay at one load level, against our three-mechanism, three-workload overhead map at four rates with exact tests.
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
- Read: full PDF (2026-12-04). Title as printed: "Dissecting Storage I/O Tracing Overhead of eBPF: A Component-Level Analysis" (p. 1).
- What they measured: the cost of each stage of an eBPF tracing pipeline (probe triggering, filtering, ring-buffer reservation, event building, committing, userspace retrieval; Section 2.2, p. 3) on storage I/O, by enabling the stages one at a time (p. 4).
- Method (checked, pp. 4-5): IOTracer, a BCC-based tool, with two probes (`vfs_read`, `vfs_write`). fio, sync engine, 50/50 read/write, 1, 8 and 16 jobs, 4, 64 and 256 KB blocks, 30 s per run, apparently not rate-limited. Two back ends: a Samsung mSATA SSD (ext4) and a RAM disk. One laptop: ThinkPad T430, i7-3520M (2 cores, 4 threads), 16 GB, Linux 6.0. Page cache flushed, swap off; three runs per configuration, average reported; no variance, tests or confidence intervals. The ring buffer is set to its 1 GB maximum "to prevent event loss from affecting the measurements" (p. 5), so drops are avoided, not measured.
- Claim we cite (checked, p. 5): overhead is fio throughput loss in MB/s, Overhead_i = (T_{i-1} − T_i) / T_base × 100, so every figure is a share of baseline throughput, not of latency or CPU. 4 KB blocks lost 37.06 % (8 jobs) and 38.09 % (16 jobs) on the SSD, and 39.99 % and 41.17 % on the RAM disk; 256 KB blocks lost 2.24-8.45 % on the SSD. Event retrieval contributed up to 23.55 % and probe triggering up to 11.07 % (both RAM disk); on the SSD these were 3.91-23.00 % and up to 6.52 %. So the abstract's "up to 41 %" is the RAM disk, and its "24 % and 11 %" are percentage points of baseline throughput from two different configurations, not shares of the total overhead. Retrieval cost is a residual, not measured in isolation (p. 4).
- Also: idle probes cost little; 2, 4 and 8 probes at the VFS level with only two triggered gave 6.18, 6.08 and 6.91 % (Table 2, p. 6; not re-checked). The introduction says large-I/O overhead is "around 1-2 %" (p. 2), lower than the 2.24-8.45 % measured.
- How we differ: they measure unthrottled peak throughput with one mechanism; we hold fio at fixed rates and measure CPU, latency and event loss against perf and a collector, then capacity separately. Their result that cost follows the event rate agrees in direction with our fio and redis findings. Our eBPF narrow scope for fio filters by device number; theirs filters by PID.
- Cluster: B. Closest paper for the fio results.

## craun2024untraced
- Verified: DOI 10.1145/3672197.3673431 (Crossref; SIGCOMM Workshop on eBPF and Kernel Extensions, 2024, pp. 16-22).
- Read: full PDF (2026-12-04), by a reading pass; numbers below are not yet re-checked against the PDF. Title as printed: "Eliminating eBPF Tracing Overhead on Untraced Processes"; venue printed as eBPF '24 (p. 16).
- What they measured: the cost that attached eBPF programs put on processes they are not meant to trace ("untraced overhead") (p. 16). A short design paper with two small measurements (Section 2.2); the proposed design is not implemented or evaluated.
- Method: Linux 6.8 (plus a modified kernel for pre-eBPF filtering); hardware not stated; the toolchain (BCC, libbpf or bpftrace) not stated. A `bpf_printk()` program on `sys_enter_read` and `sys_enter_sendmsg` tracepoints; 10,000 calls, 10 runs, mean ± standard deviation (p. 17, Fig. 3). memcached in two dual-core VMs with memaslap, five runs averaged (p. 18). No tests.
- Three filtering designs (pp. 17-18): post-eBPF (filter by PID in userspace), in-eBPF (the program checks the PID and returns early; what bpftrace does), pre-eBPF (a kernel flag checked before the program runs; not used in practice).
- Results (reading pass, p. 18): memcached throughput fell about 2.7 % with in-eBPF and 1.5 % with pre-eBPF filtering; pre-eBPF added 54 ns to read (15 %) and 112 ns to sendmsg (6 %); in-eBPF cost grows with the number of programs on a hook (Fig. 4). Re-check before citing any number.
- Proposed design (Section 3, pp. 19-20): per-process "kernel views" so that untraced processes never hit the probe. No implementation, no results. The abstract's "excessive overhead" describes costs of about 1.5-10 % in their one memcached test.
- Use in our paper: supports the caveat that our eBPF narrow scope (in-program filtering) still charges every process a small per-event cost. They do not test `raw_syscalls`, event loss, capacity or `bpf_stats`.
- Cluster: B.

## Cluster D: collector and agent overhead

## nou2025tracing
- Verified: DOI 10.1145/3680256.3721316 (Crossref; ICPE '25 Companion, pp. 162-166).
- Read: full PDF (2026-12-04). Method and the Section 4 numbers were re-checked against pp. 163-164; the serverless and Fig. 4 claims come from a reading pass and are not re-checked. Title as printed: "Investigating Performance Overhead of Distributed Tracing in Microservices and Serverless Systems" (p. 162).
- What they measured: throughput, latency and resource cost of automatic OpenTelemetry and Elastic APM instrumentation, and where the cost comes from (Section 3, p. 163).
- Method: one Xeon Silver 4416+ node (20 cores), Ubuntu 22.04.4, Kubernetes (p. 163). TechEmpower endpoints on Flask, Spring, Go and Node.js with PostgreSQL, driven by k6 at a constant arrival rate (rate values not stated; Section 4, pp. 163-164); five SeBS serverless functions, 5 instrumented and 5 plain executions each (Section 5.1, p. 165). Medians, means and box plots; no tests. The OpenTelemetry Collector is never mentioned; sampling not stated.
- Results (checked, p. 164, except where marked): microservice throughput fell 19.55-80.18 % across frameworks (Section 4.2, p. 164); median throughput over all frameworks fell 38.6 % (OpenTelemetry) and 49.4 % (Elastic) (Section 4.2.1, p. 164); microservice latency rose about 7-43 % (Section 4.2.2, p. 164). Reading pass, not re-checked: the abstract's "up to 175 %" is one serverless function's median latency (dynamic-html, Section 5.2, p. 165); the export stage was the largest cost for two microservice endpoints (Fig. 4, Section 6, pp. 165-166); serialization is not separated from export. Re-check before citing any number.
- Use in our paper: all of their cost is inside the instrumented application; no separate collector process is measured. That supports treating our scraper-mode collector as a different kind of cost (our inference, not their claim).
- How we differ: they trace in the application (spans); our collector arm is a sidecar that scrapes metrics and is rate-invariant by construction.
- Cluster: D.

## reichelt2026agents
- Verified: DOI 10.1145/3777884.3797004 (Crossref; ICPE 2026, pp. 147-161, May 2026).
- Read: full PDF (2026-12-04). Method, Tables 2-3 and the record-loss passage were re-checked against pp. 151-152. Title as printed: "Benchmarking the Overhead of Distributed Tracing Agents" (p. 147); three ACM artifact badges.
- What they measured: per-call overhead of seven Java tracing agents (Elastic APM, inspectIT, Kieker, OpenTelemetry, Pinpoint, Scouter, SkyWalking) with MooBench, and the root causes with async-profiler (pp. 147-153).
- Method: AMD Ryzen 7 5700G (Linux 5.14, OpenJDK 21) and a Raspberry Pi 5 (p. 151). MooBench: single-threaded recursive calls, 2,000,000 executions, 10 JVM starts per configuration, call depth 10, and depths 2-128 for scaling (pp. 151-152). Mean ± standard deviation and per-agent linear fits (Tables 2-3); no tests or confidence intervals. Data on Zenodo (DOI 10.5281/zenodo.17639772, p. 151).
- Results (checked, Table 3, p. 152): per-call slopes from 92.79 ns (Pinpoint) to 656.79 ns (inspectIT); OpenTelemetry 315.28 ns; Kieker 133.92 ns, the lowest among agents that keep all records (Table 3, p. 152). Pinpoint and Scouter lose records, found qualitatively (Scouter showed 30-40 % of 100,000 calls), with no loss rate defined (p. 152).
- How we differ: Java method-level agents in a single-threaded microbenchmark, with no load levels and no capacity test, against system-level tracers on three services at four rates. A model for artifact packaging (Zenodo DOI, badges).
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

- Five entries are abstract-only and six are not read. Related-work text may describe them only at the level written above. (**Update 2026-12-04:** the five abstract-only papers were read in full from PDFs the user downloaded through the library. Numbers marked "checked" were re-read from the PDF; Craun's numbers and the parts marked "reading pass" must be re-checked before a number is cited. The six "not read" entries are cited for method only.)
- Cluster A (eBPF fundamentals) had no entry after task 7. Task 9 added McCanne and Jacobson (1993) and documentation entries for BCC, perf and the Collector.
- The Rezvani numbers come from a preprint that says the measurement will be added later.
