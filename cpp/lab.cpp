#include "stateright.hpp"
#include <algorithm>
#include <iostream>
#include <zlib.h>
using namespace stateright;
const vector<string> names = {"counter", "mutex",     "delivery", "election",
                              "commit",  "consensus", "framing",  "repair",
                              "graph",   "stress"};
bool majority(int bits) {
  int b = bits & 7;
  return b == 3 || b >= 5;
}
auto checksum(bool damaged) {
  return crc32(
      0, reinterpret_cast<const Bytef *>(damaged ? "commiu" : "commit"), 6);
}
void run(int lesson, int n, bool bug, sr_options opts) {
  auto safe = [=](int s) {
    switch (lesson) {
    case 0:
      return s <= 3;
    case 1:
      return s != 3;
    case 2:
      return s != 2;
    case 3:
      return !(majority(s) && majority(s >> 3));
    case 4:
      return ((s & 48) == 0 || (s & 192) == 0) &&
             ((s & 48) == 0 || (s & 3) == 3);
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
    default:
      throw std::invalid_argument("lesson");
    }
  };
  auto goal = [=](int s) {
    switch (lesson) {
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
    default:
      throw std::invalid_argument("lesson");
    }
  };
  auto successors = [=](int s) {
    vector<Transition<int>> row;
    auto emit = [&](const string &action, int target) {
      row.push_back({action, target});
    };
    switch (lesson) {
    case 0:
      // A fourth increment is an off-by-one fault.
      if (s < 3 || (bug && s == 3)) {
        emit("+increment", s + 1);
      }
      break;
    case 1:
      // Bits 0 and 1 are the critical-section occupants.
      if (s == 0 || (bug && s == 2)) {
        emit("enter A", s | 1);
      }
      if (s == 0 || (bug && s == 1)) {
        emit("+enter B", s | 2);
      }
      if ((s & 1) != 0) {
        emit("+leave A", s ^ 1);
      }
      if ((s & 2) != 0) {
        emit("leave B", s ^ 2);
      }
      break;
    case 2:
      // Lost packets leave the sender ready to retry.
      if (s == 0) {
        emit("drop", 0);
        emit("+deliver", 1);
        if (bug) {
          emit("accept stale ack", 2);
        }
      }
      break;
    case 3:
      // A and B have one vote bit per voter. A double vote can elect both.
      for (int i = 0; i < 3; i++) {
        if ((s & (9 << i)) == 0 || bug) {
          if ((s & (1 << i)) == 0) {
            emit("+vote A", s | (1 << i));
          }
          if ((s & (8 << i)) == 0) {
            emit("+vote B", s | (8 << i));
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
          emit("+forget decision", (s ^ 260) | 520);
        } else {
          emit("+recover log", (s ^ 256) | 512);
        }
      } else {
        if ((s & 512) == 0) {
          emit("crash", s | 256);
        }
        if ((s & 12) == 0) {
          for (int i = 0; i < 2; i++) {
            if ((s & (1 << i)) == 0) {
              emit("+prepare", s | (1 << i));
            }
          }
          if ((s & 3) == 3) {
            emit("+log commit", s | 4);
          }
          emit("+log abort", s | 8);
        } else {
          for (int i = 0; i < 2; i++) {
            if ((s & (80 << i)) == 0) {
              emit("lose decision", s);
              if ((s & 4) != 0) {
                emit("+commit", s | (16 << i));
              } else {
                emit("+abort", s | (64 << i));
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
            emit("+accept zero", s | (1 << i));
          }
          if ((s & (7 ^ (1 << i))) == 0 || bug) {
            emit("+prepare one", s | 512);
          } else {
            emit("+inherit zero", s | 256);
          }
        }
      } else {
        for (int i = 0; i < 3; i++) {
          if ((s & (8 << i)) == 0) {
            emit("+accept second", s | (8 << i));
          }
        }
      }
      if (majority(s) && (s & 64) == 0) {
        emit("+learn first", s | 64);
      }
      if (majority(s >> 3) && (s & 192) != 192) {
        if ((s & 256) != 0 && (s & 64) == 0) {
          emit("+learn zero", s | 64);
        }
        if ((s & 512) != 0 && (s & 128) == 0) {
          emit("+learn one", s | 128);
        }
      }
      break;
    case 6:
      // Stop-and-wait over a lossy link with a real CRC32 implementation.
      // Frame in flight 1, damaged 2, received 4, ack in flight 8, done 16,
      // wrong bytes delivered 32, partition 64, healed 128.
      if ((s & 16) == 0) {
        if ((s & 64) != 0) {
          emit("+heal link", (s ^ 64) | 128);
        } else {
          if ((s & 128) == 0) {
            emit("partition", s | 64);
          }
          if ((s & 8) != 0) {
            emit("drop ack", s ^ 8);
            emit("+receive ack", (s ^ 8) | 16);
          } else if ((s & 1) == 0) {
            emit("+send frame", s | 1);
          } else {
            emit("lose frame", s & 252);
            if ((s & 2) == 0) {
              emit("flip bit", s | 2);
            }
            if (bug || checksum((s & 2) != 0) == checksum(false)) {
              if ((s & 2) != 0) {
                emit("+deliver corrupt", (s & 252) | 44);
              } else {
                emit("+deliver and ack", (s & 252) | 12);
              }
            } else {
              emit("+reject CRC", s & 252);
            }
          }
        }
      }
      break;
    case 7:
      // The receiver must acknowledge retries without applying a write twice.
      if (s == 0) {
        emit("+apply", 1);
      }
      if (s == 1) {
        emit("+ack", 2);
        if (bug) {
          emit("apply duplicate", 3);
        } else {
          emit("resend ack", 1);
        }
      }
      break;
    case 8:
      for (int i = 0; i < 3; i++) {
        if ((n & (1 << (3 * s + i))) != 0) {
          if (i == 2) {
            emit("+goal", i);
          } else {
            emit("move", i);
          }
        }
      }
      break;
    case 9:
      // A bounded binary tree avoids deep recursion in the host.
      for (int i = 0; i < 2; i++) {
        if (2 * s + i + 1 < n) {
          emit("branch", 2 * s + i + 1);
        }
      }
      break;
    }
    return row;
  };
  Model<int> model({0}, successors, [](int s) { return std::to_string(s); });
  model.invariant("safe", safe);
  if (names[lesson] != "stress") {
    auto finish = model.atom("goal", goal).eventually();
    auto work = model.step(
        "work", [](int, const string &a, int) { return a[0] == '+'; });
    model.reachable("possible", goal);
    model.ltl("live", finish);
    model.ltl("weak", finish, {weak(work)});
    model.ltl("strong", finish, {strong(work)});
  }
  auto r = model.check(opts);
  auto g = r.complete.value();
  std::cout << n << " " << (opts.mode == SR_TLC ? "Tlc" : "Terminal") << " "
            << g.states << " " << g.edges << " " << g.depth;
  for (auto &x : r.results) {
    if (x.trace)
      model.replay(*x.trace, r.mode);
    std::cout << " " << x.name << "=" << x.verdict;
  }
  std::cout << std::endl;
}
int main(int argc, char **argv) try {
  string name = argc > 1 ? argv[1] : "counter";
  auto iter = std::find(names.begin(), names.end(), name);
  if (iter == names.end())
    return 2;
  int lesson = iter - names.begin();
  sr_options opts{};
  opts.backend = SR_BOTH;
  if (argc > 2) {
    string b = argv[2];
    if (b == "all")
      opts.backend = SR_ALL;
    else if (b == "stateright")
      opts.backend = SR_UPSTREAM;
    else if (b == "stateright-tl")
      opts.backend = SR_TL;
    else if (b == "sanguine-tl")
      opts.backend = SR_SANGUINE;
    else if (b != "both")
      return 2;
  }
  int n = argc > 3 ? std::stoi(argv[3]) : 0;
  if (name == "graph") {
    for (int i = 0; i < (n ? n : 512); i++)
      for (auto mode : {SR_TERMINAL, SR_TLC}) {
        opts.mode = mode;
        run(lesson, i, false, opts);
      }
  } else
    run(lesson, n, n == 1, opts);
} catch (const std::exception &e) {
  std::cerr << e.what() << "\n";
  return 1;
}
