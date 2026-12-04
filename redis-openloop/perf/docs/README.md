# redis (open-loop) x perf (Platform L)

This pair is the same as `redis-memtier/perf` (see its README for the scopes and
the A-B-A bracket). The only difference is the load generator in the measured
window: `olredis`, which sends on a fixed schedule and measures latency from the
scheduled send time. Why, and how it is validated: `redis-openloop/README.md`.

The plan runs one level, level 4 (20000 req/s), both scopes, two blocks:

    sudo bash run_workload.sh redis-ol --mech perf --levels 4
    sudo bash run_workload.sh redis-ol --mech perf --levels 4 --block 2

Results go to `redis-openloop/perf/results` (block 1) and `results-block2`.
Run ids start with `L_redisol_`. The CSV has the usual redis columns plus
`ol_late_sends`.
