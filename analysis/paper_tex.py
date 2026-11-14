#!/usr/bin/env python3
"""LaTeX tables and number macros for the paper, from committed analysis outputs.

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/paper_tex.py           # writes paper/generated/*.tex
    python3 -I analysis/paper_tex.py --check   # recompute, fail if any generated file differs

Computes no new statistics. Every result in the paper's prose is a macro \\NUM{name} defined in
paper/generated/numbers.tex, each with a "% source:" comment; tables are included from the same
folder. A new number needed in the text is added to numbers() below and regenerated, never typed.

Every generated file starts with provenance comment lines (harness commit, Python version, sha256 of
each input), made by analysis/outputs.py. --check ignores only the harness-commit line.

Rules for the values (decided with the user, 2026-11-14):
  * Capacity (redefined 2026-11-14, final review; see capacity_report.py's docstring). The rate grid only
    brackets each arm's capacity C: highest clean rate <= C < first failing rate. ...CapUntracedRange and
    ...CapTracedRange carry that interval inside the value: "$[a, b)$", or "$\\geq$a" when the arm never
    failed. ...CapTracedLo (highest clean traced rate) and ...CapTracedFirstFail are plain rates, for a
    sentence that states the interval. ...CapLossMinPct is the loss lower bound, (untraced capacity - first
    failing traced rate) / untraced capacity, with "$\\geq$" inside the value; it is NA when that bound is
    not above zero or is undefined (a loss is then not detectable, which is not the same as zero), and
    ...CapLossMinText is the full sentence from capacity_report.loss_text. ...CapGridStep is the grid step
    at the traced failure. ...CapPlateauLo/Hi are descriptive only: the lowest and highest throughput a
    traced run served above the traced capacity, rounded outward to 100 (lower end down, upper end up).
    The table calls this column "traced throughput above capacity": for redis it is a plateau, for
    nginx it is not (the traced arms mostly kept up, and eBPF was clean again at 50000 req/s).
  * The ...EffectMin and ...EffectMax macros are the smallest and largest two-block estimates (% change)
    over the levels whose verdict is "effect" (q < 0.05 and at least the noise floor; the verdict is
    set in analysis/twoblock_stats.py and analysis/nginx_stats.py). Levels without an effect do not
    count. A cell with no effect level gives NA. ...EffectCount is the number of such levels (of 4).
  * NA stays NA: a value that an earlier analysis withheld is never turned into 0.
  * ...EffectLevels and ...EffectNegLevels name the levels with an effect (and with a negative one),
    or "none". ...DropLevels and ...DropLevelCount name and count the levels where any traced run lost an
    event (mech_lost > 0); dropCellCount and dropGroupCount count such cells over all workloads, and the
    workload-mechanism-scope groups they fall in (added 2026-11-14, final review).
    Tracer CPU (...TracerLo/Hi) and the largest drop rate (...DropMaxPct, in %) use the same
    rows and rules as L_summary.md. ...UntracedCpuLo/Hi and ...UntracedPNinetyNineLo/Hi are the untraced
    values at E1 and E4 from L_absolute.csv; ...AddedLo/Hi are added cores from L_crossover.csv.
  * The nginx perf wide E4 sensitivity values (...With, ...Sens, ...SensLo/Hi) are recomputed with
    nginx_stats.twoblock(), the function that printed them in nginx_L_twoblock_stats.md; they are
    outside the BH family and never an effect.
  * The Wilcoxon macros say per workload what the result is: nginx and fio are null by construction
    (too few tests at the minimum p for BH to reject), redis is not.
  * table_setup.tex (Appendix) is a chosen subset of the provenance keys (SETUP_KEYS), read from the
    same files and with the same parser as analysis/setup_table.py, so it cannot disagree with
    L_setup.md. Values are printed verbatim, except that a sha256 is cut to its first 12 hex digits
    (Docker's short image id). A key with more than one value lists every value with its file count;
    the Files column says how many of the provenance files carry the key.
"""
import argparse
import csv
import functools
import math
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capacity_report as cap  # noqa: E402
import crossover as xo  # noqa: E402
import nginx_stats as nsx  # noqa: E402
import outputs as out  # noqa: E402
import setup_table as sut  # noqa: E402
import summary_table as st  # noqa: E402
import wilcoxon_blocks as wb  # noqa: E402

ROOT = st.ROOT
GEN = os.path.join(ROOT, "paper", "generated")
RES = os.path.join(ROOT, "analysis", "results")
DIGITS = {"0": "Zero", "1": "One", "2": "Two", "3": "Three", "4": "Four", "5": "Five", "6": "Six",
          "7": "Seven", "8": "Eight", "9": "Nine"}
WORDS99 = {"99": "NinetyNine", "999": "NineNineNine", "50": "Fifty"}
NAME = {"perf": "perf", "ebpf": "eBPF", "collector": "collector"}
GEQ = "$\\geq$"
WLS = ("nginx", "fio", "redis")
MECHS = ("perf", "ebpf", "collector")
SCOPES = ("narrow", "wide")
METRICS = (("workload_cpu_cores", "cpu"), ("p50_ms", "p50"), ("p99_ms", "p99"), ("p999_ms", "p999"))


def macro_name(*parts):
    out_ = []
    for i, part in enumerate(parts):
        for tok in re.findall(r"[A-Za-z]+|\d+", str(part)):
            word = WORDS99.get(tok) or ("".join(DIGITS[c] for c in tok) if tok.isdigit() else tok)
            out_.append(word if (i == 0 and not out_) else word[0].upper() + word[1:])
    name = "".join(out_)
    return name[0].lower() + name[1:]


def tex_escape(s):
    # A minus sign before a number. Done before "…" becomes the en-dash "--", and never right after a
    # "-", so the en-dash of a range whose upper end is an unsigned 0.0 is not read as a minus sign.
    s = re.sub(r"(?<![\w-])-(?=\d)", lambda m: "$-$", s)
    s = re.sub(r" ?%", lambda m: r"\,\%", s.replace("…", "--"))  # one pass, so "%" is never escaped twice
    s = s.replace("&", r"\&").replace(">=", GEQ).replace("<=", r"$\leq$").replace("≈", r"$\approx$")
    s = s.replace("→", r"$\to$")
    return s.replace("<", "$<$").replace(">", "$>$")


def pct_tex(x):
    """Signed whole-number percent as TeX text; a rounded zero is plain 0."""
    s = f"{x:+.0f}"
    return "0" if s in ("+0", "-0") else s.replace("-", "$-$")


@functools.lru_cache(maxsize=None)
def twoblock(wl):
    rows, _ = st.read_twoblock(os.path.join(RES, f"{wl}_L_twoblock_stats.csv"))
    return rows


@functools.lru_cache(maxsize=None)
def capacity(wl):
    """{mech: analyse() result for the wide scope, with 'loss_text' added}. loss_text reads the module
    globals of capacity_report, so it is computed here while they are set for this workload."""
    cap.WL, cap.UNIT = wl, cap.WORKLOADS[wl][2]
    res = {}
    for m in cap.MECHS:
        r = cap.analyse(cap.load(cap.csv_path(m)))["wide"]
        r["loss_text"] = cap.loss_text(r, r["rates"][-1]["rate"])
        res[m] = r
    return res


@functools.lru_cache(maxsize=None)
def wilcoxon_family(wl, block):
    return wb.family(wl, block)


def interval_tex(cap_, fail):
    """An arm's capacity interval as TeX text (see the module docstring)."""
    if cap_ is None:
        return "NA" if fail is None else f"$<${fail}"
    return f"{GEQ}{cap_}" if fail is None else f"$[{cap_}, {fail})$"


def cap_values(res):
    """-> (untraced interval, traced interval, loss lower bound in %), each TeX text."""
    un = interval_tex(res["cap_a"][0], res["fail_a"])
    tr = interval_tex(res["cap_b"][0], res["fail_b"])
    _, pct, _ = cap.loss_bound(res)
    return un, tr, ("NA" if pct is None or pct <= 0 else f"{GEQ}{pct:.0f}")


def round_out(lo, hi):
    """A descriptive range rounded outward to 100: the lower end down, the upper end up, so the printed
    range always contains every run (2026-11-14, last fix round; rounding to nearest put 23731 req/s
    outside "22800 to 23700")."""
    return str(int(math.floor(lo / 100) * 100)), str(int(math.ceil(hi / 100) * 100))


def wilcoxon_reading(at, rej, need):
    if rej == 0 and at < need:
        return (f"null by construction: {at} tests at the minimum p, and BH over 96 tests needs at least "
                f"{need} to reject any")
    if rej == 0:
        return f"{at} tests at the minimum p, none rejected"
    return f"BH rejects {rej} of the {at} tests at the minimum p"


def read_commented_csv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(l for l in f if not l.startswith("#")))


def crossover_rows():
    return read_commented_csv(os.path.join(RES, "L_crossover.csv"))


def crossover_pairs():
    return read_commented_csv(os.path.join(RES, "L_crossover_pairs.csv"))


@functools.lru_cache(maxsize=None)
def nginx_sensitivity():
    """The nginx sensitivity rows (nginx_stats.SENSITIVITY), recomputed by the same function that wrote
    nginx_L_twoblock_stats.md; that file prints them, the CSV does not."""
    return tuple(nsx.twoblock(list(nsx.INPUTS_B2))[2])


def numbers():
    """(macro name, value text, source). Extend while writing; keep sources exact."""
    out_ = []
    # Overhead: effect levels only (see the module docstring).
    for wl in WLS:
        rows = twoblock(wl)
        src = f"analysis/results/{wl}_L_twoblock_stats.csv"
        for mech in MECHS:
            for scope in SCOPES:
                for metric, short in METRICS:
                    sel = [r for r in rows if r["mechanism"] == mech and r["scope"] == scope and r["metric"] == metric]
                    eff = [float(r["est_pct"]) for r in sel if r["verdict"] == "effect"]
                    how = f"{src} rows {mech} {scope} {metric}, verdict effect"
                    out_.append((macro_name(wl, mech, scope, short, "effect", "min"),
                                 pct_tex(min(eff)) if eff else "NA", f"{how}: min est_pct"))
                    out_.append((macro_name(wl, mech, scope, short, "effect", "max"),
                                 pct_tex(max(eff)) if eff else "NA", f"{how}: max est_pct"))
                    out_.append((macro_name(wl, mech, scope, short, "effect", "count"), str(len(eff)),
                                 f"{how}: number of levels"))
                    lv = sorted(r["level"] for r in sel if r["verdict"] == "effect")
                    neg = sorted(r["level"] for r in sel if r["verdict"] == "effect" and float(r["est_pct"]) < 0)
                    out_.append((macro_name(wl, mech, scope, short, "effect", "levels"), ", ".join(lv) or "none",
                                 f"{how}: levels"))
                    out_.append((macro_name(wl, mech, scope, short, "effect", "neg", "levels"), ", ".join(neg) or "none",
                                 f"{how} and est_pct < 0: levels"))
    # Tracer CPU and drop rate per cell (summary_table.tracer_cell / drop_cell, same rows as L_summary.md).
    drop_cells = []
    for wl in WLS:
        rows, mpaths = st.read_twoblock(os.path.join(RES, f"{wl}_L_twoblock_stats.csv"))
        for mech in MECHS:
            matrix = st.load_matrix([p for p in mpaths if p.endswith(f"_{mech}.csv")])
            for scope in SCOPES:
                rates = sorted({int(float(r["rate_target"])) for r in rows
                                if r["mechanism"] == mech and r["scope"] == scope})
                mx = [r for r in matrix if r["scope"] == scope]
                src = f"{wl} {mech} matrix CSVs (both blocks), scope {scope}"
                for tag, rate in (("lo", rates[0]), ("hi", rates[-1])):
                    v = [float(r["tracer_cpu_cores"]) for r in mx if r["traced"] == "1"
                         and int(float(r["rate_target"])) == rate and r["tracer_cpu_cores"] != "NA"]
                    out_.append((macro_name(wl, mech, scope, "tracer", tag),
                                 f"{statistics.median(v):.3f}" if v else "NA",
                                 f"{src}: median tracer_cpu_cores of traced runs at {rate} (summary_table.tracer_cell)"))
                d = st.drop_cell(mx)
                out_.append((macro_name(wl, mech, scope, "drop", "max", "pct"), d,
                             f"{src}: largest mech_drop_rate of any traced run, in % (summary_table.drop_cell)"))
                # mech_lost, not mech_drop_rate: the rate is stored to 6 decimals, so 2 lost events
                # in a long fio run read 0.000000
                lossy = sorted({"E" + r["level"] for r in mx if r["traced"] == "1"
                                and r["mech_lost"] not in ("NA", "") and int(r["mech_lost"]) > 0})
                drop_cells += [(wl, mech, scope, lv) for lv in lossy]
                out_.append((macro_name(wl, mech, scope, "drop", "levels"), ", ".join(lossy) or "none",
                             f"{src}: levels with mech_lost > 0 in any traced run"))
                out_.append((macro_name(wl, mech, scope, "drop", "level", "count"), str(len(lossy)),
                             f"{src}: number of levels with mech_lost > 0 in any traced run"))
    msrc = "all matrix CSVs (both blocks): cells (workload, mechanism, scope, level) with mech_lost > 0"
    out_.append(("dropCellCount", str(len(drop_cells)), msrc + " in any traced run"))
    out_.append(("dropGroupCount", str(len({c[:3] for c in drop_cells})),
                 msrc + ", counted as workload-mechanism-scope groups"))
    # Untraced absolute values at the lowest and highest level (analysis/results/L_absolute.csv).
    for r in read_commented_csv(os.path.join(RES, "L_absolute.csv")):
        if r["level"] not in ("E1", "E4"):
            continue
        tag = "lo" if r["level"] == "E1" else "hi"
        src = f"analysis/results/L_absolute.csv row {r['workload']} {r['mechanism']} {r['scope']} {r['level']}"
        base = (r["workload"], r["mechanism"], r["scope"], "untraced")
        out_.append((macro_name(*base, "cpu", tag), f"{float(r['untraced_cpu_cores']):.3f}",
                     f"{src}, column untraced_cpu_cores"))
        out_.append((macro_name(*base, "p99", tag), f"{float(r['untraced_p99_ms']):.2f}",
                     f"{src}, column untraced_p99_ms"))
    # Added cores at the lowest and highest level (analysis/results/L_crossover.csv).
    for r in crossover_rows():
        src = f"analysis/results/L_crossover.csv row {r['workload']} {r['mechanism']} {r['scope']}"
        for col, tag in (("added_cores_lowest", "lo"), ("added_cores_highest", "hi")):
            out_.append((macro_name(r["workload"], r["mechanism"], r["scope"], "added", tag),
                         tex_escape(f"{float(r[col]):.3f}"), f"{src}, column {col}"))
    # Events per unit of rate (request or I/O) and added CPU per event, at the lowest and highest rate:
    # the points behind the Table III fits (crossover.cell_points, both blocks averaged per rate).
    for wl in WLS:
        for mech in MECHS:
            for scope in SCOPES:
                pts = xo.cell_points(wl, mech, scope)
                rates = sorted({q["rate"] for q in pts})
                src = f"analysis/crossover.py cell_points({wl}, {mech}, {scope}), mean of both blocks"
                for tag, rate in (("lo", rates[0]), ("hi", rates[-1])):
                    q = [t for t in pts if t["rate"] == rate]
                    ev = statistics.mean(t["events_per_s"] for t in q)
                    add = statistics.mean(t["added_cores"] for t in q)
                    out_.append((macro_name(wl, mech, scope, "events", "per", "unit", tag), f"{ev / rate:.2f}",
                                 f"{src} at {rate}: events_per_s / rate"))
                    out_.append((macro_name(wl, mech, scope, "added", "us", "per", "event", tag),
                                 tex_escape(f"{add / ev * 1e6:.2f}") if ev > 0 else "NA",
                                 f"{src} at {rate}: added_cores / events_per_s, microseconds"))
    # nginx perf wide E4 with and without the transient run (sensitivity, outside the BH family).
    for s in nginx_sensitivity():
        src = (f"analysis/nginx_stats.py twoblock() sensitivity row {s['mechanism']} {s['scope']} {s['level']} "
               f"{s['metric']} (dropped {s['dropped']})")
        short = dict(METRICS)[s["metric"]] if s["metric"] in dict(METRICS) else None
        if short not in ("p99", "p999"):
            continue
        base = (s["mechanism"], s["scope"], s["level"], short)
        for col, tag in (("est_with_pct", "with"), ("est_pct", "sens"), ("ci_lo_pct", "sens lo"), ("ci_hi_pct", "sens hi")):
            out_.append((macro_name("nginx", *base, *tag.split()), tex_escape(f"{s[col]:+.1f}"), f"{src}, {col}"))
    # redis: largest shift of any estimate when second-level runs are dropped.
    rs = read_commented_csv(os.path.join(RES, "redis_L_twoblock_sensitivity.csv"))
    out_.append(("redisSensMaxShiftPts", f"{max(abs(float(r['est_pct']) - float(r['est_with_pct'])) for r in rs):.1f}",
                 "analysis/results/redis_L_twoblock_sensitivity.csv: max |est_pct - est_with_pct|, points"))
    # fio: stored overhead minus overhead on fio's own CPU (start gate inside the window).
    gc = [float(r["stored_minus_fio_own_pts"]) for r in read_commented_csv(os.path.join(RES, "fio_L_gate_check.csv"))]
    gsrc = "analysis/results/fio_L_gate_check.csv column stored_minus_fio_own_pts"
    out_.append(("fioGateCheckMinPts", tex_escape(f"{min(gc):+.2f}"), gsrc + ": min"))
    out_.append(("fioGateCheckMaxPts", tex_escape(f"{max(gc):+.2f}"), gsrc + ": max"))
    # Capacity (wide scope; perf and eBPF).
    for wl in WLS:
        for mech, res in capacity(wl).items():
            csrc = f"{cap.WORKLOADS[wl][0]}/{mech}/capacity via capacity_report.analyse"
            un, tr, loss = cap_values(res)
            _, _, step = cap.loss_bound(res)
            plat = res["plateau_b"]
            out_.append((macro_name(wl, mech, "cap", "untraced", "range"), un,
                         csrc + " (cap_a, fail_a: highest clean rate <= C < first failing rate)"))
            out_.append((macro_name(wl, mech, "cap", "traced", "range"), tr,
                         csrc + " (cap_b, fail_b: highest clean rate <= C < first failing rate)"))
            out_.append((macro_name(wl, mech, "cap", "traced", "lo"), str(res["cap_b"][0]) if res["cap_b"][0] else "NA",
                         csrc + " (cap_b: highest clean traced rate, lower end of the interval)"))
            out_.append((macro_name(wl, mech, "cap", "traced", "first", "fail"), str(res["fail_b"] or "none"),
                         csrc + " (fail_b: first failing traced rate, upper end of the interval)"))
            out_.append((macro_name(wl, mech, "cap", "loss", "min", "pct"), loss,
                         csrc + " (capacity_report.loss_bound: 100 * (cap_a - fail_b) / cap_a, NA if not > 0)"))
            out_.append((macro_name(wl, mech, "cap", "loss", "min", "text"), tex_escape(res["loss_text"]),
                         csrc + " (capacity_report.loss_text)"))
            out_.append((macro_name(wl, mech, "cap", "grid", "step"), "NA" if step is None else str(step),
                         csrc + " (fail_b - cap_b)"))
            plo, phi = ("NA", "NA") if plat is None else round_out(*plat)
            out_.append((macro_name(wl, mech, "cap", "plateau", "lo"), plo,
                         csrc + " (plateau_b: min throughput of traced runs above cap_b, rounded down to 100; descriptive)"))
            out_.append((macro_name(wl, mech, "cap", "plateau", "hi"), phi,
                         csrc + " (plateau_b: max throughput of traced runs above cap_b, rounded up to 100; descriptive)"))
            out_.append((macro_name(wl, mech, "drop", "onset"), tex_escape(st.onset_text(res, cap.WORKLOADS[wl][2])),
                         csrc + " (summary_table.onset_text)"))
            stray = res["cap_b"][2]
            out_.append((macro_name(wl, mech, "cap", "clean", "above"), ", ".join(map(str, stray)) or "none",
                         csrc + " (cap_b: traced rates clean above the first failure, not counted)"))
    # Crossover fits (NA stays NA) and pairs.
    for r in crossover_rows():
        src = f"analysis/results/L_crossover.csv row {r['workload']} {r['mechanism']} {r['scope']}"
        base = (r["workload"], r["mechanism"], r["scope"])
        for col, short in (("fixed_cost_cores", "fixed"), ("ns_per_event", "ns", ), ("cores_per_1000_rate", "per1000"),
                           ("r2_events", "r2events"), ("r2_rate", "r2rate")):
            # same formats as table_crossover (fixed .3f, ns .0f, per 1000 .4f); R² keeps 3 significant digits
            spec = {"fixed_cost_cores": ".3f", "ns_per_event": ".0f", "cores_per_1000_rate": ".4f"}.get(col, ".3g")
            out_.append((macro_name(*base, "cross", short), na_fmt(r[col], spec), f"{src}, column {col}"))
        out_.append((macro_name(*base, "threshold"), tex_escape(r["threshold_rate"]), f"{src}, column threshold_rate"))
    pairs = crossover_pairs()
    for r in pairs:
        out_.append((macro_name(r["workload"], r["scope"], "cross", r["pair"]), tex_escape(r["result"]),
                     f"analysis/results/L_crossover_pairs.csv row {r['workload']} {r['scope']} {r['pair']}"))
    psrc = "analysis/results/L_crossover_pairs.csv"
    higher = [r for r in pairs if r["result"].endswith("higher at every tested rate")]
    noise = [r for r in pairs if r["result"] == xo.NOISE_TEXT]
    out_.append(("crossoverPairsTotal", str(len(pairs)), psrc + " rows"))
    out_.append(("crossoverPairsHigher", str(len(higher)), psrc + " results ending 'higher at every tested rate'"))
    out_.append(("crossoverPairsNoise", str(len(noise)), psrc + " results 'difference within noise'"))
    out_.append(("crossoverReported", str(len(pairs) - len(higher) - len(noise)), psrc + " all other results (a crossover rate)"))
    # Wilcoxon, per workload and block.
    n = wb.family("nginx", 1)[0]["n_traced"]
    need = wb.min_rejectable_count(len(wilcoxon_family("nginx", 1)), n)
    for wl in WLS:
        for b in (1, 2):
            fam = wilcoxon_family(wl, b)
            at = sum(abs(r["p"] - wb.min_p(n)) < 1e-12 for r in fam)
            rej = sum(r["q_bh"] < wb.ALPHA for r in fam)
            src = f"analysis/wilcoxon_blocks.py family({wl}, {b})"
            out_.append((macro_name(wl, "block", b, "wilcoxon", "tests"), str(len(fam)), src))
            out_.append((macro_name(wl, "block", b, "wilcoxon", "atmin"), str(at), src + " p == min_p"))
            out_.append((macro_name(wl, "block", b, "wilcoxon", "rejected"), str(rej), src + " q_bh < 0.05"))
            out_.append((macro_name(wl, "block", b, "wilcoxon", "reading"), tex_escape(wilcoxon_reading(at, rej, need)),
                         src + " wilcoxon_reading"))
    out_.append(("wilcoxonMinP", f"{wb.min_p(n):.5f}", f"analysis/wilcoxon_blocks.py min_p({n})"))
    out_.append(("wilcoxonNeedAtMin", str(need), f"analysis/wilcoxon_blocks.py min_rejectable_count(96, {n})"))
    # Clock above the 2.9 GHz cap: rows of the 18 matrix CSVs with freq_verdict == out_of_band.
    oob = []
    for path in out.all_inputs():
        with open(path, encoding="utf-8") as f:
            oob += [r for r in csv.DictReader(f) if r["freq_verdict"] == "out_of_band"]
    fsrc = "the 18 matrix CSVs (analysis/outputs.py all_inputs), rows freq_verdict == out_of_band"
    out_.append(("freqOutOfBandRows", str(len(oob)), fsrc))
    out_.append(("freqOutOfBandTraced", str(sum(r["traced"] in ("1", "true", "True") for r in oob)),
                 fsrc + ", traced"))
    ghz = [int(r["freq_max_khz"]) / 1e6 for r in oob]
    out_.append(("freqOutOfBandMinGHz", f"{min(ghz):.2f}" if ghz else "NA", fsrc + ", min freq_max_khz / 1e6"))
    out_.append(("freqOutOfBandMaxGHz", f"{max(ghz):.2f}" if ghz else "NA", fsrc + ", max freq_max_khz / 1e6"))
    # redis latency levels over both blocks (analysis/results/redis_L_levels.csv, from analysis/redis_levels.py).
    lv = read_commented_csv(os.path.join(RES, "redis_L_levels.csv"))
    sec = [r for r in lv if r["level"] == "second"]
    lsrc = "analysis/results/redis_L_levels.csv"
    out_.append(("redisLevelRuns", str(len(lv)), lsrc + " rows"))
    out_.append(("redisLevelSecond", str(len(sec)), lsrc + " rows level == second"))
    out_.append(("redisLevelSecondUntraced", str(sum(r["traced"] == "0" for r in sec)),
                 lsrc + " rows level == second and traced == 0"))
    out_.append(("redisLevelSecondCollector", str(sum(r["mechanism"] == "collector" for r in sec)),
                 lsrc + " rows level == second and mechanism == collector"))
    # Drift check: bracket tries that ran (stale tries never ran) and those that failed drift.
    dt = [r for r in read_commented_csv(os.path.join(RES, "L_drift_tries.csv")) if r["verdict"] != "stale"]
    dsrc = "analysis/results/L_drift_tries.csv rows verdict != stale"
    out_.append(("driftTriesRun", str(len(dt)), dsrc))
    out_.append(("driftTriesFailed", str(sum(r["verdict"] == "drift" for r in dt)), dsrc + " and verdict == drift"))
    return out_


def input_paths():
    """{generated file name: absolute input paths}; each file's header lists exactly its own inputs."""
    tb = [os.path.join(RES, f"{wl}_L_twoblock_stats.csv") for wl in WLS]
    capp = []
    for wl in WLS:
        cap.WL, cap.UNIT = wl, cap.WORKLOADS[wl][2]
        capp += [cap.csv_path(m) for m in cap.MECHS]
    xop = [os.path.join(RES, "L_crossover.csv"), os.path.join(RES, "L_crossover_pairs.csv")]
    wlx = out.all_inputs()
    extra = [os.path.join(RES, n) for n in ("L_absolute.csv", "redis_L_twoblock_sensitivity.csv", "fio_L_gate_check.csv",
                                                 "redis_L_levels.csv", "L_drift_tries.csv")]
    return {"numbers.tex": tb + capp + xop + wlx + extra, "table_overhead.tex": tb, "table_capacity.tex": capp,
            "table_crossover.tex": xop, "table_wilcoxon.tex": wlx, "table_setup.tex": list(setup_files())}


def with_header(name, body, inputs):
    return "\n".join(out.header("paper_tex.py", inputs[name], "% ")) + "\n" + body


def numbers_tex():
    lines = ["% do not edit by hand", r"\newcommand{\NUM}[1]{\ifcsname num@#1\endcsname\csname num@#1\endcsname\else"
             r"\PackageError{numbers}{Undefined number macro '#1'}{Check the name against generated/numbers.tex.}\fi}"]
    for name, val, src in numbers():
        lines.append(rf"\expandafter\newcommand\csname num@{name}\endcsname{{{val}}} % source: {src}")
    return "\n".join(lines) + "\n"


def table_overhead():
    lines = [r"\begin{tabular}{lllllll}", r"\toprule",
             r"Workload & Mechanism & Scope & Workload CPU (\%) & p50 (\%) & p99 (\%) & p999 (\%) \\", r"\midrule"]
    for wl in WLS:
        rows = twoblock(wl)
        for mech in MECHS:
            for scope in SCOPES:
                cells = []
                for metric in ("workload_cpu_cores", "p50_ms", "p99_ms", "p999_ms"):
                    sel = sorted((r for r in rows if r["mechanism"] == mech and r["scope"] == scope
                                  and r["metric"] == metric), key=lambda r: r["level"])
                    cells.append(tex_escape(st.metric_cell(sel)))
                lines.append(f"{wl} & {NAME[mech]} & {scope} & " + " & ".join(cells) + r" \\")
        lines.append(r"\midrule" if wl != "redis" else r"\bottomrule")
    lines.append(r"\end{tabular}")
    return "\n".join(lines) + "\n"


def table_capacity():
    lines = [r"\begin{tabular}{lllllll}", r"\toprule",
             # two-line headers (\shortstack needs no package), so the table fits the text width
             r"Workload & Mechanism & \shortstack[l]{Untraced\\capacity} & \shortstack[l]{Traced\\capacity} "
             r"& \shortstack[l]{Loss, lower\\bound (\%)} & \shortstack[l]{Traced throughput\\above capacity} "
             r"& Drop onset \\", r"\midrule"]
    for wl in WLS:
        unit = cap.WORKLOADS[wl][2]
        for mech, res in capacity(wl).items():
            un, tr, loss = cap_values(res)
            _, pct, step = cap.loss_bound(res)
            if loss == "NA" and pct is not None:
                loss = f"none detectable (step {step})"
            plat = res["plateau_b"]
            pl = "NA" if plat is None else "--".join(round_out(*plat))
            lines.append(f"{wl} ({unit}) & {NAME[mech]} & {un} & {tr} & {loss} & {pl} "
                         f"& {tex_escape(st.onset_text(res, unit))} " + r"\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def na_fmt(v, spec):
    return "NA" if v == "NA" else tex_escape(format(float(v), spec))  # minus sign as math


def table_crossover():
    note = ("Two reporting rules were chosen after seeing the first outputs (post hoc): a fitted value is printed "
            "only if its fit has $R^2 \\geq 0.9$ and a positive slope, otherwise NA; and two mechanisms are "
            "reported as ``within noise'' when their largest difference in added CPU is below 0.05 cores. "
            "Descriptive, not tested.")
    lines = [r"\begin{tabular}{lllrrrl}", r"\toprule",
             r"Workload & Mechanism & Scope & Fixed (cores) & ns/event & cores/1000 rate & 5\,\% threshold \\", r"\midrule"]
    for r in crossover_rows():
        lines.append(f"{r['workload']} & {NAME[r['mechanism']]} & {r['scope']} & {na_fmt(r['fixed_cost_cores'], '.3f')} & "
                     f"{na_fmt(r['ns_per_event'], '.0f')} & {na_fmt(r['cores_per_1000_rate'], '.4f')} & "
                     f"{tex_escape(r['threshold_rate'])} " + r"\\")
    lines += [r"\bottomrule", r"\multicolumn{7}{p{0.95\linewidth}}{\footnotesize " + note + r"} \\", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def table_wilcoxon():
    n = wb.family("nginx", 1)[0]["n_traced"]
    need = wb.min_rejectable_count(len(wilcoxon_family("nginx", 1)), n)
    lines = [r"\begin{tabular}{llrrrrp{0.38\linewidth}}", r"\toprule",
             r"Workload & Block & Tests & Min $p$ & Tests at min $p$ & Rejected & Reading \\", r"\midrule"]
    for wl in WLS:
        for b in (1, 2):
            fam = wilcoxon_family(wl, b)
            at = sum(abs(r["p"] - wb.min_p(n)) < 1e-12 for r in fam)
            rej = sum(r["q_bh"] < wb.ALPHA for r in fam)
            lines.append(f"{wl} & {b} & {len(fam)} & {min(r['p'] for r in fam):.5f} & {at} & {rej} & "
                         f"{tex_escape(wilcoxon_reading(at, rej, need))} " + r"\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


# (group, what it is, provenance key). Groups are separated by a rule. The full key list is in
# analysis/results/L_setup.md; keys left out are timestamps, locale, drive temperature paths and
# limits, the fio file's path and size (given in the Methodology), the kernel command line and
# redis-cli's version.
SETUP_KEYS = (
    ("host", "Operating system", "OS"),
    ("host", "Kernel", "KERNEL"),
    ("host", "Processor", "CPU_MODEL"),
    ("host", "BIOS", "BIOS_VERSION"),
    ("host", "IRQ time accounting", "KERNEL_CONFIG_IRQ_TIME_ACCOUNTING"),
    ("tools", "perf", "PERF_VERSION"),
    ("tools", "BCC", "BCC_VERSION"),
    ("tools", "OpenTelemetry Collector", "OTELCOL_VERSION"),
    ("tools", "Docker", "DOCKER_VERSION"),
    ("tools", "Python (harness)", "PYTHON_VERSION"),
    ("nginx", "nginx image", "NGINX_IMAGE_ID"),
    ("nginx", "wrk2 binary", "WRK2_SHA256"),
    ("nginx", "wrk2 event-loop patch", "WRK2_AE_FIX"),
    ("fio", "fio", "FIO_VERSION"),
    ("fio", "Drive", "FIO_DEVICE_MODEL"),
    ("fio", "Drive firmware", "FIO_DEVICE_FIRMWARE"),
    ("fio", "I/O scheduler", "FIO_DEVICE_SCHEDULER"),
    ("fio", "NVMe power-state limit (us)", "NVME_DEFAULT_PS_MAX_LATENCY_US"),
    ("redis", "redis server", "REDIS_SERVER_VERSION"),
    ("redis", "redis image", "REDIS_IMAGE_ID"),
    ("redis", "memtier\\_benchmark", "MEMTIER_VERSION"),
    ("redis", "Transparent huge pages", "TRANSPARENT_HUGEPAGE"),
    ("redis", "vm.overcommit\\_memory", "VM_OVERCOMMIT_MEMORY"),
)


def tt_escape(s):
    """Text for \\texttt{}: escape LaTeX specials, one pass."""
    rep = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "#": r"\#", "$": r"\$", "%": r"\%",
           "&": r"\&", "_": r"\_", "^": r"\^{}", "~": r"\~{}"}
    return "".join(rep.get(c, c) for c in s)


def short_sha(v):
    """'sha256:<64 hex>' or '<64 hex>  <path>' -> the first 12 hex digits; anything else unchanged."""
    m = re.match(r"^(?:sha256:)?([0-9a-f]{64})(?:\s|$)", v)
    return m.group(1)[:12] if m else v


@functools.lru_cache(maxsize=None)
def setup_files():
    return tuple(sut.files())


def table_setup_rows(envs):
    """LaTeX rows for SETUP_KEYS over parsed provenance files (pure, testable)."""
    n, d = len(envs), sut.distinct(envs)
    rows, group = [], None
    for g, what, key in SETUP_KEYS:
        if group is not None and g != group:
            rows.append(r"\midrule")
        group = g
        vals = d.get(key, {})
        if not vals:
            text, present = "not recorded", 0
        else:
            present = sum(vals.values())
            items = sorted(vals.items())
            text = "; ".join(r"\texttt{" + tt_escape(short_sha(v)) + "}" + (f" ({c})" if len(items) > 1 else "")
                             for v, c in items)
        rows.append(f"{what} & \\texttt{{{tt_escape(key)}}} & {text} & {present} of {n} " + r"\\")
    return rows


def table_setup():
    envs = []
    for p in setup_files():
        with open(p, encoding="utf-8") as f:
            envs.append(sut.parse_env(f.read()))
    # ragged right, so a long version string wraps without stretched spaces (array package, via siunitx)
    lines = [r"\begin{tabular}{@{}ll>{\raggedright\arraybackslash}p{0.36\textwidth}r@{}}", r"\toprule",
             r"What & Provenance key & Value & Files \\", r"\midrule"]
    lines += table_setup_rows(envs)
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def outputs():
    inputs = input_paths()
    bodies = {"numbers.tex": numbers_tex(), "table_overhead.tex": table_overhead(),
              "table_capacity.tex": table_capacity(), "table_crossover.tex": table_crossover(),
              "table_wilcoxon.tex": table_wilcoxon(), "table_setup.tex": table_setup()}
    return {name: with_header(name, body, inputs) for name, body in bodies.items()}


def run(check, gen=None):
    gen = gen or GEN
    outs = outputs()
    if not check:
        os.makedirs(gen, exist_ok=True)
    for name, text in outs.items():
        out.write_or_check(os.path.join(gen, name), text, check)
    return outs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    outs = run(args.check)
    print("check ok" if args.check else f"wrote {len(outs)} files in {GEN}")


if __name__ == "__main__":
    main()
