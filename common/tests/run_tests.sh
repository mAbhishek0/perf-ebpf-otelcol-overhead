#!/usr/bin/env bash
# run_tests.sh — logic tests that need no root and no hardware:  bash common/tests/run_tests.sh
# Covers lib.sh helpers, the nginx plugin's pure functions, wl_parse against a
# fixture, sample_stop's summary maths on a synthetic samples.tsv, and
# collect.sh end to end on a fake results dir. A green run means the logic is
# right, not that the pipeline works on hardware. The wrk2 fixture is
# real laptop output (pilot R10000, 2026-11-01).

set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAPTOP_ROOT="$(cd "$HERE/../.." && pwd)"
source "$LAPTOP_ROOT/common/config.env"
source "$LAPTOP_ROOT/common/lib.sh"
LOG_TAG=test
for f in sample cooldown collect; do source "$LAPTOP_ROOT/common/$f.sh"; done
source "$LAPTOP_ROOT/nginx-wrk2/workload.sh"

T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
NPASS=0 NFAIL=0
ok()   { NPASS=$((NPASS+1)); }
bad()  { NFAIL=$((NFAIL+1)); printf 'FAIL: %s\n' "$*"; }
t_eq() { if [[ "$2" == "$3" ]]; then ok; else bad "$1: expected '$2' got '$3'"; fi; }
t_near() { if awk -v e="$2" -v a="$3" 'BEGIN{ d=e-a; if (d<0) d=-d; exit !(d<0.001) }'; then ok; else bad "$1: expected ~$2 got '$3'"; fi; }
t_die() { local d=$1; shift; if ( "$@" ) >/dev/null 2>&1; then bad "$d: expected failure"; else ok; fi; }
t_ok()  { local d=$1; shift; if ( "$@" ) >/dev/null 2>&1; then ok; else bad "$d: expected success"; fi; }

# --- level_rate ---
LADDER="1:5000 2:10000 3:20000"
t_eq "level 2" 10000 "$(level_rate 2)"
t_eq "level 1" 5000 "$(level_rate 1)"
t_eq "R literal" 7500 "$(level_rate R7500)"
t_die "unknown level" level_rate 9

# --- run_id ---
t_eq "run_id" "L_nginx_perf_narrow_E2_try1_B3" "$(run_id nginx perf narrow 2 1 B3)"
t_eq "run_id block 2" "L_b2_nginx_perf_narrow_E2_try1_B3" "$(BLOCK=2 run_id nginx perf narrow 2 1 B3)"
t_eq "run_id block 1 explicit" "L_nginx_perf_narrow_E2_try1_B3" "$(BLOCK=1 run_id nginx perf narrow 2 1 B3)"
t_eq "run_id capacity" "L_cap_nginx_perf_wide_ER44000_try1_B3" "$(CAPACITY=1 run_id nginx perf wide R44000 1 B3)"

# --- capacity_levels (run_workload.sh --capacity) ---
t_eq "capacity levels" "R40000,R44000," "$(capacity_levels 40000,44000)"
t_eq "capacity level rate" 44000 "$(level_rate "$(capacity_levels 44000 | cut -d, -f1)")"
t_die "capacity bad list" capacity_levels "40000,,44000"
t_die "capacity non-number" capacity_levels "40k"
t_die "capacity zero-led" capacity_levels "040000"
t_die "capacity repeat" capacity_levels "40000,44000,40000"

# --- capacity_setup: --capacity-reps / --capacity-tag (Dec 2026 fine grid) ---
t_eq "run_id capacity tag" "L_capdec_nginx_perf_wide_ER44000_try1_B3" "$(CAPACITY=1 CAPACITY_TAG=dec run_id nginx perf wide R44000 1 B3)"
t_eq "run_id capacity empty tag unchanged" "L_cap_nginx_perf_wide_ER44000_try1_B3" "$(CAPACITY=1 CAPACITY_TAG= run_id nginx perf wide R44000 1 B3)"
t_eq "capacity default dir/reps/tries" "capacity 3 3 1" "$(CAPACITY_REPS=3; capacity_setup "" ""; echo "$CAPACITY_SUBDIR $CAPACITY_REPS $MEASURED_REPS $MAX_TRIES")"
t_eq "capacity tag dec reps 6" "capacity-dec 6 6 1 dec" "$(CAPACITY_REPS=3; capacity_setup 6 dec; echo "$CAPACITY_SUBDIR $CAPACITY_REPS $MEASURED_REPS $MAX_TRIES $CAPACITY_TAG")"
t_die "capacity bad tag" capacity_setup 6 "a/b"
t_die "capacity bad tag dash" capacity_setup 6 "-x"
t_die "capacity bad reps" capacity_setup 0 dec
t_die "capacity reps word" capacity_setup six dec
# the bracket runs MEASURED_REPS traced runs: 6 B roles for --capacity-reps 6
t_eq "capacity 6 B runs" "B1 B2 B3 B4 B5 B6" "$(CAPACITY_REPS=3; capacity_setup 6 dec; for (( r=1; r<=MEASURED_REPS; r++ )); do printf 'B%s ' "$r"; done | sed 's/ $//')"

# --- block_order (block >= 2: block 1's last order, reversed) ---
bo=$(mktemp)
printf '%s\n' "2026-11-07T18:20:10+05:30 ebpf levels: 2 4 3 1 scopes: narrow,wide" \
              "2026-11-07T23:58:26+05:30 ebpf block 1 levels: 2 4 3 1 scopes: narrow,wide" > "$bo"
t_eq "block_order reversed" "1 3 4 2 " "$(block_order "$bo" 1,2,3,4, | tr '\n' ' ')"
t_eq "block_order subset" "3 2 " "$(block_order "$bo" 2,3 | tr '\n' ' ')"
t_eq "block_order no match" "" "$(block_order "$bo" 9)"
rm -f "$bo"

# --- seeded_shuffle ---
a=$(seeded_shuffle 42 1 2 3 4 5 6); b=$(seeded_shuffle 42 1 2 3 4 5 6)
t_eq "shuffle deterministic" "$a" "$b"
t_eq "shuffle permutation" "1 2 3 4 5 6 " "$(sort <<<"$a" | tr '\n' ' ')"

# --- pct_diff / gt ---
t_eq "pct_diff" 9.5238 "$(pct_diff 100 110)"
t_eq "pct_diff symmetric" "$(pct_diff 110 100)" "$(pct_diff 100 110)"
t_eq "pct_diff equal" 0.0000 "$(pct_diff 5 5)"
# --- cpu_drift_limit (fio CPU floor) ---
t_eq "cpu limit no floor = pct" 5.0000 "$(cpu_drift_limit 1.0 1.1 0 5)"
t_eq "cpu limit floor wins at low CPU" 35.2000 "$(cpu_drift_limit 0.12 0.13 0.044 5)"
t_eq "cpu limit pct wins at high CPU" 5.0000 "$(cpu_drift_limit 1.0 1.0 0.044 5)"
t_eq "cpu limit zero mean" 5.0000 "$(cpu_drift_limit 0 0 0.044 5)"
# --- rel_spread (p99 drift calibration) ---
t_eq "rel_spread" 20.0000 "$(rel_spread 0.9 1.0 1.1)"
t_eq "rel_spread flat" 0.0000 "$(rel_spread 2 2 2)"
t_eq "rel_spread zero mean" 0.0000 "$(rel_spread 0 0)"
t_eq "trimmed spread ignores one stall" 15.9091 "$(rel_spread_trimmed 2.93 449.54 2.89 2.85 3.38 3.23)"
t_eq "trimmed spread small n untrimmed" 20.0000 "$(rel_spread_trimmed 0.9 1.0 1.1)"
printf 'Tcp:RetransSegs 5
Tcp:InSegs 1
' > "$T/n1"; printf 'Tcp:RetransSegs 9
' > "$T/n2"
t_eq "net_delta" 4 "$(net_delta "$T/n1" "$T/n2" Tcp:RetransSegs)"
t_eq "net_delta absent" 0 "$(net_delta "$T/n1" "$T/n2" Tcp:Nope)"
t_eq "pct_diff zeros" 0 "$(pct_diff 0 0)"
t_ok "gt true" gt 2 1
t_die "gt false" gt 1 2
t_die "gt equal" gt 1 1

# --- kv ---
kf="$T/kv.env"; : > "$kf"
kv_put "$kf" A hello; kv_put "$kf" B "two words"; kv_put "$kf" C "it's"
t_eq "kv A" hello "$(kv_get "$kf" A)"
t_eq "kv B" "two words" "$(kv_get "$kf" B)"
t_eq "kv quote stripped" its "$(kv_get "$kf" C)"
t_die "kv missing key" kv_get "$kf" ZZZ
t_die "kv missing file" kv_get "$T/nope.env" A

# --- nginx plugin pure functions (masks are max-CPU+1 bits wide, CPU 0 rightmost) ---
t_eq "affinity 4 workers" "0000001 0000100 0010000 1000000" \
  "$(WORKLOAD_CPUS=0,2,4,6 NGINX_WORKERS=4 _affinity_masks)"
t_eq "affinity 2 workers" "0000001 0000100" \
  "$(WORKLOAD_CPUS=0,2,4,6 NGINX_WORKERS=2 _affinity_masks)"
t_eq "to_ms us" 0.593000 "$(_to_ms 593.00us)"
t_eq "to_ms ms" 2.100000 "$(_to_ms 2.1ms)"
t_eq "to_ms s" 1750.000000 "$(_to_ms 1.75s)"
t_die "to_ms minutes" _to_ms 5m

# --- wl_parse against the fixture ---
pb="$T/parse"; mkdir -p "$pb"; cp "$HERE/fixtures/wrk2_L.txt" "$pb/workload.out"
wl_parse "$pb"
t_eq "parse throughput" 9989.95 "$(kv_get "$pb/wl.env" THROUGHPUT)"
t_eq "parse p50" 1.780000 "$(kv_get "$pb/wl.env" P50_MS)"
t_eq "parse p99" 3.510000 "$(kv_get "$pb/wl.env" P99_MS)"
t_eq "parse p999" 4.820000 "$(kv_get "$pb/wl.env" P999_MS)"
t_eq "parse errors" 0 "$(kv_get "$pb/wl.env" ERRORS)"
t_eq "parse max" 7.588 "$(kv_get "$pb/wl.env" MAX_MS)"
printf '  Socket errors: connect 0, read 1, write 0, timeout 3
' >> "$pb/workload.out"; : > "$pb/wl.env"; wl_parse "$pb"
t_eq "parse socket errors" 4 "$(kv_get "$pb/wl.env" ERRORS)"
printf 'garbage\n' > "$pb/workload.out"
t_die "parse garbage" wl_parse "$pb"

# --- sample_stop summary on a synthetic samples.tsv (2 workload CPUs) ---
# cols: epoch tracer gen energy temp irq tstale gstale | busy total x2 | freq x2
#       | irq dev timer ipi nmi pmi other | softirq net_rx net_tx
mk_samples() {  # mk_samples BUNDLE NROWS
  local b=$1 n=$2 i
  local -a rows=(
    $'100.0\tNA\tNA\t1000000\t50\t1000\t0\t0\t100\t1000\t100\t1000\t2900000\t2900000\t10\t20\t30\t40\t50\t60\t70\t80'
    $'101.0\tNA\t50\t3000000\t55\t1500\t0\t0\t300\t1500\t200\t1500\t2950000\t2900000\t11\t22\t33\t44\t55\t66\t77\t88'
    $'102.0\tNA\t150\t5000000\t60\t2000\t0\t0\t600\t2000\t300\t2000\t2900000\t2900000\t12\t24\t36\t48\t60\t72\t84\t96')
  mkdir -p "$b/samples"
  { echo '# header'; for (( i=0; i<n; i++ )); do echo "${rows[$i]}"; done; } > "$b/samples/samples.tsv"
  echo 262143328850 > "$b/samples/rapl_range"
  : > "$b/cooldown.env"; kv_put "$b/cooldown.env" TEMP_START_C 40
}
stop_with_fake_sampler() {  # a sleeping stand-in for the loop, killed by sample_stop
  WORKLOAD_CPUS="0,2"
  sleep 300 & echo $! > "$1/pids.sampler"
  sample_stop "$1"
}
sb="$T/samp3"; mk_samples "$sb" 3
t_ok "sample_stop 3 rows" stop_with_fake_sampler "$sb"
se="$sb/samples/summary.env"
t_near "busy pct" 35 "$(kv_get "$se" BUSY_PCT_WORKLOAD)"
t_eq "freq min" 2900000 "$(kv_get "$se" FREQ_MIN_KHZ)"
t_eq "freq max" 2950000 "$(kv_get "$se" FREQ_MAX_KHZ)"
t_near "watts" 2 "$(kv_get "$se" PKG_WATTS_MEAN)"
t_eq "temp start" 40 "$(kv_get "$se" TEMP_START_C)"
t_eq "temp max" 60 "$(kv_get "$se" TEMP_MAX_C)"
t_eq "tracer NA" NA "$(kv_get "$se" TRACER_CPU_CORES)"
t_near "loadgen" "$(calc "100/$(getconf CLK_TCK)")" "$(kv_get "$se" LOADGEN_CPU_CORES)"
t_eq "irq delta" 1000 "$(kv_get "$se" IRQ_WORKLOAD_DELTA)"
t_eq "samples" 3 "$(kv_get "$se" SAMPLES)"
i=0; for k in IRQ_DEV IRQ_TIMER IRQ_IPI IRQ_NMI IRQ_PMI IRQ_OTHER SOFTIRQ_NET_RX SOFTIRQ_NET_TX; do
  i=$((i+1)); t_eq "split $k" "$((2*i))" "$(kv_get "$se" ${k}_DELTA)"; done
t_eq "freq verdict" ok "$(kv_get "$se" FREQ_VERDICT)"
sb1="$T/samp1"; mk_samples "$sb1" 1
t_die "sample_stop 1 row dies" stop_with_fake_sampler "$sb1"

# --- interrupt / softirq classification (/proc layout, CPUs 0,2 of 0..3) ---
WORKLOAD_CPUS="0,2"
printf '%s\n' '           CPU0       CPU1       CPU2       CPU3' \
  '  0:         10          1         20          1  IR-IO-APIC    2-edge      timer' \
  ' 42:        100          1        200          1  IR-PCI-MSI  eth0' \
  'NMI:          5          1          6          1   Non-maskable interrupts' \
  'LOC:       1000          1       2000          1   Local timer interrupts' \
  'PMI:          5          1          6          1   Performance monitoring interrupts' \
  'RES:          7          1          8          1   Rescheduling interrupts' \
  'CAL:          1          1          2          1   Function call interrupts' \
  'TLB:          3          1          4          1   TLB shootdowns' \
  'ERR:          0' 'MIS:          0' \
  'DFR:          9          1          9          1   Deferred Error APIC interrupts' > "$T/interrupts"
t_eq "irq split" "3395 330 3000 25 11 11 18" "$(_sample_irq "$T/interrupts")"
printf '%s\n' '                    CPU0       CPU1       CPU2       CPU3' \
  '          HI:          0          0          0          0' \
  '      NET_TX:          3          9          4          9' \
  '      NET_RX:        100          9        200          9' > "$T/softirqs"
t_eq "softirq net" "300 7" "$(_sample_softirq "$T/softirqs")"
grep -v NET_TX "$T/softirqs" > "$T/softirqs2"
t_die "softirq missing NET_TX" _sample_softirq "$T/softirqs2"
WORKLOAD_CPUS="0,5"
t_die "irq offline cpu" _sample_irq "$T/interrupts"

# --- perf mech_stats loss accounting (perf stubbed) ---
source "$LAPTOP_ROOT/nginx-wrk2/perf/scripts/mech.sh"
mb="$T/mech"; mkdir -p "$mb"; : > "$mb/mech.meta"
printf '%s\n' 'Aggregated stats:' '               TOTAL events:     1000' \
  '              SAMPLE events:      900' 'cpu/cycles/P stats:' '              SAMPLE events:      900' > "$mb/perf_report_stats.txt"
printf '%s\n' '' ' Summary of events:' '' ' perf (11), 24 events, 0.0%' '' ' nginx worker (12), 1000 events, 50.0%' \
  '   writev   10   0' ' wrk:2 (13), 76 events, 2.0%' 'LOST 5 events!' > "$mb/perf_trace.out"
mech_stats "$mb"
t_eq "events = samples + trace" 2000 "$(kv_get "$mb/mech.stats" MECH_EVENTS)"
t_eq "trace events" 1100 "$(kv_get "$mb/mech.stats" MECH_TRACE_EVENTS)"
t_eq "lost = trace lost" 5 "$(kv_get "$mb/mech.stats" MECH_LOST)"
t_eq "drop rate" 0.002494 "$(kv_get "$mb/mech.stats" MECH_DROP_RATE)"
printf '%s\n' '              LOST events:        2' >> "$mb/perf_report_stats.txt"
sed -i '1a\               LOST events:        2' "$mb/perf_report_stats.txt"
t_die "loss records without perf.data" mech_stats "$mb"
: > "$mb/perf.data"
perf() {  # stub: --stats rewrites the saved file; -D prints two loss records
  case $1 in
    report) if [[ $2 == --stats ]]; then printf '%s\n' 'Aggregated stats:' '              SAMPLE events:      900' '                LOST events:        2'
            else printf '%s\n' '0x10 [0x30]: event: 2' '0x10 [0x30]: PERF_RECORD_LOST: id:5: lost:4000' 'x' '0x40 [0x30]: PERF_RECORD_LOST: id:5: lost:95' '                LOST events:        2'; fi ;;
  esac
}
zstd() { :; }
mech_stats "$mb"
t_eq "record lost samples summed" 4095 "$(kv_get "$mb/mech.stats" MECH_REC_LOST)"
t_eq "lost total" 4100 "$(kv_get "$mb/mech.stats" MECH_LOST)"
t_eq "loss records" 2 "$(kv_get "$mb/mech.stats" MECH_REC_LOSS_RECORDS)"
perf() { case $1 in report) if [[ $2 == --stats ]]; then printf '%s\n' '              SAMPLE events:      900' '                LOST events:        3'
         else printf '%s\n' 'PERF_RECORD_LOST: id:5: lost:4000'; fi ;; esac; }
t_die "record count mismatch dies" mech_stats "$mb"
unset -f perf zstd

# --- collect end to end on a fake results dir ---
RD="$T/results"; mkdir -p "$RD/raw"
LADDER="1:5000"
mk_bundle() {  # mk_bundle ROLE — every key of every column, in the file collect reads it from
  local role=$1 id b col name src key val traced=0
  [[ $role == B* ]] && traced=1
  id=$(run_id nginx perf narrow 1 1 "$role"); b="$RD/raw/$id"; mkdir -p "$b/samples"
  for col in "${CSV_COLUMNS[@]}"; do
    IFS=: read -r name src key <<<"$col"
    if [[ $src == mech && $traced == 0 ]]; then continue; fi
    case $key in
      RUN_ID) val=$id ;; ROLE) val=$role ;; TRACED) val=$traced ;;
      *) val="v_$key" ;;
    esac
    kv_put "$b/$(_col_file "$src")" "$key" "$val"
  done
  kv_put "$b/run_meta.env" RUN_SCHEMA "$SCHEMA_VERSION"
  touch "$b/DONE"
}
for r in W1 A1 B1 A2; do mk_bundle "$r"; done
vf="$RD/raw/$(run_id nginx perf narrow 1 1 X)"; vf="${vf%_try1_X}_try1.verdict"
kv_put "$vf" VERDICT ok
collect nginx perf "$RD" >/dev/null 2>&1
csv="$RD/nginx_perf.csv"
t_eq "csv exists" yes "$([[ -f $csv ]] && echo yes || echo no)"
t_eq "csv lines (header + 3)" 4 "$(wc -l < "$csv" | tr -d ' ')"
t_eq "csv header start" '"run_id","platform","workload","mechanism"' "$(head -1 "$csv" | cut -d, -f1-4)"
t_eq "csv header cols" "${#CSV_COLUMNS[@]}" "$(head -1 "$csv" | awk -F'","' '{print NF}')"
t_eq "no warm-up row" 0 "$(grep -c '_W1' "$csv")"
t_eq "untraced mech NA" 4 "$(grep '_A1' "$csv" | grep -o '"NA"' | wc -l | tr -d ' ')"
t_eq "irq split present" 1 "$(grep '_A1' "$csv" | grep -c v_IRQ_DEV_DELTA)"
t_eq "power source present" 1 "$(grep '_A1' "$csv" | grep -c v_POWER_SOURCE)"
ab2="$RD/raw/$(run_id nginx perf narrow 1 1 A2)"
for k in $LATE_KEYS; do sed -i "/^$k=/d" "$ab2/samples/summary.env" "$ab2/power.env"; done
sed -i '/^RUN_SCHEMA=/d' "$ab2/run_meta.env"
collect nginx perf "$RD" >/dev/null 2>&1
t_eq "pre-2.0 bundle: 8 irq + power + 4 mech NA" 13 "$(grep '_A2' "$csv" | grep -o '"NA"' | wc -l | tr -d ' ')"
sed -i '/^IRQ_PMI_DELTA=/d' "$RD/raw/$(run_id nginx perf narrow 1 1 A1)/samples/summary.env"
t_die "partial split dies" collect nginx perf "$RD"
kv_put "$RD/raw/$(run_id nginx perf narrow 1 1 A1)/samples/summary.env" IRQ_PMI_DELTA v
sed -i '/^P99_MS=/d' "$RD/raw/$(run_id nginx perf narrow 1 1 B1)/wl.env"
t_die "collect dies on missing key" collect nginx perf "$RD"

# --- collect in capacity mode: drift brackets kept, verdict column, rates in schema ---
(
  RD="$T/cap"; mkdir -p "$RD/raw"; CAPACITY=1 CAPACITY_RATES=40000,44000
  for r in A1 B1 A2; do mk_bundle "$r"; done                       # ids "L_cap_…": RD is read by mk_bundle
  vf="$RD/raw/$(run_id nginx perf narrow 1 1 X)"; kv_put "${vf%_try1_X}_try1.verdict" VERDICT drift
  collect nginx perf "$RD" >/dev/null 2>&1
  c="$RD/nginx_perf.csv"
  echo "rows $(($(wc -l < "$c") - 1))"
  echo "last $(head -1 "$c" | awk -F, '{print $NF}')"
  echo "verdict $(grep -c '"drift"$' "$c")"
  echo "ids $(grep -c '^"L_cap_' "$c")"
  echo "rates $(grep -c '"capacity_rates": "40000,44000",' "$RD/schema.json")"
  CAPACITY=0; rm -f "$c" "$RD/schema.json"; collect nginx perf "$RD" >/dev/null 2>&1
  echo "matrix skips drift $(($(wc -l < "$c") - 1))"
) > "$T/cap.out" 2>&1
t_eq "capacity: drift rows kept" "rows 3" "$(sed -n 1p "$T/cap.out")"
t_eq "capacity: verdict column last" 'last "bracket_verdict"' "$(sed -n 2p "$T/cap.out")"
t_eq "capacity: verdict value" "verdict 3" "$(sed -n 3p "$T/cap.out")"
t_eq "capacity: run ids" "ids 3" "$(sed -n 4p "$T/cap.out")"
t_eq "capacity: rates in schema" "rates 1" "$(sed -n 5p "$T/cap.out")"
t_eq "matrix mode still skips drift" "matrix skips drift 0" "$(sed -n 6p "$T/cap.out")"

# --- schema.json: finished matrices must re-freeze byte-identical; collector adds its constants ---
( source "$LAPTOP_ROOT/common/config.env"   # earlier tests change WORKLOAD_CPUS
  LADDER="1:5000 2:10000 3:20000 4:40000"
  for m in perf ebpf; do
    mkdir -p "$T/sch_$m"; _schema_freeze "$T/sch_$m" "$m" >/dev/null 2>&1
    cmp -s "$T/sch_$m/schema.json" "$LAPTOP_ROOT/nginx-wrk2/$m/results/schema.json" && echo ok || echo "bad $m: $(diff "$T/sch_$m/schema.json" "$LAPTOP_ROOT/nginx-wrk2/$m/results/schema.json" | grep "^[<>]" | cut -c1-120 | tr "
" " ")"
  done
  source "$LAPTOP_ROOT/common/mech/collector.env"
  mkdir -p "$T/sch_c"; _schema_freeze "$T/sch_c" collector >/dev/null 2>&1
  grep -q '"otelcol_version": "0.161.0"' "$T/sch_c/schema.json" && grep -q '"collector_scrape_interval_wide_s": 1,' "$T/sch_c/schema.json" && echo ok || echo "bad collector"
) > "$T/sch.out"
while read -r r; do [[ $r == ok ]] && ok || bad "schema: $r"; done < "$T/sch.out"

# --- provenance.sh ---
source "$LAPTOP_ROOT/common/provenance.sh"
( EBPF_PYTHON=/nonexistent OTELCOL_BIN=/nonexistent WRK2_BIN=/nonexistent; provenance_write "$T/prov" perf ) >/dev/null 2>&1
pf=$(ls "$T"/prov/provenance/*_perf.env 2>/dev/null | head -1)
t_eq "provenance file" yes "$([[ -n $pf ]] && echo yes || echo no)"
t_eq "provenance commit" 40 "$(kv_get "$pf" HARNESS_COMMIT | tr -d '\n' | wc -c | tr -d ' ')"
t_eq "provenance missing tool NA" NA "$(kv_get "$pf" OTELCOL_VERSION)"

# --- power.sh (fake power_supply tree; host/probe stubbed) ---
source "$LAPTOP_ROOT/common/power.sh"
POWER_SUPPLY_DIR="$T/ps"; POWER_STATE_FILE="$T/power_last"
mkdir -p "$POWER_SUPPLY_DIR/ACAD" "$POWER_SUPPLY_DIR/BAT1"
echo Mains > "$POWER_SUPPLY_DIR/ACAD/type"; echo 1 > "$POWER_SUPPLY_DIR/ACAD/online"
echo Battery > "$POWER_SUPPLY_DIR/BAT1/type"; echo 80 > "$POWER_SUPPLY_DIR/BAT1/capacity"
t_eq "ac online" 1 "$(ac_online)"
t_eq "battery pct" 80 "$(battery_pct)"
REASSERTS=0
host_reassert() { REASSERTS=$((REASSERTS+1)); echo r >> "$T/reasserts"; }
power_probe() { printf '%s 2890000 2910000' "${PROBE_VERDICT:-ok}"; }
pb2="$T/pw1"; mkdir -p "$pb2"
power_gate "$pb2" 2>/dev/null
t_eq "gate on AC" ac "$(kv_get "$pb2/power.env" POWER_SOURCE_START)"
t_eq "no probe on AC" no "$(kv_has "$pb2/power.env" PROBE_BATTERY && echo yes || echo no)"
echo 0 > "$POWER_SUPPLY_DIR/ACAD/online"
t_eq "ac offline" 0 "$(ac_online)"
power_end "$pb2" 2>/dev/null
t_eq "source changed mid-run -> mixed" mixed "$(kv_get "$pb2/power.env" POWER_SOURCE)"
pb3="$T/pw2"; mkdir -p "$pb3"; : > "$T/reasserts"
power_gate "$pb3" 2>/dev/null
t_eq "battery ok -> runs on battery" battery "$(kv_get "$pb3/power.env" POWER_SOURCE_START)"
t_eq "battery probe recorded" ok "$(kv_get "$pb3/power.env" PROBE_BATTERY)"
t_eq "reassert on battery" 1 "$(wc -l < "$T/reasserts" | tr -d ' ')"
power_end "$pb3" 2>/dev/null
t_eq "battery whole run" battery "$(kv_get "$pb3/power.env" POWER_SOURCE)"
pb4="$T/pw3"; mkdir -p "$pb4"
POWER_WAIT_S=0 PROBE_VERDICT=out_of_band t_die "probe fails, no AC -> dies" power_gate "$pb4"
echo 20 > "$POWER_SUPPLY_DIR/BAT1/capacity"
POWER_WAIT_S=0 t_die "low battery, no AC -> dies" power_gate "$pb4"
sleep() { echo 1 > "$POWER_SUPPLY_DIR/ACAD/online"; }   # AC returns during the wait
pb5="$T/pw4"; mkdir -p "$pb5"; : > "$T/reasserts"
power_gate "$pb5" 2>/dev/null
t_eq "low battery waits, AC back -> ac" ac "$(kv_get "$pb5/power.env" POWER_SOURCE_START)"
t_eq "probe re-run on AC" ok "$(kv_get "$pb5/power.env" PROBE_AC)"
unset -f sleep
pb6="$T/pw5"; mkdir -p "$pb6"; : > "$T/reasserts"; echo battery > "$POWER_STATE_FILE"
power_gate "$pb6" 2>/dev/null
t_eq "AC back between runs -> reassert" 1 "$(wc -l < "$T/reasserts" | tr -d ' ')"
rm -rf "$POWER_SUPPLY_DIR/ACAD"
t_eq "no Mains supply" 2 "$(ac_online)"

# --- eBPF mech_stats ---
source "$LAPTOP_ROOT/nginx-wrk2/ebpf/scripts/mech.sh"
eb="$T/ebpf"; mkdir -p "$eb"; : > "$eb/mech.meta"
mk_ebpf_stats() {  # mk_ebpf_stats RECEIVED LOST SUBMITTED FAILED EXIT
  : > "$eb/ebpf_stats.env"
  for kv in EBPF_LIBRARY=bcc EBPF_SCOPE=wide EBPF_FILTER_ENTRIES=4 EBPF_PERF_BUFFER_PAGES=512 \
            "EBPF_EVENTS_RECEIVED=$1" "EBPF_EVENTS_LOST=$2" "EBPF_KERNEL_SUBMITTED=$3" \
            "EBPF_KERNEL_SUBMIT_FAILED=$4" EBPF_KERNEL_FILTERED=500 EBPF_KERNEL_SECONDARY=1000 \
            EBPF_STOP=signal "EBPF_EXIT=$5"; do kv_put "$eb/ebpf_stats.env" "${kv%%=*}" "${kv#*=}"; done
}
mk_ebpf_stats 900 100 1000 100 ok
mech_stats "$eb"
t_eq "ebpf events" 900 "$(kv_get "$eb/mech.stats" MECH_EVENTS)"
t_eq "ebpf lost" 100 "$(kv_get "$eb/mech.stats" MECH_LOST)"
t_eq "ebpf drop rate" 0.100000 "$(kv_get "$eb/mech.stats" MECH_DROP_RATE)"
t_eq "ebpf unaccounted 0" 0 "$(kv_get "$eb/mech.stats" EBPF_UNACCOUNTED)"
t_eq "ebpf filtered ratio" 0.5000 "$(kv_get "$eb/mech.stats" EBPF_FILTERED_PER_SUBMIT)"
t_eq "ebpf notes" "ebpf_lost=100;" "$(kv_get "$eb/mech.stats" MECH_NOTES)"
t_ok "ebpf sanity" mech_sanity "$eb"
mk_ebpf_stats 990 0 1000 0 ok; mech_stats "$eb"
t_eq "ebpf unaccounted noted" "unaccounted=10;" "$(kv_get "$eb/mech.stats" MECH_NOTES)"
# kernel submit failures the userspace callback missed count as lost (fio check 20261109-224616)
mk_ebpf_stats 415585 0 415587 2 ok; mech_stats "$eb"
t_eq "ebpf kernel-only loss counted" 2 "$(kv_get "$eb/mech.stats" MECH_LOST)"
t_eq "ebpf kernel-only drop rate" 0.000005 "$(kv_get "$eb/mech.stats" MECH_DROP_RATE)"
t_eq "ebpf user lost kept raw" 0 "$(kv_get "$eb/ebpf_stats.env" EBPF_EVENTS_LOST)"
t_eq "ebpf kernel-only unaccounted" 2 "$(kv_get "$eb/mech.stats" EBPF_UNACCOUNTED)"
t_eq "ebpf kernel-only notes" "ebpf_lost=2;submit_failed=2;unaccounted=2;" "$(kv_get "$eb/mech.stats" MECH_NOTES)"
# the larger count wins when userspace saw more
mk_ebpf_stats 900 100 1000 50 ok; mech_stats "$eb"
t_eq "ebpf user loss larger wins" 100 "$(kv_get "$eb/mech.stats" MECH_LOST)"
t_eq "ebpf user loss larger notes" "ebpf_lost=100;submit_failed=50;" "$(kv_get "$eb/mech.stats" MECH_NOTES)"
mk_ebpf_stats 0 0 0 0 ok; mech_stats "$eb"
t_die "ebpf saw nothing dies" mech_sanity "$eb"
mk_ebpf_stats 900 0 900 0 stopped_max_window
t_die "ebpf unclean stop dies" mech_stats "$eb"
rm -f "$eb/ebpf_stats.env"
t_die "ebpf no stats dies" mech_stats "$eb"

# --- bcc_tracer.py pure helpers (no bcc needed) ---
PY=""
for c in python3 python; do "$c" -c "import sys" >/dev/null 2>&1 && { PY=$c; break; }; done
if [[ -n $PY ]]; then
  t_eq "tracer helpers" ok "$("$PY" -I -c '
import sys; sys.path.insert(0, sys.argv[1]); import bcc_tracer as t
assert t.parse_id_list("1, 2,3", "x") == [1, 2, 3]
for bad in ("", "1,a"):
    try: t.parse_id_list(bad, "x"); raise AssertionError(bad)
    except SystemExit: pass
t.check_buffer_pages(512)
try: t.check_buffer_pages(500); raise AssertionError("500")
except SystemExit: pass
try: t.check_cpus([0, 1024]); raise AssertionError("1024")
except SystemExit: pass
assert t.kv_lines([("A", 1), ("B", "x'"'"'y")]) == "A='"'"'1'"'"'\nB='"'"'xy'"'"'\n"
a = t.parse_args(["--scope", "wide", "--src", "p.c", "--stats", "s", "--ready", "r", "--buffer-pages", "512", "--max-window", "9"])
assert a.max_window == 9 and a.scope == "wide" and a.src == "p.c"
import contextlib, io  # argparse prints its usage to stderr; the harness captures 2>&1
try:
    with contextlib.redirect_stderr(io.StringIO()): t.parse_args(["--scope", "wide", "--stats", "s", "--ready", "r", "--buffer-pages", "512", "--max-window", "9"])
    raise AssertionError("no --src")
except SystemExit: pass
assert t.parse_dev_list("259:0") == [259 << 20]
assert t.parse_dev_list("259:1, 8:0") == [(259 << 20) | 1, 8 << 20]
for bad in ("", "259", "a:b", "4096:0", "8:1048576"):
    try: t.parse_dev_list(bad); raise AssertionError(bad)
    except SystemExit: pass
for argv in (["--pids", "1", "--devs", "8:0"], []):
    try: t.check_narrow_filter(t.parse_args(["--scope", "narrow", "--src", "p.c", "--stats", "s", "--ready", "r", "--buffer-pages", "512", "--max-window", "9"] + argv)); raise AssertionError(argv)
    except SystemExit: pass
t.check_narrow_filter(t.parse_args(["--scope", "narrow", "--src", "p.c", "--stats", "s", "--ready", "r", "--buffer-pages", "512", "--max-window", "9", "--devs", "8:0"]))
print("ok")' "$LAPTOP_ROOT/common/mech" 2>&1)"
fi

# --- progress.sh (pure parts + a full cell with no console) ---
(
  STATE_DIR="$T/pstate" LAPTOP_ROOT="$T/proot"; mkdir -p "$LAPTOP_ROOT"
  WARMUP_REPS=1 MEASURED_REPS=6 QUIESCED=0 STATUS_HOLD_S=0
  source "$HERE/../progress.sh"
  t_eq "fmt_dur min" "4m05s" "$(fmt_dur 245)"
  t_eq "fmt_dur hour" "1h02m" "$(fmt_dur 3720)"
  t_eq "per try" 9 "$P_PER_TRY"
  t_eq "left before start" 72 "$(progress_runs_left 8 0 9 0)"
  t_eq "left mid cell 1" 70 "$(progress_runs_left 8 1 9 2)"
  t_eq "left last cell done" 0 "$(progress_runs_left 8 8 9 9)"
  progress_init 2
  t_eq "no console without quiesce" "" "$P_TTY"
  progress_cell L_nginx_x_narrow_E1
  progress_run B1 2 1; progress_run_done
  t_eq "runs timed" 1 "$P_RUNS"
  grep -q 'run B1 (3/9)' "$PROGRESS_FILE" && ok || bad "status line shows run"
  progress_cell_end L_nginx_x_narrow_E1 1 drift "p99 1%/5%  cpu 6%/5%"
  t_eq "drift restarts try" 0 "$P_IDX"
  progress_cell_end L_nginx_x_narrow_E1 2 ok "p99 1%/5%  cpu 1%/5%"
  t_eq "history" 2 "${#P_HIST[@]}"
  progress_finish 0
  grep -q 'FINISHED 1/2 cells ok' "$PROGRESS_FILE" && ok || bad "finish line"
  P_ON=0; CRASH_ERRFILE="$T/err"; echo "12:00:00 die stage=x: boom (in f)" > "$CRASH_ERRFILE"
  progress_finish 1
  grep -q 'ABORTED: stage=x: boom' "$PROGRESS_FILE" && ok || bad "abort reason: $(cat "$PROGRESS_FILE")"
  echo "$NPASS $NFAIL" > "$T/pcount"
)
read -r NPASS NFAIL < "$T/pcount" 2>/dev/null || bad "progress block aborted (no count file)"

# --- optional workload hooks: absent = no change, present = included ---
(
  sd="$T/hook_schema"; mkdir -p "$sd/a" "$sd/b"
  _schema_freeze "$sd/a" perf
  wl_schema_json() { printf '  "hook_test": 1,\n'; }
  _schema_freeze "$sd/b" perf
  grep -q '"hook_test": 1,' "$sd/b/schema.json" && ok || bad "wl_schema_json line missing"
  [[ $(grep -vc hook_test "$sd/b/schema.json") == $(wc -l < "$sd/a/schema.json" | tr -d ' ') ]] && ok || bad "hook changed other schema lines"
  unset -f wl_schema_json
  # wl_csv_columns absent: the column list is exactly the shared one (nginx)
  _csv_cols
  [[ "${CSV_COLS[*]}" == "${CSV_COLUMNS[*]}" ]] && ok || bad "no wl_csv_columns hook changed the columns"
  # present: its columns follow the shared ones; capacity's bracket_verdict stays last
  wl_csv_columns() { printf '%s\n' 'x_ms:X_MS:ms' 'y_count:Y_COUNT:I/Os'; }
  _csv_cols
  [[ "${CSV_COLS[*]}" == "${CSV_COLUMNS[*]} x_ms:wlcol:X_MS y_count:wlcol:Y_COUNT" ]] && ok || bad "wl_csv_columns order: ${CSV_COLS[*]: -3}"
  CAPACITY=1 _csv_cols
  [[ "${CSV_COLS[*]: -3}" == "x_ms:wlcol:X_MS y_count:wlcol:Y_COUNT bracket_verdict:verdict:VERDICT" ]] && ok || bad "capacity verdict not last"
  CAPACITY=0
  mkdir -p "$sd/c"; _schema_freeze "$sd/c" perf
  grep -qxF '  "workload_column_units": {"x_ms": "ms", "y_count": "I/Os"},' "$sd/c/schema.json" && ok || bad "schema lacks workload_column_units"
  grep -q '"y_count"\]$' "$sd/c/schema.json" && ok || bad "schema columns lack hook columns"
  # malformed declarations die
  wl_csv_columns() { echo 'Bad Name:X:ms'; };   t_die "hook: bad column name" _csv_cols
  wl_csv_columns() { echo 'x_ms:X_MS'; };       t_die "hook: no unit" _csv_cols
  wl_csv_columns() { echo 'p99_ms:P99_MS:ms'; }; t_die "hook: name clashes with a shared column" _csv_cols
  wl_csv_columns() { echo 'x_ms:X_MS:m"s'; };   t_die "hook: quote in unit" _csv_cols
  unset -f wl_csv_columns
  echo "$NPASS $NFAIL" > "$T/hcount"
)
read -r NPASS NFAIL < "$T/hcount" 2>/dev/null || bad "hook block aborted (no count file)"

# --- optional mechanism hooks (mech_csv_columns, mech_window_open/close, BPF_STATS_ENABLED) ---
(
  sd="$T/mech_hook"; mkdir -p "$sd/a" "$sd/b"
  # (b) absent: header and schema are exactly the shared ones
  unset -f mech_csv_columns
  _csv_cols
  [[ "${CSV_COLS[*]}" == "${CSV_COLUMNS[*]}" ]] && ok || bad "no mech_csv_columns hook changed the columns"
  _schema_freeze "$sd/a" perf
  grep -q mechanism_column_units "$sd/a/schema.json" && bad "schema has mech units without the hook" || ok
  # (a) present: columns come after the workload's own; units land in schema.json
  wl_csv_columns() { echo 'x_ms:X_MS:ms'; }
  mech_csv_columns() { printf '%s\n' 'bpf_run_ns:BPF_RUN_NS:ns' 'bpf_run_cnt:BPF_RUN_CNT:runs'; }
  _csv_cols
  [[ "${CSV_COLS[*]: -3}" == "x_ms:wlcol:X_MS bpf_run_ns:mechcol:BPF_RUN_NS bpf_run_cnt:mechcol:BPF_RUN_CNT" ]] && ok || bad "mech_csv_columns order: ${CSV_COLS[*]: -3}"
  _schema_freeze "$sd/b" perf
  grep -qxF '  "mechanism_column_units": {"bpf_run_ns": "ns", "bpf_run_cnt": "runs"},' "$sd/b/schema.json" && ok || bad "schema lacks mechanism_column_units"
  grep -q '"bpf_run_cnt"\]$' "$sd/b/schema.json" && ok || bad "schema columns lack mech columns"
  mech_csv_columns() { echo 'p99_ms:P99_MS:ms'; }; t_die "mech hook: clashes with a shared column" _csv_cols
  mech_csv_columns() { echo 'Bad:X:ns'; };         t_die "mech hook: bad name" _csv_cols
  unset -f mech_csv_columns wl_csv_columns
  t_eq "mechcol reads mech.meta" mech.meta "$(_col_file mechcol)"
  unset -f mech_csv_columns
  echo "$NPASS $NFAIL" > "$T/mcount"
)
read -r NPASS NFAIL < "$T/mcount" 2>/dev/null || bad "mech hook block aborted (no count file)"

(
  # (c) mech_window_open runs before the sampler starts, mech_window_close after it stops
  source "$LAPTOP_ROOT/common/run_one.sh"
  order="$T/win_order"; : > "$order"; rd="$T/win_rd"; mkdir -p "$rd"
  run_id() { echo wtest; }; level_rate() { echo 1000; }; log() { :; }; stage() { :; }
  power_gate() { :; }; cooldown_wait() { :; }; wl_start() { :; }; wl_ramp() { :; }
  wl_measure() { :; }; wl_stop() { :; }; wl_parse() { :; }; power_end() { :; }
  cgroup_usec() { echo 0; }; net_snap() { :; }; net_delta() { echo 0; }; calc() { echo 1; }
  mech_attach() { :; }; mech_detach() { :; }; mech_stats() { :; }; mech_sanity() { :; }
  sample_start() { echo sample_start >> "$order"; }; sample_stop() { echo sample_stop >> "$order"; }
  # run_one reads $b/cgroup_path, which wl_start creates in real runs
  wl_start() { echo /x > "$1/cgroup_path"; }
  run_one nginx perf narrow 1 1 A1 "$rd" >/dev/null 2>&1; r1=$?
  t_eq "run_one without hooks: no hook output" "sample_start sample_stop" "$(tr '\n' ' ' < "$order" | sed 's/ $//')"
  mech_window_open() { echo window_open >> "$order"; }; mech_window_close() { echo window_close >> "$order"; }
  : > "$order"; rm -rf "$rd/raw"
  run_one nginx perf narrow 1 1 A1 "$rd" >/dev/null 2>&1
  t_eq "window hooks bracket the sampler" "window_open sample_start sample_stop window_close" "$(tr '\n' ' ' < "$order" | sed 's/ $//')"
  echo "$NPASS $NFAIL" > "$T/wcount"
)
read -r NPASS NFAIL < "$T/wcount" 2>/dev/null || bad "window hook block aborted (no count file)"

(
  # (d) BPF_STATS_ENABLED: default 0, 1 when set; written through sysw
  source "$LAPTOP_ROOT/common/host.sh"
  sysw() { echo "$1=$2" >> "$T/sysw.log"; }
  : > "$T/sysw.log"; unset BPF_STATS_ENABLED; host_set_bpf_stats
  t_eq "bpf_stats default" "/proc/sys/kernel/bpf_stats_enabled=0" "$(cat "$T/sysw.log")"
  : > "$T/sysw.log"; BPF_STATS_ENABLED=1 host_set_bpf_stats
  t_eq "bpf_stats enabled" "/proc/sys/kernel/bpf_stats_enabled=1" "$(cat "$T/sysw.log")"
  echo "$NPASS $NFAIL" > "$T/bcount"
)
read -r NPASS NFAIL < "$T/bcount" 2>/dev/null || bad "bpf_stats block aborted (no count file)"

(
  # abort inside the window still closes it (RUN_WINDOW); a failing hook aborts
  source "$LAPTOP_ROOT/common/run_one.sh"
  order="$T/abort_order"; : > "$order"; rd="$T/abort_rd"; mkdir -p "$rd"
  run_id() { echo atest; }; level_rate() { echo 1000; }; log() { :; }; stage() { :; }
  power_gate() { :; }; cooldown_wait() { :; }; wl_ramp() { :; }; wl_stop() { :; }
  cgroup_usec() { echo 0; }; net_snap() { :; }
  wl_start() { echo /x > "$1/cgroup_path"; }
  sample_start() { :; }; sample_stop() { echo sample_stop >> "$order"; }
  mech_window_open() { echo window_open >> "$order"; }; mech_window_close() { echo window_close >> "$order"; }
  wl_measure() { exit 3; }
  ( trap run_abort_cleanup EXIT; run_one nginx perf narrow 1 1 A1 "$rd" >/dev/null 2>&1 )
  t_eq "abort in window: close hook still runs" "window_open sample_stop window_close" "$(tr '\n' ' ' < "$order" | sed 's/ $//')"
  # a failing open hook aborts even when run_one is called under `if`
  : > "$order"; rm -rf "$rd/raw"
  mech_window_open() { return 1; }; wl_measure() { echo measured >> "$order"; }
  if ( run_one nginx perf narrow 1 1 A1 "$rd" >/dev/null 2>&1 ); then bad "failing mech_window_open did not abort"; else ok; fi
  t_eq "failing open hook: window never measured" "" "$(cat "$order")"
  echo "$NPASS $NFAIL" > "$T/acount"
)
read -r NPASS NFAIL < "$T/acount" 2>/dev/null || bad "abort hook block aborted (no count file)"

(
  # mechcol on untraced runs: read from mech.meta when the key is there, else NA
  RD="$T/mc"; mkdir -p "$RD/raw"
  mech_csv_columns() { echo 'bpf_stats_on:BPF_STATS_ENABLED:flag'; }
  for r in A1 B1 A2; do mk_bundle "$r"; done
  kv_put "$RD/raw/$(run_id nginx perf narrow 1 1 A1)/mech.meta" BPF_STATS_ENABLED 1
  kv_put "$RD/raw/$(run_id nginx perf narrow 1 1 B1)/mech.meta" BPF_STATS_ENABLED 1
  vf="$RD/raw/$(run_id nginx perf narrow 1 1 X)"; vf="${vf%_try1_X}_try1.verdict"; kv_put "$vf" VERDICT ok
  collect nginx perf "$RD" >/dev/null 2>&1
  t_eq "untraced with key: 1" '"1"' "$(grep '_A1' "$RD/nginx_perf.csv" | awk -F, '{print $NF}')"
  t_eq "untraced without key: NA" '"NA"' "$(grep '_A2' "$RD/nginx_perf.csv" | awk -F, '{print $NF}')"
  t_eq "traced with key: 1" '"1"' "$(grep '_B1' "$RD/nginx_perf.csv" | awk -F, '{print $NF}')"
  kv_put "$RD/raw/$(run_id nginx perf narrow 1 1 A2)/mech.meta" BPF_STATS_ENABLED x
  t_die "untraced non-numeric dies" collect nginx perf "$RD"
  rm -f "$RD/raw/$(run_id nginx perf narrow 1 1 A2)/mech.meta"
  : > "$RD/raw/$(run_id nginx perf narrow 1 1 B1)/mech.meta"
  t_die "traced without key dies" collect nginx perf "$RD"
  echo "$NPASS $NFAIL" > "$T/ccount"
)
read -r NPASS NFAIL < "$T/ccount" 2>/dev/null || bad "mechcol collect block aborted (no count file)"

# --- nginx x collector plugin (its own file; runs standalone too) ---
source "$LAPTOP_ROOT/nginx-wrk2/collector/tests/test_mech.sh"

# --- fio workload (own file and counters: it sources fio/workload.sh, whose
# wl_* would replace nginx's in this shell) ---
bash "$LAPTOP_ROOT/fio/tests/test_fio.sh" >/dev/null 2>&1 && ok || bad "fio/tests/test_fio.sh (run it alone for details)"
if [[ -n $PY ]]; then
  "$PY" -I "$LAPTOP_ROOT/fio/tests/test_fio_parse.py" >/dev/null 2>&1 && ok || bad "fio/tests/test_fio_parse.py (run it alone for details)"
fi

# --- perftrace mechanism (own subshell: its mech.sh redefines mech_*; PATH-stubbed perf and taskset) ---
(
  PT="$T/pt"; mkdir -p "$PT/bin" "$PT/b"
  # stubs: taskset logs its arguments, creates the -o file like perf trace does, then idles; perf is only
  # asked for its version
  cat > "$PT/bin/taskset" <<'STUB'
#!/usr/bin/env bash
echo "taskset $*" >> "$PT_LOG"
while (( $# )); do [[ $1 == -o ]] && : > "$2"; shift; done
exec sleep 30
STUB
  printf '#!/usr/bin/env bash\necho "perf $*" >> "$PT_LOG"\necho "perf version 7.0.14"\n' > "$PT/bin/perf"
  chmod +x "$PT/bin/taskset" "$PT/bin/perf"
  export PT_LOG="$PT/log"; : > "$PT_LOG"; export PATH="$PT/bin:$PATH"
  TRACER_CPUS=8,10 WORKLOAD_CPUS=0,2,4,6 PERF_TRACE_MMAP_PAGES=512
  source "$LAPTOP_ROOT/nginx-wrk2/perftrace/scripts/mech.sh"
  t_eq "perftrace MECH_NAME" perftrace "$MECH_NAME"
  nb="$PT/b/n"; mkdir -p "$nb"; : > "$nb/mech.meta"
  t_die "perftrace narrow refused" mech_attach narrow "$nb"
  ( mech_attach narrow "$nb" ) 2>&1 | grep -q "perftrace is wide only" && ok || bad "perftrace narrow message"
  t_eq "narrow starts nothing" 0 "$(wc -l < "$PT_LOG" | tr -d ' ')"
  wb="$PT/b/w"; mkdir -p "$wb"; : > "$wb/mech.meta"
  mech_attach wide "$wb"
  t_eq "wide command, exactly" "taskset -c 8,10 perf trace --summary -m 512 -C 0,2,4,6 -o $wb/perf_trace.out" "$(cat "$PT_LOG")"
  grep -q "perf record" "$PT_LOG" && bad "perftrace ran perf record" || ok
  t_eq "one tracer pid" 1 "$(wc -l < "$wb/pids.tracer" | tr -d ' ')"
  t_eq "scope recorded" wide "$(kv_get "$wb/mech.meta" PERF_CMD_SCOPE)"
  t_eq "no perf.data" no "$([[ -e $wb/perf.data ]] && echo yes || echo no)"
  # readiness: process alive and perf_trace.out present, no perf.data needed
  t_ok "ready: alive + out file" _perftrace_ready "$wb"
  rb="$PT/b/r"; mkdir -p "$rb"; sleep 30 & rp=$!; echo "$rp" > "$rb/pids.tracer"
  t_die "not ready: no perf_trace.out" _perftrace_ready "$rb"
  : > "$rb/perf_trace.out"; t_ok "ready without perf.data" _perftrace_ready "$rb"
  kill -9 "$rp" 2>/dev/null; wait "$rp" 2>/dev/null
  t_die "not ready: process dead" _perftrace_ready "$rb"
  # detach: the stub ignores SIGINT, so the timeout path runs and DETACH_S is recorded
  PERF_DETACH_TIMEOUT_S=1 mech_detach "$wb" 2>/dev/null
  t_eq "detach kill recorded" yes "$(kv_has "$wb/mech.meta" DETACH_KILLED && echo yes || echo no)"
  [[ $(kv_get "$wb/mech.meta" DETACH_S) =~ ^[0-9]+$ ]] && ok || bad "DETACH_S not recorded"
  # stats on the fixture: no perf.data anywhere
  sb="$PT/b/s"; mkdir -p "$sb"; : > "$sb/mech.meta"
  cp "$LAPTOP_ROOT/common/tests/fixtures/perf_trace_summary.txt" "$sb/perf_trace.out"
  mech_stats "$sb"; m="$sb/mech.stats"
  t_eq "events = sum of per-thread events" 10000 "$(kv_get "$m" MECH_EVENTS)"
  t_eq "lost = LOST n events" 7 "$(kv_get "$m" MECH_LOST)"
  t_eq "drop rate" 0.000700 "$(kv_get "$m" MECH_DROP_RATE)"
  t_eq "rec samples 0" 0 "$(kv_get "$m" MECH_REC_SAMPLES)"
  t_eq "rec lost 0" 0 "$(kv_get "$m" MECH_REC_LOST)"
  t_eq "rec loss records 0" 0 "$(kv_get "$m" MECH_REC_LOSS_RECORDS)"
  t_eq "trace events" 10000 "$(kv_get "$m" MECH_TRACE_EVENTS)"
  t_eq "trace lost" 7 "$(kv_get "$m" MECH_TRACE_LOST)"
  t_eq "perftrace_calls = sum of calls column" 9990 "$(kv_get "$sb/mech.meta" PERFTRACE_CALLS)"
  t_eq "exit ok" ok "$(kv_get "$m" MECH_EXIT)"
  t_ok "sanity passes" mech_sanity "$sb"
  t_eq "csv column hook" "perftrace_calls:PERFTRACE_CALLS:count" "$(mech_csv_columns)"
  t_die "stats: no summary file" mech_stats "$PT/b/w"
  : > "$sb/perf_trace.out"; t_die "stats: empty summary" mech_stats "$sb"
  printf ' x (1), 5 events, 1.0%%\n' > "$sb/perf_trace.out"; t_die "stats: events but no calls table" mech_stats "$sb"
  # the same plugin for the other two workloads
  for wl in fio redis-memtier; do
    ( source "$LAPTOP_ROOT/$wl/perftrace/scripts/mech.sh" && [[ $MECH_NAME == perftrace ]] && declare -F mech_csv_columns >/dev/null ) && ok || bad "$wl perftrace mech.sh"
  done
  # run_workload.sh policy: wide only, no --smoke, alone
  t_ok  "policy: perftrace wide alone" perftrace_policy perftrace 0 wide
  t_die "policy: --smoke refused" perftrace_policy perftrace 1 wide
  t_die "policy: narrow refused" perftrace_policy perftrace 0 narrow,wide
  t_die "policy: mixed with perf refused" perftrace_policy perf,perftrace 0 wide
  t_ok  "policy: other mechanisms untouched" perftrace_policy perf,ebpf 1 narrow,wide
  echo "$NPASS $NFAIL" > "$T/ptcount"
)
read -r NPASS NFAIL < "$T/ptcount" 2>/dev/null || bad "perftrace block aborted (no count file)"

# --- bpftrace mechanism (own subshell: its mech.sh redefines mech_*; PATH-stubbed bpftrace, taskset, real setsid) ---
(
  BT="$T/bt"; mkdir -p "$BT/bin" "$BT/b"
  export BT_LOG="$BT/log" BT_DET_LOG="$BT/detlog" BT_FIX="$LAPTOP_ROOT/common/tests/fixtures/bpftrace_version.txt"
  : > "$BT_LOG"; : > "$BT_DET_LOG"
  # taskset stub: log, drop "-c LIST", run the rest. bpftrace stub: --version prints the real v0.25.0 string,
  # --help mentions --dry-run unless BT_DRYRUN=0, a one-line -e / --dry-run program "compiles" only with the
  # accessor style in BT_STYLE (new = args.id, old = args->id, none = neither); a real run writes the ready
  # marker to its -o file and on TERM appends the map dump (BT_DUMP) and exits (BT_IGNORE_TERM=1 ignores TERM).
  cat > "$BT/bin/taskset" <<'STUB'
#!/usr/bin/env bash
echo "taskset $*" >> "$BT_LOG"
shift 2
exec "$@"
STUB
  cat > "$BT/bin/bpftrace" <<'STUB'
#!/usr/bin/env bash
case $1 in
  --version) echo "$*" >> "$BT_DET_LOG"; cat "$BT_FIX"; exit 0 ;;
  --help) echo "$*" >> "$BT_DET_LOG"; [[ ${BT_DRYRUN:-1} == 1 ]] && echo "    --dry-run   terminate execution right after attaching all the probes"; echo usage; exit 0 ;;
  --dry-run|-e)
    echo "$*" >> "$BT_DET_LOG"
    prog=${@: -1}
    case ${BT_STYLE:-new} in new) [[ $prog == *args.id* ]] ;; old) [[ $prog == *args-\>id* ]] ;; *) false ;; esac
    exit $? ;;
esac
out=
while (( $# )); do [[ $1 == -o ]] && out=$2; shift; done
echo "env RB=${BPFTRACE_PERF_RB_PAGES:-unset}" >> "$BT_LOG"
[[ -n ${BT_NOREADY:-} ]] || echo BPFTRACE_READY > "$out"
if [[ ${BT_IGNORE_TERM:-0} == 1 ]]; then trap '' TERM; else trap 'printf "%s\n" "${BT_DUMP:-@n: 1}" >> "$out"; exit 0' TERM; fi
while :; do sleep 0.2; done
STUB
  chmod +x "$BT/bin/taskset" "$BT/bin/bpftrace"
  export PATH="$BT/bin:$PATH"
  TRACER_CPUS=8,10 WORKLOAD_CPUS=0,2,4,6 EBPF_PERF_BUFFER_PAGES=512 EBPF_ATTACH_TIMEOUT_S=10 EBPF_DETACH_TIMEOUT_S=10
  PFO=(); PFF=(); pf_ok() { PFO+=("$*"); }; pf_fail() { PFF+=("$*"); }
  source "$LAPTOP_ROOT/nginx-wrk2/bpftrace/scripts/mech.sh"
  t_eq "bpftrace MECH_NAME" bpftrace "$MECH_NAME"

  # version string and accessor detection (default: the laptop's bpftrace v0.25.0 -> args.id, dry-run compile)
  BPFTRACE_ARGS_ID=""; _bpftrace_detect
  t_eq "version string recorded verbatim" "bpftrace v0.25.0" "$BPFTRACE_VERSION"
  t_eq "v0.25.0 uses args.id" "args.id" "$BPFTRACE_ARGS_ID"
  grep -q -- "^--dry-run -e " "$BT_DET_LOG" && ok || bad "detection did not use --dry-run"
  BPFTRACE_ARGS_ID=""; BT_STYLE=old _bpftrace_detect
  t_eq "old bpftrace falls back to args->id" 'args->id' "$BPFTRACE_ARGS_ID"
  BPFTRACE_ARGS_ID=""; : > "$BT_DET_LOG"; BT_DRYRUN=0 _bpftrace_detect
  grep -q -- "^-e " "$BT_DET_LOG" && ! grep -q -- "^--dry-run" "$BT_DET_LOG" && ok || bad "no --dry-run in help: should compile with plain -e"
  BPFTRACE_ARGS_ID=""; BT_STYLE=none t_die "neither accessor compiles" _bpftrace_detect
  PFO=(); PFF=(); BPFTRACE_ARGS_ID=""; BT_STYLE=none mech_preflight
  [[ ${PFF[*]:-} == *"neither args.id nor args->id"* ]] && ok || bad "preflight does not fail clearly when neither compiles: ${PFF[*]:-}"
  PFO=(); PFF=(); BPFTRACE_ARGS_ID=""; mech_preflight
  [[ ${PFO[*]:-} == *"bpftrace v0.25.0, program accessor args.id"* ]] && ok || bad "preflight ok line: ${PFO[*]:-}"

  # CPU predicate
  t_eq "cpu predicate list" "cpu == 0 || cpu == 2 || cpu == 4 || cpu == 6" "$(_bpftrace_cpu_pred 0,2,4,6)"
  t_eq "cpu predicate range" "cpu == 4 || cpu == 5 || cpu == 6 || cpu == 9" "$(_bpftrace_cpu_pred 4-6,9)"
  t_die "cpu predicate junk" _bpftrace_cpu_pred "0,x"

  # narrow dies and starts nothing
  nb="$BT/b/n"; mkdir -p "$nb"; : > "$nb/mech.meta"
  t_die "bpftrace narrow refused" mech_attach narrow "$nb"
  ( mech_attach narrow "$nb" ) 2>&1 | grep -q "bpftrace is wide only" && ok || bad "bpftrace narrow message"
  t_eq "narrow starts nothing" 0 "$(wc -l < "$BT_LOG" | tr -d ' ')"

  # wide attach: exact command, generated script, meta
  BPFTRACE_ARGS_ID=""; : > "$BT_LOG"
  wb="$BT/b/w"; mkdir -p "$wb"; : > "$wb/mech.meta"
  mech_attach wide "$wb"
  t_eq "wide command, exactly" "taskset -c 8,10 bpftrace -q -o $wb/bpftrace_out.txt $wb/bpftrace_wide.bt
env RB=512" "$(cat "$BT_LOG")"
  grep -q "cpu == 0 || cpu == 2 || cpu == 4 || cpu == 6" "$wb/bpftrace_wide.bt" && ok || bad "script lacks the CPU filter"
  grep -q "__" "$wb/bpftrace_wide.bt" && bad "script has unfilled placeholders" || ok
  grep -q 'args->id' "$wb/bpftrace_wide.bt" && bad "args.id run used args->id" || ok
  grep -q 'tracepoint:raw_syscalls:sys_exit' "$wb/bpftrace_wide.bt" && ok || bad "script lacks sys_exit"
  [[ $(kv_get "$wb/mech.meta" ATTACH_S) =~ ^[0-9]+\.[0-9]+$ ]] && ok || bad "ATTACH_S not recorded"
  t_eq "version in mech.meta" "bpftrace v0.25.0" "$(kv_get "$wb/mech.meta" BPFTRACE_VERSION)"
  t_eq "accessor in mech.meta" "args.id" "$(kv_get "$wb/mech.meta" BPFTRACE_ARGS_ID)"
  t_eq "scope in mech.meta" wide "$(kv_get "$wb/mech.meta" BPFTRACE_SCOPE)"
  t_eq "one tracer pid" 1 "$(wc -l < "$wb/pids.tracer" | tr -d ' ')"
  wp=$(head -1 "$wb/pids.tracer")
  [[ $(ps -o pgid= -p "$wp" | tr -d ' ') == "$wp" ]] && ok || bad "tracer is not its own process-group leader (setsid)"
  kill -KILL -- "-$wp" 2>/dev/null
  # old accessor in the generated script
  BPFTRACE_ARGS_ID=""; ob="$BT/b/o"; mkdir -p "$ob"; : > "$ob/mech.meta"
  BT_STYLE=old mech_attach wide "$ob"
  grep -q 'args->id' "$ob/bpftrace_wide.bt" && ! grep -q 'args\.id' "$ob/bpftrace_wide.bt" && ok || bad "old-style script wrong"
  kill -KILL -- "-$(head -1 "$ob/pids.tracer")" 2>/dev/null
  # never ready: attach dies (stub idles but writes no marker)
  BPFTRACE_ARGS_ID=""; nr="$BT/b/nr"; mkdir -p "$nr"; : > "$nr/mech.meta"
  ( BT_NOREADY=1 EBPF_ATTACH_TIMEOUT_S=1 mech_attach wide "$nr" ) 2>&1 | grep -q "did not attach" && ok || bad "no-ready message"
  [[ -f $nr/pids.tracer ]] && kill -KILL -- "-$(head -1 "$nr/pids.tracer")" 2>/dev/null

  t_eq "ready by marker in attach" marker "$(kv_get "$wb/mech.meta" BPFTRACE_READY_BY)"
  # readiness branches, direct: bpf fds (>= 2), first event, marker
  rd="$BT/b/rd"; mkdir -p "$rd"; sleep 30 & rsp=$!; echo "$rsp" > "$rd/pids.tracer"
  t_die "not ready: nothing yet" _bpftrace_ready "$rd"
  fp="$BT/proc/$rsp/fd"; mkdir -p "$fp"; ln -s anon_inode:bpf-prog "$fp/5"; ln -s /dev/null "$fp/6"
  BPFTRACE_PROC_ROOT="$BT/proc" t_die "not ready: only one bpf-prog fd" _bpftrace_ready "$rd"
  ln -s anon_inode:bpf-prog "$fp/7"
  ( BPFTRACE_PROC_ROOT="$BT/proc" _bpftrace_ready "$rd" && [[ $BPFTRACE_READY_BY == bpf-fds ]] ) && ok || bad "bpf-fds readiness"
  kill "$rsp" 2>/dev/null; wait "$rsp" 2>/dev/null
  BPFTRACE_PROC_ROOT="$BT/proc" t_die "not ready: fds of a dead process" _bpftrace_ready "$rd"
  echo "1 2 3 4" > "$rd/bpftrace_out.txt"
  ( _bpftrace_ready "$rd" && [[ $BPFTRACE_READY_BY == event ]] ) && ok || bad "event readiness"
  echo BPFTRACE_READY > "$rd/bpftrace_out.txt"
  ( _bpftrace_ready "$rd" && [[ $BPFTRACE_READY_BY == marker ]] ) && ok || bad "marker readiness"

  # detach, normal: SIGTERM, bpftrace dumps its maps and exits, group gone before return
  db="$BT/b/d"; mkdir -p "$db"; : > "$db/mech.meta"; BPFTRACE_ARGS_ID=""
  BT_DUMP="@n: 42" mech_attach wide "$db"; dp=$(head -1 "$db/pids.tracer")
  mech_detach "$db"
  kill -0 -- "-$dp" 2>/dev/null && bad "group alive after detach" || ok
  grep -q '^@n: 42$' "$db/bpftrace_out.txt" && ok || bad "TERM did not reach bpftrace (no map dump)"
  kv_has "$db/mech.meta" DETACH_KILLED && bad "normal detach marked killed" || ok
  [[ $(kv_get "$db/mech.meta" DETACH_S) =~ ^[0-9]+\.[0-9]+$ ]] && ok || bad "DETACH_S not recorded"
  [[ -f $db/pids.tracer ]] && bad "pids.tracer left" || ok
  # detach, TERM ignored: KILL after EBPF_DETACH_TIMEOUT_S, group gone
  kb="$BT/b/k"; mkdir -p "$kb"; : > "$kb/mech.meta"; BPFTRACE_ARGS_ID=""
  BT_IGNORE_TERM=1 mech_attach wide "$kb"; kp=$(head -1 "$kb/pids.tracer")
  EBPF_DETACH_TIMEOUT_S=1 mech_detach "$kb" 2>/dev/null
  kill -0 -- "-$kp" 2>/dev/null && bad "group alive after KILL path" || ok
  kv_has "$kb/mech.meta" DETACH_KILLED && ok || bad "KILL path not recorded"

  # stats: 5 event lines, @n 8, stderr Lost 2 + Lost 1 -> events 5, gap 3, stderr 3, lost 3 (the larger); file deleted after the count
  sb="$BT/b/s"; mkdir -p "$sb"; : > "$sb/mech.meta"
  { echo BPFTRACE_READY
    for i in 1 2 3 4 5; do echo "$((1000+i)) 77 $((i%4*2)) $i"; done
    echo "@n: 8"; echo "@sc[0]: 5"; echo "@sec: 5"; } > "$sb/bpftrace_out.txt"
  printf 'WARNING: Lost 2 events\nWARNING: Lost 1 events\n' > "$sb/bpftrace.err"
  sz=$(stat -c %s "$sb/bpftrace_out.txt")
  mech_stats "$sb"; m="$sb/mech.stats"
  t_eq "events = event lines" 5 "$(kv_get "$m" MECH_EVENTS)"
  t_eq "lost = larger of stderr and gap" 3 "$(kv_get "$m" MECH_LOST)"
  t_eq "lost stderr kept apart" 3 "$(kv_get "$sb/mech.meta" BPFTRACE_LOST_STDERR)"
  t_eq "lost gap kept apart" 3 "$(kv_get "$sb/mech.meta" BPFTRACE_LOST_GAP)"
  t_eq "@n recorded" 8 "$(kv_get "$sb/mech.meta" BPFTRACE_N)"
  t_eq "output size recorded" "$sz" "$(kv_get "$sb/mech.meta" BPFTRACE_OUT_BYTES)"
  t_eq "drop rate" 0.375000 "$(kv_get "$m" MECH_DROP_RATE)"
  t_eq "exit ok" ok "$(kv_get "$m" MECH_EXIT)"
  t_eq "output file deleted after counting" no "$([[ -e $sb/bpftrace_out.txt ]] && echo yes || echo no)"
  t_eq "sample kept" 5 "$(wc -l < "$sb/bpftrace_out.sample.txt" | tr -d ' ')"
  t_ok "sanity passes" mech_sanity "$sb"
  t_die "stats twice (file gone)" mech_stats "$sb"
  t_eq "csv columns" "bpftrace_lost_stderr:BPFTRACE_LOST_STDERR:count
bpftrace_lost_gap:BPFTRACE_LOST_GAP:count" "$(mech_csv_columns)"
  # gap never negative; sample capped at 1000 lines
  gb="$BT/b/g"; mkdir -p "$gb"; : > "$gb/mech.meta"
  { echo BPFTRACE_READY; seq 1 1500 | awk '{ print 5000+$1, 9, 2, 0 }'; echo "@n: 1200"; } > "$gb/bpftrace_out.txt"
  : > "$gb/bpftrace.err"
  mech_stats "$gb"
  t_eq "events 1500" 1500 "$(kv_get "$gb/mech.stats" MECH_EVENTS)"
  t_eq "gap clamped at 0" 0 "$(kv_get "$gb/mech.meta" BPFTRACE_LOST_GAP)"
  t_eq "lost 0, notes none" none "$(kv_get "$gb/mech.stats" MECH_NOTES)"
  t_eq "sample capped at 1000" 1000 "$(wc -l < "$gb/bpftrace_out.sample.txt" | tr -d ' ')"
  # events but no map dump: unclean stop dies and keeps the file
  ub="$BT/b/u"; mkdir -p "$ub"; : > "$ub/mech.meta"
  { echo BPFTRACE_READY; echo "1 2 3 4"; } > "$ub/bpftrace_out.txt"
  t_die "stats: events without @n dump" mech_stats "$ub"
  t_eq "unparseable file not deleted" yes "$([[ -e $ub/bpftrace_out.txt ]] && echo yes || echo no)"
  # nothing traced: stats pass, sanity dies
  zb="$BT/b/z"; mkdir -p "$zb"; : > "$zb/mech.meta"; echo BPFTRACE_READY > "$zb/bpftrace_out.txt"; : > "$zb/bpftrace.err"
  mech_stats "$zb"; t_die "sanity: 0 events" mech_sanity "$zb"

  # the same plugin for the other two workloads
  for wl in fio redis-memtier; do
    ( source "$LAPTOP_ROOT/$wl/bpftrace/scripts/mech.sh" && [[ $MECH_NAME == bpftrace ]] && declare -F mech_csv_columns >/dev/null ) && ok || bad "$wl bpftrace mech.sh"
  done
  # run_workload.sh policy: wide only, no --smoke, alone
  t_ok  "policy: bpftrace wide alone" bpftrace_policy bpftrace 0 wide
  t_die "policy: --smoke refused" bpftrace_policy bpftrace 1 wide
  t_die "policy: narrow refused" bpftrace_policy bpftrace 0 narrow,wide
  t_die "policy: mixed with ebpf refused" bpftrace_policy ebpf,bpftrace 0 wide
  t_ok  "policy: other mechanisms untouched" bpftrace_policy perf,ebpf 1 narrow,wide
  # the check and run scripts are syntactically valid
  for wl in nginx-wrk2 fio redis-memtier; do
    bash -n "$LAPTOP_ROOT/$wl/bpftrace/scripts/check.sh" && bash -n "$LAPTOP_ROOT/$wl/bpftrace/scripts/run.sh" && ok || bad "$wl bpftrace scripts syntax"
  done
  bash -n "$LAPTOP_ROOT/common/bpftrace_check.sh" && ok || bad "bpftrace_check.sh syntax"
  echo "$NPASS $NFAIL" > "$T/btcount"
)
read -r NPASS NFAIL < "$T/btcount" 2>/dev/null || bad "bpftrace block aborted (no count file)"


# --- ebpfstats mechanism (own subshell: its mech.sh redefines mech_*; stubbed /proc tree) ---
(
  ES="$T/es"; mkdir -p "$ES"
  source "$LAPTOP_ROOT/nginx-wrk2/ebpfstats/scripts/mech.sh"
  t_eq "ebpfstats MECH_NAME" ebpfstats "$MECH_NAME"
  t_eq "ebpfstats sets BPF_STATS_ENABLED" 1 "$BPF_STATS_ENABLED"
  t_eq "ebpfstats columns" "bpf_run_time_ns:BPF_RUN_TIME_NS:ns
bpf_run_cnt:BPF_RUN_CNT:count
bpf_stats_enabled:BPF_STATS_ENABLED:flag" "$(mech_csv_columns)"
  # the ebpf plugin's own functions are inherited, not copied
  for f in mech_preflight mech_attach mech_detach mech_stats mech_sanity mech_window_open mech_window_close; do
    declare -F "$f" >/dev/null && ok || bad "ebpfstats lacks $f"
  done
  for wl in fio redis-memtier; do
    ( source "$LAPTOP_ROOT/$wl/ebpfstats/scripts/mech.sh" && [[ $MECH_NAME == ebpfstats && $BPF_STATS_ENABLED == 1 ]] \
      && declare -F mech_window_open >/dev/null ) && ok || bad "$wl ebpfstats mech.sh"
  done
  # host setup writes 1 for this mechanism
  (
    source "$LAPTOP_ROOT/common/host.sh"
    sysw() { echo "$1=$2" >> "$ES/sysw.log"; }
    : > "$ES/sysw.log"; host_set_bpf_stats
    t_eq "host setup gets bpf_stats 1" "/proc/sys/kernel/bpf_stats_enabled=1" "$(cat "$ES/sysw.log")"
  )
  # stub /proc: tracer pid 1234 has two distinct bpf programs, one duplicate fd of program 7, and a perf-event fd
  PROC_ROOT="$ES/proc"; BPF_STATS_SYSCTL="$ES/sysctl"; echo 1 > "$BPF_STATS_SYSCTL"
  mk_fdinfo() {  # PID FD PROGID RUN_TIME_NS RUN_CNT
    printf 'pos:\t0\nflags:\t02000002\nprog_type:\t5\nprog_id:\t%s\nrun_time_ns:\t%s\nrun_cnt:\t%s\nrecursion_misses:\t0\n' "$3" "$4" "$5" > "$PROC_ROOT/$1/fdinfo/$2"
  }
  mk_fd() { ln -sfn "$3" "$PROC_ROOT/$1/fd/$2"; }
  mkdir -p "$PROC_ROOT/1234/fd" "$PROC_ROOT/1234/fdinfo"
  mk_fd 1234 3 anon_inode:bpf-prog; mk_fd 1234 4 anon_inode:bpf-prog; mk_fd 1234 5 'anon_inode:[perf_event]'; mk_fd 1234 6 anon_inode:bpf-prog
  mk_fdinfo 1234 3 7 1000 10; mk_fdinfo 1234 4 8 2000 20; mk_fdinfo 1234 5 99 999999 999999; mk_fdinfo 1234 6 7 1000 10
  tb="$ES/traced"; mkdir -p "$tb"; : > "$tb/mech.meta"; echo 1234 > "$tb/pids.tracer"
  mech_window_open "$tb"
  t_eq "open: stats flag read back" 1 "$(kv_get "$tb/mech.meta" BPF_STATS_ENABLED)"
  mk_fdinfo 1234 3 7 1500 15; mk_fdinfo 1234 4 8 2600 26; mk_fdinfo 1234 6 7 1500 15
  mech_window_close "$tb"
  t_eq "run_time delta (bpf-prog fds only, program counted once)" 1100 "$(kv_get "$tb/mech.meta" BPF_RUN_TIME_NS)"
  t_eq "run_cnt delta" 11 "$(kv_get "$tb/mech.meta" BPF_RUN_CNT)"
  # untraced run: flag only, tracer state untouched, close is a no-op
  ub="$ES/untraced"; mkdir -p "$ub"; : > "$ub/mech.meta"
  mech_window_open "$ub"; mech_window_close "$ub"
  t_eq "untraced: flag written" 1 "$(kv_get "$ub/mech.meta" BPF_STATS_ENABLED)"
  t_eq "untraced: no BPF_RUN keys" no "$(kv_has "$ub/mech.meta" BPF_RUN_TIME_NS && echo yes || echo no)"
  t_eq "untraced: no tracer file created" no "$([[ -e $ub/pids.tracer ]] && echo yes || echo no)"
  echo 0 > "$BPF_STATS_SYSCTL"; ub2="$ES/untraced2"; mkdir -p "$ub2"; : > "$ub2/mech.meta"
  mech_window_open "$ub2"; t_eq "untraced: flag 0 read back, not assumed" 0 "$(kv_get "$ub2/mech.meta" BPF_STATS_ENABLED)"
  echo 1 > "$BPF_STATS_SYSCTL"
  # traced run, but the tracer or its programs are missing: die, no zeros
  mb="$ES/nopid"; mkdir -p "$mb"; : > "$mb/mech.meta"; echo 4321 > "$mb/pids.tracer"
  t_die "open: tracer pid has no /proc entry" mech_window_open "$mb"
  t_eq "open died without writing zeros" no "$(kv_has "$mb/mech.meta" BPF_OPEN_RUN_TIME_NS && echo yes || echo no)"
  mkdir -p "$PROC_ROOT/4321/fd" "$PROC_ROOT/4321/fdinfo"; mk_fd 4321 3 'anon_inode:[perf_event]'
  t_die "open: no bpf-prog fds" mech_window_open "$mb"
  fb="$ES/flag0"; mkdir -p "$fb"; : > "$fb/mech.meta"; echo 1234 > "$fb/pids.tracer"; echo 0 > "$BPF_STATS_SYSCTL"
  t_die "open: traced run with bpf_stats_enabled=0" mech_window_open "$fb"
  echo 1 > "$BPF_STATS_SYSCTL"
  cb="$ES/noopen"; mkdir -p "$cb"; : > "$cb/mech.meta"; echo 1234 > "$cb/pids.tracer"
  t_die "close: traced run without open" mech_window_close "$cb"
  # a program reloaded mid-window makes the counters go down: die
  rb="$ES/reload"; mkdir -p "$rb"; : > "$rb/mech.meta"; echo 1234 > "$rb/pids.tracer"
  mech_window_open "$rb"; mk_fdinfo 1234 3 7 5 1; mk_fdinfo 1234 4 8 5 1; mk_fdinfo 1234 6 7 5 1
  t_die "close: counters went down" mech_window_close "$rb"
  # run_workload policy: alone only; --smoke and both scopes are fine
  t_ok  "ebpfstats policy: alone, both scopes" ebpfstats_policy ebpfstats 0 narrow,wide
  t_ok  "ebpfstats policy: smoke allowed" ebpfstats_policy ebpfstats 1 narrow
  t_die "ebpfstats policy: with perf refused" ebpfstats_policy ebpfstats,perf 0 narrow,wide
  t_die "ebpfstats policy: with ebpf refused" ebpfstats_policy ebpf,ebpfstats 0 wide
  t_ok  "ebpfstats policy: others untouched" ebpfstats_policy perf,ebpf,collector 0 narrow,wide
  t_die "ebpfstats policy: --capacity refused" ebpfstats_policy ebpfstats 0 wide 1
  t_ok  "ebpfstats policy: capacity 0 fine" ebpfstats_policy ebpfstats 0 wide 0
  t_ok  "ebpfstats policy: capacity for perf,ebpf untouched" ebpfstats_policy perf,ebpf 0 wide 1
  # totals above 2^31 must not be truncated by awk
  mk_fdinfo 1234 3 7 3000000000 10; mk_fdinfo 1234 4 8 5000000000 20; mk_fdinfo 1234 6 7 3000000000 10
  bb="$ES/big"; mkdir -p "$bb"; : > "$bb/mech.meta"; echo 1234 > "$bb/pids.tracer"
  mech_window_open "$bb"
  mk_fdinfo 1234 3 7 4000000000 12; mk_fdinfo 1234 4 8 7500000000 25; mk_fdinfo 1234 6 7 4000000000 12
  mech_window_close "$bb"
  t_eq "run_time delta above 2^31" 3500000000 "$(kv_get "$bb/mech.meta" BPF_RUN_TIME_NS)"
  t_eq "open total above 2^31" 8000000000 "$(kv_get "$bb/mech.meta" BPF_OPEN_RUN_TIME_NS)"
  # the CSV ends with the three columns
  _csv_cols
  [[ "${CSV_COLS[*]: -3}" == "bpf_run_time_ns:mechcol:BPF_RUN_TIME_NS bpf_run_cnt:mechcol:BPF_RUN_CNT bpf_stats_enabled:mechcol:BPF_STATS_ENABLED" ]] && ok || bad "ebpfstats CSV tail: ${CSV_COLS[*]: -3}"
  # wrappers and check scripts exist, run the right mechanism
  for wl in nginx-wrk2 fio redis-memtier; do
    grep -q -- '--mech ebpfstats' "$LAPTOP_ROOT/$wl/ebpfstats/scripts/run.sh" && ok || bad "$wl ebpfstats run.sh"
    grep -q 'ebpfstats_check.sh' "$LAPTOP_ROOT/$wl/ebpfstats/scripts/check.sh" && ok || bad "$wl ebpfstats check.sh"
    bash -n "$LAPTOP_ROOT/$wl/ebpfstats/scripts/check.sh" && ok || bad "$wl ebpfstats check.sh syntax"
  done
  bash -n "$LAPTOP_ROOT/common/ebpfstats_check.sh" && ok || bad "ebpfstats_check.sh syntax"
  bash -n "$LAPTOP_ROOT/common/bpf_bg_check.sh" && ok || bad "bpf_bg_check.sh syntax"
  echo "$NPASS $NFAIL" > "$T/escount"
)
read -r NPASS NFAIL < "$T/escount" 2>/dev/null || bad "ebpfstats block aborted (no count file)"

# --- redis workload (own file and counters, for the same reason as fio's) ---
bash "$LAPTOP_ROOT/redis-memtier/tests/test_redis.sh" >/dev/null 2>&1 && ok || bad "redis-memtier/tests/test_redis.sh (run it alone for details)"
if [[ -n $PY ]]; then
  "$PY" -I "$LAPTOP_ROOT/redis-memtier/tests/test_memtier_parse.py" >/dev/null 2>&1 && ok || bad "redis-memtier/tests/test_memtier_parse.py (run it alone for details)"
fi


# --- redis open-loop arm (client build, schedule, percentiles, fake-server runs; skipped without gcc/python3) ---
bash "$LAPTOP_ROOT/redis-openloop/tests/test_openloop.sh" >/dev/null 2>&1 && ok || bad "redis-openloop/tests/test_openloop.sh (run it alone for details)"
# --- redis x eBPF plugin (own process: its mech.sh defines mech_* too) ---
bash "$LAPTOP_ROOT/redis-memtier/ebpf/tests/test_ebpf.sh" >/dev/null 2>&1 && ok || bad "redis-memtier/ebpf/tests/test_ebpf.sh (run it alone for details)"

# --- redis x collector plugin (own process: its mech.sh redefines mech_stats etc.) ---
bash "$LAPTOP_ROOT/redis-memtier/collector/tests/test_mech.sh" >/dev/null 2>&1 && ok || bad "redis-memtier/collector/tests/test_mech.sh (run it alone for details)"

# --- check scripts quiesce and restore like run_workload.sh ---
(
  # structure: all four sourced quiesce.sh, none opts out, restore is in the exit path
  for c in perftrace ebpfstats bpftrace bpf_bg; do
    f="$LAPTOP_ROOT/common/${c}_check.sh"
    grep -q 'common/quiesce.sh\|preflight quiesce' "$f" && ok || bad "$c check sources quiesce"
    grep -q 'QUIESCE=0 bench_detach' "$f" && bad "$c check still opts out of quiesce" || ok
    grep -q 'if \[\[ ${QUIESCE:-1} == 1 \]\]; then QUIESCED=1; quiesce; fi' "$f" && ok || bad "$c check calls quiesce"
    grep -q '(( QUIESCED )) && quiesce_restore' "$f" && ok || bad "$c check restores"
    bash -n "$f" && ok || bad "$c check syntax"
  done
  grep -q 'unattended-upgrades' <(grep '^QUIESCE_SERVICES=' "$LAPTOP_ROOT/common/quiesce.sh") && ok || bad "quiesce stops unattended-upgrades"
  # behaviour of bpf_bg_check.sh with stubs: quiesce, then restore, also on failure
  QT="$T/qfake"; mkdir -p "$QT/common" "$QT/bin" "$QT/proc"
  cp "$LAPTOP_ROOT/common/bpf_bg_check.sh" "$LAPTOP_ROOT/common/config.env" "$QT/common/"
  { cat "$LAPTOP_ROOT/common/lib.sh"; echo 'need_root() { :; }'; } > "$QT/common/lib.sh"
  printf '%s\n' 'quiesce() { echo quiesce >> "$QCALLS"; }' 'quiesce_restore() { echo restore >> "$QCALLS"; }' 'quiesce_preview() { :; }' > "$QT/common/quiesce.sh"
  printf '#!/bin/sh\necho "[]"\n' > "$QT/bin/bpftool"; printf '#!/bin/sh\nexit 0\n' > "$QT/bin/sleep"; chmod +x "$QT/bin/"*
  echo 0 > "$QT/proc/sysctl"
  QCALLS="$QT/calls"; export QCALLS
  : > "$QCALLS"
  ( PATH="$QT/bin:$PATH" BENCH_DETACHED=1 BG_S=0 BPF_STATS_SYSCTL="$QT/proc/sysctl" bash "$QT/common/bpf_bg_check.sh" ) >/dev/null 2>&1
  t_eq "bpf_bg: quiesce then restore on success" "quiesce restore" "$(tr '\n' ' ' < "$QCALLS" | sed 's/ $//')"
  : > "$QCALLS"; printf '#!/bin/sh\nexit 1\n' > "$QT/bin/bpftool"
  ( PATH="$QT/bin:$PATH" BENCH_DETACHED=1 BG_S=0 BPF_STATS_SYSCTL="$QT/proc/sysctl" bash "$QT/common/bpf_bg_check.sh" ) >/dev/null 2>&1 && bad "bpf_bg: failing bpftool should fail" || ok
  t_eq "bpf_bg: restore runs on failure" "quiesce restore" "$(tr '\n' ' ' < "$QCALLS" | sed 's/ $//')"
  : > "$QCALLS"
  ( PATH="$QT/bin:$PATH" BENCH_DETACHED=1 QUIESCE=0 BG_S=0 BPF_STATS_SYSCTL="$QT/proc/sysctl" bash "$QT/common/bpf_bg_check.sh" ) >/dev/null 2>&1
  t_eq "bpf_bg: QUIESCE=0 calls nothing" "" "$(cat "$QCALLS")"
  echo "$NPASS $NFAIL" > "$T/qcount"
)
read -r NPASS NFAIL < "$T/qcount" 2>/dev/null || bad "check-quiesce block aborted (no count file)"

# --- bench_detach returns the unit's result, so `check.sh && check.sh` stops on a failure ---
# (2026-12-04: every check exited 0, and the check chain ran on past four refused redis checks)
(
  BD="$T/bd"; mkdir -p "$BD/bin" "$BD/rc" "$BD/root/logs"
  # fake systemd-run: records its arguments, then writes the result file the
  # real ExecStopPost would write ("SERVICE_RESULT EXIT_STATUS")
  cat > "$BD/bin/systemd-run" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$BD_ARGS"
for a in "$@"; do [[ $a == --unit=* ]] && u=${a#--unit=}; done
[[ -n ${STUB_RESULT:-} ]] && echo "$STUB_RESULT" > "$BENCH_RC_DIR/$u.rc"
exit 0
EOF
  printf '#!/bin/sh\necho 0\n' > "$BD/bin/systemctl"; printf '#!/bin/sh\nexit 0\n' > "$BD/bin/sleep"
  chmod +x "$BD/bin/"*
  export BD_ARGS="$BD/args" BENCH_RC_DIR="$BD/rc"
  # BENCH_RC_WAIT_S=1 so the wait loop's test is evaluated (with 0 it was
  # skipped, and a set -u fault in it reached the laptop on 2026-12-04); the
  # fake sleep returns at once. set -u as in the entry scripts.
  run_bd() { ( set -u; PATH="$BD/bin:$PATH" LAPTOP_ROOT="$BD/root" QUIESCE=0 BENCH_RC_WAIT_S=1 STUB_RESULT="$1" bench_detach bench-t x.sh ) >/dev/null 2>&1; echo $?; }
  t_eq "bench_detach: success -> 0" 0 "$(run_bd 'success 0')"
  t_eq "bench_detach: exit-code 1 -> 1" 1 "$(run_bd 'exit-code 1')"
  t_eq "bench_detach: exit-code 130 -> 130" 130 "$(run_bd 'exit-code 130')"
  t_eq "bench_detach: killed by signal -> 1" 1 "$(run_bd 'signal TERM')"
  t_eq "bench_detach: no result file -> 1" 1 "$(run_bd '')"
  grep -q '^ExecStopPost=' "$BD_ARGS" && ok || bad "bench_detach passes an ExecStopPost property"
  grep -q 'SERVICE_RESULT' "$BD_ARGS" && ok || bad "bench_detach's ExecStopPost records SERVICE_RESULT"
  echo "$NPASS $NFAIL" > "$T/bdcount"
)
read -r NPASS NFAIL < "$T/bdcount" 2>/dev/null || bad "bench_detach block aborted (no count file)"

printf '%s passed, %s failed\n' "$NPASS" "$NFAIL"
(( NFAIL == 0 ))
