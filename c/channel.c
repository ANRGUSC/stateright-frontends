#include "stateright.h"
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int emit(sr_row *row, const char *a, int i) {
  char key[32];
  snprintf(key, sizeof key, "%d", i);
  return sr_emit(row, a, key);
}
static int next(void *ctx, const char *s, sr_row *row) {
  int i = atoi(s), n = *(int *)ctx;
  if (i < 0)
    return emit(row, "retry", -i - 1);
  if (i == n)
    return 0;
  return emit(row, "loss", -i - 1) || emit(row, "deliver", i + 1);
}
static int done(void *p, const char *s) { return atoi(s) == *(int *)p; }
static int safe(void *p, const char *s) { return abs(atoi(s)) <= *(int *)p; }
static int backoff(void *p, const char *s) {
  (void)p;
  return atoi(s) < 0;
}
static int ok(void *p, const char *s) { return !backoff(p, s); }
static int send_packet(void *p, const char *s, const char *a, const char *t) {
  (void)p;
  (void)s;
  (void)t;
  return !strcmp(a, "deliver");
}
static void properties(sr_model *m, int *n) {
  int d = sr_atom(m, "done", done, n),
      send = sr_step(m, "send", send_packet, NULL);
  int pending = sr_apply(m, SR_NOT, d, 0),
      either = sr_apply(m, SR_OR, d, pending);
  int live = sr_apply(m, SR_EVENTUALLY, d, 0);
  sr_fair weak = {send, 0}, strong = {send, 1};
  sr_query(m, "safe", SR_INVARIANT, sr_atom(m, "safe", safe, n), NULL, 0);
  sr_query(m, "backoff", SR_REACH, sr_atom(m, "backoff", backoff, NULL), NULL,
           0);
  sr_query(m, "lossless", SR_INVARIANT, sr_atom(m, "ok", ok, NULL), NULL, 0);
  sr_query(m, "live", SR_LTL, live, NULL, 0);
  sr_query(m, "weak", SR_LTL, live, &weak, 1);
  sr_query(m, "strong", SR_LTL, live, &strong, 1);
  sr_query(m, "response", SR_LTL, sr_apply(m, SR_LEADS_TO, pending, d), NULL,
           0);
  sr_query(m, "stable", SR_LTL,
           sr_apply(m, SR_EVENTUALLY, sr_apply(m, SR_ALWAYS, d, 0), 0), NULL,
           0);
  sr_query(m, "recurs", SR_LTL, sr_apply(m, SR_ALWAYS, live, 0), NULL, 0);
  sr_query(m, "first", SR_LTL, sr_apply(m, SR_NEXT, send, 0), NULL, 0);
  sr_query(m, "until", SR_LTL, sr_apply(m, SR_UNTIL, pending, d), NULL, 0);
  int lhs = sr_apply(m, SR_WEAK_UNTIL, either, d),
      rhs = sr_apply(m, SR_RELEASE, d, either);
  int both = sr_apply(m, SR_AND, lhs, rhs);
  sr_query(m, "operators", SR_LTL,
           sr_apply(m, SR_ALWAYS, sr_apply(m, SR_IMPLIES, both, either), 0),
           NULL, 0);
  sr_query(m, "recover", SR_RECOVER, d, NULL, 0);
}
int main(int argc, char **argv) {
  sr_options o = {0};
  if (argc > 1) {
    if (!strcmp(argv[1], "all"))
      o.backend = SR_ALL;
    else if (!strcmp(argv[1], "both"))
      o.backend = SR_BOTH;
    else if (!strcmp(argv[1], "stateright"))
      o.backend = SR_UPSTREAM;
    else if (!strcmp(argv[1], "sanguine-tl"))
      o.backend = SR_SANGUINE;
    else if (strcmp(argv[1], "stateright-tl"))
      return 2;
  }
  if (argc > 2) {
    if (!strcmp(argv[2], "Tlc"))
      o.mode = SR_TLC;
    else if (strcmp(argv[2], "Terminal"))
      return 2;
  }
  long count = argc > 3 ? strtol(argv[3], NULL, 10) : 1;
  if (count < 1 || count > INT_MAX)
    return 2;
  int n = (int)count;
  if (argc > 4)
    o.states = strtoull(argv[4], NULL, 10);
  sr_model *m = sr_new(next, &n);
  sr_initial(m, "0");
  properties(m, &n);
  const sr_report *r = sr_check(m, o);
  if (!r)
    goto error;
  printf("%s %zu %zu %zu\n", r->backend, r->states, r->edges, r->depth);
  for (size_t i = 0; i < r->count; i++) {
    const sr_result *x = r->results + i;
    if (x->trace && sr_replay(m, o.mode, x->trace))
      goto error;
    printf("%s %s %s\n", x->name, x->verdict, x->reason);
  }
  sr_free(m);
  return 0;
error:
  fprintf(stderr, "%s\n", sr_error(m));
  sr_free(m);
  return 1;
}
