/*
 * olredis.c - open-loop redis load client (RESP over TCP, nonblocking, epoll).
 *
 * Why it exists: memtier_benchmark is closed-loop per connection (a connection
 * sends its next request only after the reply, within each 20 ms budget), so a
 * stall in the server delays the later sends and the tail latency it reports
 * is too small (coordinated omission). This client sends on a schedule that is
 * fixed in advance and does not depend on replies, and measures every latency
 * from the SCHEDULED send time to the reply. A stalled server therefore shows
 * up as the queueing delay every scheduled request really suffered.
 *
 * Schedule. Send number i (i = 0 .. N-1, N = rate x duration) is due at
 * t0 + i / rate seconds and goes to connection i mod C. So connection c sends
 * its k-th request at t0 + c/rate + k x (C/rate): the C connections interleave
 * evenly. Up to --pipeline-cap requests (default 64) may be outstanding per
 * connection. If the cap is full when a send falls due, the send is deferred
 * until a reply frees a slot and counted in late_sends; its latency still runs
 * from its scheduled time. Nothing is ever dropped.
 *
 * Traffic. Op and key of send i are a pure function of (seed, i): SET with
 * probability set/(set+get) from --ratio SET:GET, key "memtier-<n>" with n
 * uniform in 1..keys (the key names memtier's preload writes), a --data-size
 * byte value. Same seed, same sequence.
 *
 * Percentiles: exact order statistics, nearest rank: for n sorted latencies the
 * p-th percentile is x[ceil(n x p / 100) - 1] (p in per-mille, integer math).
 *
 * Build: gcc -O2 -Wall -Wextra -o olredis olredis.c  (plain C; builds in the
 * default C23 mode of GCC 15 and in gnu11).
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/socket.h>
#include <sys/timerfd.h>
#include <time.h>
#include <unistd.h>

#define SCHEMA_VERSION 1
#define TIMER_TAG UINT64_MAX
#define INBUF (1u << 16)

static void die(const char *m) { fprintf(stderr, "olredis: %s\n", m); exit(2); }

static int64_t mono_ns(void) {
  struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
  return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}
static double wall_s(void) {
  struct timespec ts; clock_gettime(CLOCK_REALTIME, &ts);
  return (double)ts.tv_sec + ts.tv_nsec / 1e9;
}

/* ---- config ---- */
static const char *host = "127.0.0.1";
static int port = 6379;
static int64_t rate = 0;            /* total requests per second */
static int64_t duration = 0;        /* seconds, whole */
static int nconn = 50;
static int cap = 64;
static int64_t keys = 1000000;
static int data_size = 32;
static int set_w = 1, get_w = 10;   /* --ratio SET:GET */
static uint64_t seed = 1;
static double drain_s = 10.0;   /* seconds, fractional allowed */
static const char *json_out = NULL;
static int dry = 0, pct_stdin = 0;

/* ---- schedule and traffic: pure functions ---- */
static uint64_t mix64(uint64_t z) {  /* splitmix64 finaliser */
  z += 0x9E3779B97F4A7C15ULL;
  z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
  z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
  return z ^ (z >> 31);
}
static int64_t offset_ns(int64_t i) { return i * 1000000000LL / rate; }  /* due time of send i, from t0 */
static int op_is_set(int64_t i) {
  uint64_t h = mix64(seed ^ ((uint64_t)i * 0xD6E8FEB86659FD93ULL));
  return (int)((h >> 33) % (uint64_t)(set_w + get_w)) < set_w;
}
static int64_t key_of(int64_t i) {
  uint64_t h = mix64(mix64(seed ^ ((uint64_t)i * 0xD6E8FEB86659FD93ULL)) + 77);
  return 1 + (int64_t)(h % (uint64_t)keys);
}

/* ---- percentiles ---- */
static int cmp64(const void *a, const void *b) {
  int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
  return (x > y) - (x < y);
}
/* nearest rank on a sorted array; pm = percentile x 10 (p99.9 -> 999) */
static int64_t nearest_rank(const int64_t *s, int64_t n, int pm) {
  if (n <= 0) return 0;
  int64_t r = (n * pm + 999) / 1000;  /* ceil(n * pm / 1000) */
  if (r < 1) r = 1;
  if (r > n) r = n;
  return s[r - 1];
}

/* ---- connections ---- */
struct conn {
  int fd;
  int64_t *infl;                       /* ring of outstanding send numbers, size cap */
  int ih, inum;
  int64_t *def; size_t dh, dn, dcap;   /* deferred send numbers (FIFO) */
  char *out; size_t olen, ocap, opos;  /* bytes waiting to be written */
  int want_out;
  char *in; size_t ilen;               /* bytes read, not yet parsed */
};
static struct conn *cs;
static int ep;
static int64_t t0, n_total, n_sent, n_done, n_late, n_err;
static int64_t *lat; static int64_t nlat, n_done_in_window;
static uint8_t *done_flag;                  /* per send number: reply received */
static int64_t *lag; static int64_t nlag;   /* per send: actual write time minus scheduled time */
static int64_t win_end;

static void out_append(struct conn *c, const char *b, size_t n) {
  if (c->opos == c->olen) c->opos = c->olen = 0;
  if (c->olen + n > c->ocap) {
    c->ocap = (c->olen + n) * 2;
    c->out = realloc(c->out, c->ocap);
    if (!c->out) die("out of memory");
  }
  memcpy(c->out + c->olen, b, n); c->olen += n;
}
static void set_out_interest(int ci, int on) {
  struct conn *c = &cs[ci];
  if (c->want_out == on) return;
  struct epoll_event e = { .events = EPOLLIN | (on ? EPOLLOUT : 0), .data.u64 = (uint64_t)ci };
  if (epoll_ctl(ep, EPOLL_CTL_MOD, c->fd, &e) < 0) die("epoll_ctl mod");
  c->want_out = on;
}
static void flush_conn(int ci) {
  struct conn *c = &cs[ci];
  while (c->opos < c->olen) {
    ssize_t w = send(c->fd, c->out + c->opos, c->olen - c->opos, MSG_NOSIGNAL);
    if (w > 0) { c->opos += (size_t)w; continue; }
    if (w < 0 && errno == EINTR) continue;
    if (w < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) { set_out_interest(ci, 1); return; }
    die("send failed (server closed the connection?)");
  }
  set_out_interest(ci, 0);
}

static char valbuf[65536];
static void issue(int ci, int64_t i) {
  struct conn *c = &cs[ci];
  char buf[256 + sizeof valbuf]; int n;
  char key[32]; int kl = snprintf(key, sizeof key, "memtier-%" PRId64, key_of(i));
  int64_t lg = mono_ns() - (t0 + offset_ns(i));   /* send lag: how late this send really left */
  lag[nlag++] = lg < 0 ? 0 : lg;
  if (op_is_set(i)) {
    n = snprintf(buf, 256, "*3\r\n$3\r\nSET\r\n$%d\r\n%s\r\n$%d\r\n", kl, key, data_size);
    memcpy(buf + n, valbuf, (size_t)data_size); n += data_size;
    memcpy(buf + n, "\r\n", 2); n += 2;
  } else {
    n = snprintf(buf, 256, "*2\r\n$3\r\nGET\r\n$%d\r\n%s\r\n", kl, key);
  }
  out_append(c, buf, (size_t)n);
  c->infl[(c->ih + c->inum) % cap] = i; c->inum++;
  n_sent++;
  flush_conn(ci);
}
static void defer_push(struct conn *c, int64_t i) {
  if (c->dh + c->dn == c->dcap) {
    if (c->dh > 0) { memmove(c->def, c->def + c->dh, c->dn * sizeof *c->def); c->dh = 0; }
    else {
      c->dcap = c->dcap ? c->dcap * 2 : 64;
      c->def = realloc(c->def, c->dcap * sizeof *c->def);
      if (!c->def) die("out of memory");
    }
  }
  c->def[c->dh + c->dn++] = i;
}
static void send_due(int ci, int64_t i) {
  struct conn *c = &cs[ci];
  if (c->dn == 0 && c->inum < cap) { issue(ci, i); return; }
  n_late++; defer_push(c, i);
}
static void drain_deferred(int ci) {
  struct conn *c = &cs[ci];
  while (c->dn > 0 && c->inum < cap) {
    int64_t i = c->def[c->dh++]; c->dn--;
    issue(ci, i);
  }
}

/* parse every complete reply buffered on a connection */
static void parse_replies(int ci, int64_t now) {
  struct conn *c = &cs[ci];
  size_t pos = 0;
  while (c->inum > 0) {
    char *p = c->in + pos; size_t avail = c->ilen - pos;
    if (avail == 0) break;
    int64_t i = c->infl[c->ih];
    char *eol = memchr(p, '\n', avail);
    if (!eol) break;
    size_t hdr = (size_t)(eol - p) + 1;
    size_t total;
    if (p[0] == '-') { n_err++; total = hdr; }
    else if (p[0] == '+' && op_is_set(i)) total = hdr;
    else if (p[0] == '$' && !op_is_set(i)) {
      long len = strtol(p + 1, NULL, 10);
      total = len < 0 ? hdr : hdr + (size_t)len + 2;
      if (total > avail) break;
    } else die("unexpected reply from the server");
    pos += total;
    int64_t l = now - (t0 + offset_ns(i));
    lat[nlat++] = l < 0 ? 0 : l;
    done_flag[i] = 1;
    if (now <= win_end) n_done_in_window++;
    n_done++;
    c->ih = (c->ih + 1) % cap; c->inum--;
  }
  if (pos) { memmove(c->in, c->in + pos, c->ilen - pos); c->ilen -= pos; }
  drain_deferred(ci);
}

static void usage(void) {
  fprintf(stderr,
    "usage: olredis --rate R --duration S [--host IPV4] [--port P] [--connections 50]\n"
    "  [--pipeline-cap 64] [--keys 1000000] [--data-size 32] [--ratio SET:GET (1:10)]\n"
    "  [--seed 1] [--drain-s 10] [--json-out FILE]\n"
    "  --dry-schedule        print the schedule's size and shape, send nothing\n"
    "  --percentiles-stdin   read latencies (ns) from stdin, print p50/p99/p999/max (ns)\n");
  exit(2);
}
static int64_t parse_i(const char *s, const char *what) {
  char *e; errno = 0; long long v = strtoll(s, &e, 10);
  if (errno || *s == 0 || *e) { fprintf(stderr, "olredis: bad %s '%s'\n", what, s); exit(2); }
  return v;
}

int main(int argc, char **argv) {
  for (int a = 1; a < argc; a++) {
    const char *o = argv[a];
    int has_val = a + 1 < argc;
    if (!strcmp(o, "--dry-schedule")) { dry = 1; continue; }
    if (!strcmp(o, "--percentiles-stdin")) { pct_stdin = 1; continue; }
    if (!has_val) usage();
    const char *v = argv[++a];
    if (!strcmp(o, "--host")) host = v;
    else if (!strcmp(o, "--port")) port = (int)parse_i(v, o);
    else if (!strcmp(o, "--rate")) rate = parse_i(v, o);
    else if (!strcmp(o, "--duration")) duration = parse_i(v, o);
    else if (!strcmp(o, "--connections")) nconn = (int)parse_i(v, o);
    else if (!strcmp(o, "--pipeline-cap")) cap = (int)parse_i(v, o);
    else if (!strcmp(o, "--keys")) keys = parse_i(v, o);
    else if (!strcmp(o, "--data-size")) data_size = (int)parse_i(v, o);
    else if (!strcmp(o, "--seed")) seed = (uint64_t)parse_i(v, o);
    else if (!strcmp(o, "--drain-s")) drain_s = strtod(v, NULL);
    else if (!strcmp(o, "--json-out")) json_out = v;
    else if (!strcmp(o, "--ratio")) {
      if (sscanf(v, "%d:%d", &set_w, &get_w) != 2 || set_w < 0 || get_w < 0 || set_w + get_w == 0)
        die("bad --ratio, want SET:GET");
    }
    else usage();
  }
  if (pct_stdin) {
    size_t n = 0, c = 1024; int64_t *v = malloc(c * sizeof *v); long long x;
    while (scanf("%lld", &x) == 1) { if (n == c) { c *= 2; v = realloc(v, c * sizeof *v); } v[n++] = x; }
    qsort(v, n, sizeof *v, cmp64);
    printf("p50=%" PRId64 " p99=%" PRId64 " p999=%" PRId64 " max=%" PRId64 " n=%zu\n",
           nearest_rank(v, (int64_t)n, 500), nearest_rank(v, (int64_t)n, 990),
           nearest_rank(v, (int64_t)n, 999), n ? v[n - 1] : 0, n);
    return 0;
  }
  if (rate < 1 || duration < 1) usage();
  if (nconn < 1 || cap < 1 || keys < 1 || data_size < 1 || data_size > (int)sizeof valbuf)
    die("bad connections/cap/keys/data-size");
  n_total = rate * duration;
  if (dry) {
    int64_t mn = INT64_MAX, mx = 0, sets = 0;
    int64_t *per = calloc((size_t)nconn, sizeof *per);
    for (int64_t i = 0; i < n_total; i++) { per[i % nconn]++; sets += op_is_set(i); }
    for (int c = 0; c < nconn; c++) { if (per[c] < mn) mn = per[c]; if (per[c] > mx) mx = per[c]; }
    printf("{\"sends\": %" PRId64 ", \"rate\": %" PRId64 ", \"duration_s\": %" PRId64 ", \"connections\": %d, "
           "\"per_conn_min\": %" PRId64 ", \"per_conn_max\": %" PRId64 ", \"first_due_s\": 0.000000, "
           "\"last_due_s\": %.6f, \"conn_interval_s\": %.6f, \"sets\": %" PRId64 ", \"seed\": %" PRIu64 "}\n",
           n_total, rate, duration, nconn, mn, mx, (double)offset_ns(n_total - 1) / 1e9,
           (double)(offset_ns(nconn) - offset_ns(0)) / 1e9, sets, seed);
    return 0;
  }
  memset(valbuf, 'x', sizeof valbuf);
  signal(SIGPIPE, SIG_IGN);
  cs = calloc((size_t)nconn, sizeof *cs);
  lat = malloc((size_t)n_total * sizeof *lat);
  lag = malloc((size_t)n_total * sizeof *lag);
  done_flag = calloc((size_t)n_total, 1);
  if (!cs || !lat || !lag || !done_flag) die("out of memory");
  ep = epoll_create1(0);
  struct sockaddr_in sa = { .sin_family = AF_INET, .sin_port = htons((uint16_t)port) };
  if (inet_pton(AF_INET, host, &sa.sin_addr) != 1) die("--host must be an IPv4 address");
  for (int i = 0; i < nconn; i++) {
    struct conn *c = &cs[i];
    c->fd = socket(AF_INET, SOCK_STREAM, 0);
    if (c->fd < 0 || connect(c->fd, (struct sockaddr *)&sa, sizeof sa) < 0) die("connect failed");
    int one = 1; setsockopt(c->fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    fcntl(c->fd, F_SETFL, fcntl(c->fd, F_GETFL) | O_NONBLOCK);
    c->infl = malloc((size_t)cap * sizeof *c->infl);
    c->in = malloc(INBUF);
    if (!c->infl || !c->in) die("out of memory");
    struct epoll_event e = { .events = EPOLLIN, .data.u64 = (uint64_t)i };
    epoll_ctl(ep, EPOLL_CTL_ADD, c->fd, &e);
  }
  int tfd = timerfd_create(CLOCK_MONOTONIC, TFD_NONBLOCK);
  struct epoll_event te = { .events = EPOLLIN, .data.u64 = TIMER_TAG };
  epoll_ctl(ep, EPOLL_CTL_ADD, tfd, &te);

  /* anchor the monotonic and wall clocks together, then start 200 ms from now */
  double w0 = wall_s(); int64_t m0 = mono_ns();
  t0 = m0 + 200000000LL;
  win_end = t0 + duration * 1000000000LL;
  int64_t hard_end = win_end + (int64_t)(drain_s * 1e9);
  int64_t next_i = 0, armed_due = -1;
  struct epoll_event evs[128];
  for (;;) {
    int64_t now = mono_ns();
    while (next_i < n_total && t0 + offset_ns(next_i) <= now) { send_due((int)(next_i % nconn), next_i); next_i++; }
    if (n_done >= n_total || now > hard_end) break;
    int timeout = 100;
    if (next_i < n_total) {
      struct itimerspec its; memset(&its, 0, sizeof its);
      int64_t due = t0 + offset_ns(next_i);
      its.it_value.tv_sec = due / 1000000000LL; its.it_value.tv_nsec = due % 1000000000LL;
      if (due != armed_due) { timerfd_settime(tfd, TFD_TIMER_ABSTIME, &its, NULL); armed_due = due; }
      timeout = -1;
    }
    int n = epoll_wait(ep, evs, 128, timeout);
    now = mono_ns();
    for (int k = 0; k < n; k++) {
      if (evs[k].data.u64 == TIMER_TAG) { uint64_t x; if (read(tfd, &x, sizeof x) < 0) { /* not armed */ } continue; }
      int ci = (int)evs[k].data.u64; struct conn *c = &cs[ci];
      if (evs[k].events & EPOLLOUT) flush_conn(ci);
      if (evs[k].events & (EPOLLIN | EPOLLHUP | EPOLLERR)) {
        for (;;) {
          if (c->ilen == INBUF) { parse_replies(ci, now); if (c->ilen == INBUF) die("reply too large"); }
          ssize_t r = recv(c->fd, c->in + c->ilen, INBUF - c->ilen, 0);
          if (r > 0) { c->ilen += (size_t)r; now = mono_ns(); parse_replies(ci, now); continue; }
          if (r == 0) { if (c->inum > 0 || c->dn > 0) die("server closed a connection with requests outstanding"); break; }
          if (errno == EINTR) continue;
          if (errno == EAGAIN || errno == EWOULDBLOCK) break;
          die("recv failed");
        }
      }
    }
  }
  /* Requests still unanswered at hard_end: their latency is at least
   * hard_end - scheduled, a lower bound. Counted so the tail is never
   * understated; the row is flagged by `incomplete`. */
  int64_t n_answered = n_done;
  for (int64_t i = 0; i < n_total; i++)
    if (!done_flag[i]) { int64_t l = hard_end - (t0 + offset_ns(i)); lat[nlat++] = l < 0 ? 0 : l; }
  qsort(lat, (size_t)nlat, sizeof *lat, cmp64);
  qsort(lag, (size_t)nlag, sizeof *lag, cmp64);
  double ach = (double)n_done_in_window / (double)duration;
  FILE *f = json_out ? fopen(json_out, "w") : stdout;
  if (!f) die("cannot open --json-out");
  fprintf(f,
    "{\"schema_version\": %d, \"client\": \"olredis\", \"rate\": %" PRId64 ", \"connections\": %d, \"duration_s\": %" PRId64 ",\n"
    " \"pipeline_cap\": %d, \"keys\": %" PRId64 ", \"data_size\": %d, \"ratio_set_get\": \"%d:%d\", \"seed\": %" PRIu64 ",\n"
    " \"percentile_rule\": \"exact order statistic, nearest rank: x[ceil(n*p/100)-1] of the n sorted latencies\",\n"
    " \"latency_origin\": \"scheduled send time\",\n"
    " \"incomplete_rule\": \"a request unanswered after the drain counts with latency (end of drain - scheduled time), a lower bound\",\n"
    " \"sent\": %" PRId64 ", \"count\": %" PRId64 ", \"incomplete\": %" PRId64 ", \"errors\": %" PRId64 ",\n"
    " \"send_lag_p99_ms\": %.6f, \"send_lag_max_ms\": %.6f,\n"
    " \"achieved_rate\": %.3f, \"late_sends\": %" PRId64 ",\n"
    " \"p50_ms\": %.6f, \"p99_ms\": %.6f, \"p999_ms\": %.6f, \"max_ms\": %.6f,\n"
    " \"window_start_mono_ns\": %" PRId64 ", \"window_end_mono_ns\": %" PRId64 ",\n"
    " \"window_start_wall_s\": %.6f, \"window_end_wall_s\": %.6f}\n",
    SCHEMA_VERSION, rate, nconn, duration, cap, keys, data_size, set_w, get_w, seed,
    n_sent, n_answered, n_total - n_answered, n_err,
    nearest_rank(lag, nlag, 990) / 1e6, nlag ? lag[nlag - 1] / 1e6 : 0.0, ach, n_late,
    nearest_rank(lat, nlat, 500) / 1e6, nearest_rank(lat, nlat, 990) / 1e6,
    nearest_rank(lat, nlat, 999) / 1e6, nlat ? lat[nlat - 1] / 1e6 : 0.0,
    t0, win_end, w0 + (double)(t0 - m0) / 1e9, w0 + (double)(win_end - m0) / 1e9);
  if (json_out) fclose(f);
  return n_err > 0 ? 1 : 0;   /* error replies fail the run; unanswered requests are flagged, not fatal */
}
