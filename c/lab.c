#include "stateright.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>
static const char *names[] = {"counter", "mutex",     "delivery", "election",
                              "commit",  "consensus", "framing",  "repair",
                              "graph",   "stress"};
typedef struct {
  int lesson, n, bug;
} Config;
static int majority(int bits) {
  int b = bits & 7;
  return b == 3 || b >= 5;
}
static uLong checksum(int damaged) {
  return crc32(0, (const Bytef *)(damaged ? "commiu" : "commit"), 6);
}
static int safe(void *ctx, const char *key) {
  Config cfg = *(Config *)ctx;
  int n = cfg.n, s = atoi(key);
  switch (cfg.lesson) {
  case 0:
    return s <= 3;
  case 1:
    return s != 3;
  case 2:
    return s != 2;
  case 3:
    return !(majority(s) && majority(s >> 3));
  case 4:
    return ((s & 48) == 0 || (s & 192) == 0) && ((s & 48) == 0 || (s & 3) == 3);
  case 5:
    return !((s & 64) != 0 && (s & 128) != 0);
  case 6:
    return (s & 32) == 0;
  case 7:
    return s != 3;
  case 8:
    return s != 2;
  case 9:
    return s < n;
  }
  return -1;
}
static int goal(void *ctx, const char *key) {
  Config cfg = *(Config *)ctx;
  int n = cfg.n, s = atoi(key);
  switch (cfg.lesson) {
  case 0:
    return s == 3;
  case 1:
    return s == 2;
  case 2:
    return s == 1;
  case 3:
    return majority(s) || majority(s >> 3);
  case 4:
    return (s & 48) == 48 || (s & 192) == 192;
  case 5:
    return (s & 192) != 0;
  case 6:
    return (s & 16) != 0;
  case 7:
    return s == 2;
  case 8:
    return s == 2;
  case 9:
    return s == n - 1;
  }
  return -1;
}
static int emit(sr_row *row, const char *a, int t) {
  char key[32];
  snprintf(key, sizeof key, "%d", t);
  return sr_emit(row, a, key);
}
static int successors(void *ctx, const char *key, sr_row *row) {
  Config cfg = *(Config *)ctx;
  int bug = cfg.bug, n = cfg.n, s = atoi(key);
  switch (cfg.lesson) {
  case 0:
    // A fourth increment is an off-by-one fault.
    if (s < 3 || (bug && s == 3)) {
      if (emit(row, "+increment", s + 1))
        return -1;
    }
    break;
  case 1:
    // Bits 0 and 1 are the critical-section occupants.
    if (s == 0 || (bug && s == 2)) {
      if (emit(row, "enter A", s | 1))
        return -1;
    }
    if (s == 0 || (bug && s == 1)) {
      if (emit(row, "+enter B", s | 2))
        return -1;
    }
    if ((s & 1) != 0) {
      if (emit(row, "+leave A", s ^ 1))
        return -1;
    }
    if ((s & 2) != 0) {
      if (emit(row, "leave B", s ^ 2))
        return -1;
    }
    break;
  case 2:
    // Lost packets leave the sender ready to retry.
    if (s == 0) {
      if (emit(row, "drop", 0))
        return -1;
      if (emit(row, "+deliver", 1))
        return -1;
      if (bug) {
        if (emit(row, "accept stale ack", 2))
          return -1;
      }
    }
    break;
  case 3:
    // A and B have one vote bit per voter. A double vote can elect both.
    for (int i = 0; i < 3; i++) {
      if ((s & (9 << i)) == 0 || bug) {
        if ((s & (1 << i)) == 0) {
          if (emit(row, "+vote A", s | (1 << i)))
            return -1;
        }
        if ((s & (8 << i)) == 0) {
          if (emit(row, "+vote B", s | (8 << i)))
            return -1;
        }
      }
    }
    break;
  case 4:
    // Two-phase commit. Ready bits 1/2, durable decision 4/8.
    // Participants log commit at 16/32 or abort at 64/128.
    // The coordinator may crash once (256), then recover (512).
    if ((s & 256) != 0) {
      if (bug && (s & 4) != 0) {
        if (emit(row, "+forget decision", (s ^ 260) | 520))
          return -1;
      } else {
        if (emit(row, "+recover log", (s ^ 256) | 512))
          return -1;
      }
    } else {
      if ((s & 512) == 0) {
        if (emit(row, "crash", s | 256))
          return -1;
      }
      if ((s & 12) == 0) {
        for (int i = 0; i < 2; i++) {
          if ((s & (1 << i)) == 0) {
            if (emit(row, "+prepare", s | (1 << i)))
              return -1;
          }
        }
        if ((s & 3) == 3) {
          if (emit(row, "+log commit", s | 4))
            return -1;
        }
        if (emit(row, "+log abort", s | 8))
          return -1;
      } else {
        for (int i = 0; i < 2; i++) {
          if ((s & (80 << i)) == 0) {
            if (emit(row, "lose decision", s))
              return -1;
            if ((s & 4) != 0) {
              if (emit(row, "+commit", s | (16 << i)))
                return -1;
            } else {
              if (emit(row, "+abort", s | (64 << i)))
                return -1;
            }
          }
        }
      }
    }
    break;
  case 5:
    // Single-decree consensus. Two ballots, three acceptors.
    // Ballot 1 proposes zero. Ballot 2 reads one of three quorums,
    // then proposes one only if that quorum saw no accepted zero.
    // Low 3 bits retain ballot 1 history. Bits 3..5 count ballot 2.
    // Bits 6/7 are learned values, 8/9 identify the new proposal.
    if ((s & 768) == 0) {
      for (int i = 0; i < 3; i++) {
        if ((s & (1 << i)) == 0) {
          if (emit(row, "+accept zero", s | (1 << i)))
            return -1;
        }
        if ((s & (7 ^ (1 << i))) == 0 || bug) {
          if (emit(row, "+prepare one", s | 512))
            return -1;
        } else {
          if (emit(row, "+inherit zero", s | 256))
            return -1;
        }
      }
    } else {
      for (int i = 0; i < 3; i++) {
        if ((s & (8 << i)) == 0) {
          if (emit(row, "+accept second", s | (8 << i)))
            return -1;
        }
      }
    }
    if (majority(s) && (s & 64) == 0) {
      if (emit(row, "+learn first", s | 64))
        return -1;
    }
    if (majority(s >> 3) && (s & 192) != 192) {
      if ((s & 256) != 0 && (s & 64) == 0) {
        if (emit(row, "+learn zero", s | 64))
          return -1;
      }
      if ((s & 512) != 0 && (s & 128) == 0) {
        if (emit(row, "+learn one", s | 128))
          return -1;
      }
    }
    break;
  case 6:
    // Stop-and-wait over a lossy link with a real CRC32 implementation.
    // Frame in flight 1, damaged 2, received 4, ack in flight 8, done 16,
    // wrong bytes delivered 32, partition 64, healed 128.
    if ((s & 16) == 0) {
      if ((s & 64) != 0) {
        if (emit(row, "+heal link", (s ^ 64) | 128))
          return -1;
      } else {
        if ((s & 128) == 0) {
          if (emit(row, "partition", s | 64))
            return -1;
        }
        if ((s & 8) != 0) {
          if (emit(row, "drop ack", s ^ 8))
            return -1;
          if (emit(row, "+receive ack", (s ^ 8) | 16))
            return -1;
        } else if ((s & 1) == 0) {
          if (emit(row, "+send frame", s | 1))
            return -1;
        } else {
          if (emit(row, "lose frame", s & 252))
            return -1;
          if ((s & 2) == 0) {
            if (emit(row, "flip bit", s | 2))
              return -1;
          }
          if (bug || checksum((s & 2) != 0) == checksum(0)) {
            if ((s & 2) != 0) {
              if (emit(row, "+deliver corrupt", (s & 252) | 44))
                return -1;
            } else {
              if (emit(row, "+deliver and ack", (s & 252) | 12))
                return -1;
            }
          } else {
            if (emit(row, "+reject CRC", s & 252))
              return -1;
          }
        }
      }
    }
    break;
  case 7:
    // The receiver must acknowledge retries without applying a write twice.
    if (s == 0) {
      if (emit(row, "+apply", 1))
        return -1;
    }
    if (s == 1) {
      if (emit(row, "+ack", 2))
        return -1;
      if (bug) {
        if (emit(row, "apply duplicate", 3))
          return -1;
      } else {
        if (emit(row, "resend ack", 1))
          return -1;
      }
    }
    break;
  case 8:
    for (int i = 0; i < 3; i++) {
      if ((n & (1 << (3 * s + i))) != 0) {
        if (i == 2) {
          if (emit(row, "+goal", i))
            return -1;
        } else {
          if (emit(row, "move", i))
            return -1;
        }
      }
    }
    break;
  case 9:
    // A bounded binary tree avoids deep recursion in the host.
    for (int i = 0; i < 2; i++) {
      if (2 * s + i + 1 < n) {
        if (emit(row, "branch", 2 * s + i + 1))
          return -1;
      }
    }
    break;
  default:
    return -1;
  }
  return 0;
}
static int work(void *ctx, const char *s, const char *a, const char *t) {
  (void)ctx;
  (void)s;
  (void)t;
  return a[0] == '+';
}
static int run(Config cfg, sr_options opts) {
  sr_model *m = sr_new(successors, &cfg);
  sr_initial(m, "0");
  sr_query(m, "safe", SR_INVARIANT, sr_atom(m, "safe", safe, &cfg), NULL, 0);
  if (strcmp(names[cfg.lesson], "stress")) {
    sr_formula done = sr_atom(m, "goal", goal, &cfg),
               finish = sr_apply(m, SR_EVENTUALLY, done, 0);
    sr_formula action = sr_step(m, "work", work, NULL);
    sr_fair weak = {action, 0}, strong = {action, 1};
    sr_query(m, "possible", SR_REACH, done, NULL, 0);
    sr_query(m, "live", SR_LTL, finish, NULL, 0);
    sr_query(m, "weak", SR_LTL, finish, &weak, 1);
    sr_query(m, "strong", SR_LTL, finish, &strong, 1);
  }
  const sr_report *r = sr_check(m, opts);
  if (!r || !r->complete) {
    fprintf(stderr, "%s\n", sr_error(m));
    sr_free(m);
    return 1;
  }
  printf("%d %s %zu %zu %zu", cfg.n, opts.mode == SR_TLC ? "Tlc" : "Terminal",
         r->states, r->edges, r->depth);
  for (size_t i = 0; i < r->count; i++) {
    const sr_result *v = r->results + i;
    if (v->trace && sr_replay(m, opts.mode, v->trace)) {
      sr_free(m);
      return 1;
    }
    printf(" %s=%s", v->name, v->verdict);
  }
  puts("");
  sr_free(m);
  return 0;
}
int main(int argc, char **argv) {
  const char *lesson = argc > 1 ? argv[1] : "counter";
  int id = 0;
  while (id < 10 && strcmp(lesson, names[id]))
    ++id;
  if (id == 10)
    return 2;
  sr_options opts = {.backend = SR_BOTH};
  if (argc > 2) {
    if (!strcmp(argv[2], "all"))
      opts.backend = SR_ALL;
    else if (!strcmp(argv[2], "stateright"))
      opts.backend = SR_UPSTREAM;
    else if (!strcmp(argv[2], "stateright-tl"))
      opts.backend = SR_TL;
    else if (!strcmp(argv[2], "sanguine-tl"))
      opts.backend = SR_SANGUINE;
    else if (strcmp(argv[2], "both"))
      return 2;
  }
  int n = argc > 3 ? atoi(argv[3]) : 0;
  if (!strcmp(lesson, "graph")) {
    for (int i = 0; i < (n ? n : 512); i++)
      for (int j = 0; j < 2; j++) {
        opts.mode = (sr_mode)j;
        if (run((Config){id, i, 0}, opts))
          return 1;
      }
    return 0;
  }
  return run((Config){id, n, n == 1}, opts);
}
