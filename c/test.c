#include "stateright.h"
#include <assert.h>
#include <string.h>
static int next(void *ctx, const char *s, sr_row *row) {
  if (*(int *)ctx)
    return -1;
  if (strcmp(s, "0"))
    return 0;
  return sr_emit(row, "send Δ", "1") || sr_emit(row, "send Δ", "2");
}
static int target(void *ctx, const char *s) { return !strcmp(s, ctx); }
int main(void) {
  int broken = 0;
  sr_model *m = sr_new(next, &broken);
  sr_initial(m, "0");
  sr_initial(m, "0");
  sr_initial(m, "1");
  sr_query(m, "target", SR_REACH, sr_atom(m, "target", target, "2"), NULL, 0);
  sr_query(m, "missing", SR_REACH, sr_atom(m, "target", target, "3"), NULL, 0);
  for (int i = 0; i < 2; i++) {
    const sr_report *r = sr_check(m, (sr_options){.backend = (sr_backend)i});
    assert(r && r->states == 3 &&
           !strcmp(r->results[1].verdict, "Unreachable"));
    sr_trace t = *r->results[0].trace;
    assert(t.prefix_len == 1 && t.prefix[0].slot == 1);
    t.cycle = t.prefix;
    t.cycle_len = 1;
    t.prefix_len = 0;
    assert(sr_replay(m, SR_TERMINAL, &t));
    t.cycle = (sr_hop[]){{0, "send Δ", "2"}};
    assert(sr_replay(m, SR_TERMINAL, &t));
    t.start = "9";
    t.cycle_len = 0;
    assert(sr_replay(m, SR_TERMINAL, &t));
  }
  broken = 1;
  assert(!sr_check(m, (sr_options){0}));
  assert(strstr(sr_error(m), "callback"));
  assert(!sr_check(m, (sr_options){.engine = "missing-checker-7fd1"}));
  assert(sr_apply(m, SR_AND, 0, 999) == -1);
  assert(!sr_check(m, (sr_options){0}));
  sr_free(m);
}
