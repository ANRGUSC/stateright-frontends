import static org.anrgusc.Stateright.*;

import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.zip.CRC32;

public record Lab(String lesson, int n, boolean bug) {
  static boolean majority(int bits) {
    return Integer.bitCount(bits & 7) >= 2;
  }

  static long checksum(boolean damaged) {
    var crc = new CRC32();
    crc.update((damaged ? "commiu" : "commit").getBytes(StandardCharsets.US_ASCII));
    return crc.getValue();
  }

  boolean safe(int s) {
    switch (lesson) {
      case "counter":
        return s <= 3;
      case "mutex":
        return s != 3;
      case "delivery":
        return s != 2;
      case "election":
        return !(majority(s) && majority(s >> 3));
      case "commit":
        return ((s & 48) == 0 || (s & 192) == 0) && ((s & 48) == 0 || (s & 3) == 3);
      case "consensus":
        return !((s & 64) != 0 && (s & 128) != 0);
      case "framing":
        return (s & 32) == 0;
      case "repair":
        return s != 3;
      case "graph":
        return s != 2;
      case "stress":
        return s < n;
      default:
        throw new IllegalArgumentException(lesson);
    }
  }

  boolean goal(int s) {
    switch (lesson) {
      case "counter":
        return s == 3;
      case "mutex":
        return s == 2;
      case "delivery":
        return s == 1;
      case "election":
        return majority(s) || majority(s >> 3);
      case "commit":
        return (s & 48) == 48 || (s & 192) == 192;
      case "consensus":
        return (s & 192) != 0;
      case "framing":
        return (s & 16) != 0;
      case "repair":
        return s == 2;
      case "graph":
        return s == 2;
      case "stress":
        return s == n - 1;
      default:
        throw new IllegalArgumentException(lesson);
    }
  }

  List<Transition<Integer>> successors(int s) {
    var row = new ArrayList<Transition<Integer>>();
    java.util.function.BiConsumer<String, Integer> emit = (a, t) -> row.add(new Transition<>(a, t));
    switch (lesson) {
      case "counter":
        // A fourth increment is an off-by-one fault.
        if (s < 3 || (bug && s == 3)) {
          emit.accept("+increment", s + 1);
        }
        break;
      case "mutex":
        // Bits 0 and 1 are the critical-section occupants.
        if (s == 0 || (bug && s == 2)) {
          emit.accept("enter A", s | 1);
        }
        if (s == 0 || (bug && s == 1)) {
          emit.accept("+enter B", s | 2);
        }
        if ((s & 1) != 0) {
          emit.accept("+leave A", s ^ 1);
        }
        if ((s & 2) != 0) {
          emit.accept("leave B", s ^ 2);
        }
        break;
      case "delivery":
        // Lost packets leave the sender ready to retry.
        if (s == 0) {
          emit.accept("drop", 0);
          emit.accept("+deliver", 1);
          if (bug) {
            emit.accept("accept stale ack", 2);
          }
        }
        break;
      case "election":
        // A and B have one vote bit per voter. A double vote can elect both.
        for (int i = 0; i < 3; i++) {
          if ((s & (9 << i)) == 0 || bug) {
            if ((s & (1 << i)) == 0) {
              emit.accept("+vote A", s | (1 << i));
            }
            if ((s & (8 << i)) == 0) {
              emit.accept("+vote B", s | (8 << i));
            }
          }
        }
        break;
      case "commit":
        // Two-phase commit. Ready bits 1/2, durable decision 4/8.
        // Participants log commit at 16/32 or abort at 64/128.
        // The coordinator may crash once (256), then recover (512).
        if ((s & 256) != 0) {
          if (bug && (s & 4) != 0) {
            emit.accept("+forget decision", (s ^ 260) | 520);
          } else {
            emit.accept("+recover log", (s ^ 256) | 512);
          }
        } else {
          if ((s & 512) == 0) {
            emit.accept("crash", s | 256);
          }
          if ((s & 12) == 0) {
            for (int i = 0; i < 2; i++) {
              if ((s & (1 << i)) == 0) {
                emit.accept("+prepare", s | (1 << i));
              }
            }
            if ((s & 3) == 3) {
              emit.accept("+log commit", s | 4);
            }
            emit.accept("+log abort", s | 8);
          } else {
            for (int i = 0; i < 2; i++) {
              if ((s & (80 << i)) == 0) {
                emit.accept("lose decision", s);
                if ((s & 4) != 0) {
                  emit.accept("+commit", s | (16 << i));
                } else {
                  emit.accept("+abort", s | (64 << i));
                }
              }
            }
          }
        }
        break;
      case "consensus":
        // Single-decree consensus. Two ballots, three acceptors.
        // Ballot 1 proposes zero. Ballot 2 reads one of three quorums,
        // then proposes one only if that quorum saw no accepted zero.
        // Low 3 bits retain ballot 1 history. Bits 3..5 count ballot 2.
        // Bits 6/7 are learned values, 8/9 identify the new proposal.
        if ((s & 768) == 0) {
          for (int i = 0; i < 3; i++) {
            if ((s & (1 << i)) == 0) {
              emit.accept("+accept zero", s | (1 << i));
            }
            if ((s & (7 ^ (1 << i))) == 0 || bug) {
              emit.accept("+prepare one", s | 512);
            } else {
              emit.accept("+inherit zero", s | 256);
            }
          }
        } else {
          for (int i = 0; i < 3; i++) {
            if ((s & (8 << i)) == 0) {
              emit.accept("+accept second", s | (8 << i));
            }
          }
        }
        if (majority(s) && (s & 64) == 0) {
          emit.accept("+learn first", s | 64);
        }
        if (majority(s >> 3) && (s & 192) != 192) {
          if ((s & 256) != 0 && (s & 64) == 0) {
            emit.accept("+learn zero", s | 64);
          }
          if ((s & 512) != 0 && (s & 128) == 0) {
            emit.accept("+learn one", s | 128);
          }
        }
        break;
      case "framing":
        // Stop-and-wait over a lossy link with a real CRC32 implementation.
        // Frame in flight 1, damaged 2, received 4, ack in flight 8, done 16,
        // wrong bytes delivered 32, partition 64, healed 128.
        if ((s & 16) == 0) {
          if ((s & 64) != 0) {
            emit.accept("+heal link", (s ^ 64) | 128);
          } else {
            if ((s & 128) == 0) {
              emit.accept("partition", s | 64);
            }
            if ((s & 8) != 0) {
              emit.accept("drop ack", s ^ 8);
              emit.accept("+receive ack", (s ^ 8) | 16);
            } else if ((s & 1) == 0) {
              emit.accept("+send frame", s | 1);
            } else {
              emit.accept("lose frame", s & 252);
              if ((s & 2) == 0) {
                emit.accept("flip bit", s | 2);
              }
              if (bug || checksum((s & 2) != 0) == checksum(false)) {
                if ((s & 2) != 0) {
                  emit.accept("+deliver corrupt", (s & 252) | 44);
                } else {
                  emit.accept("+deliver and ack", (s & 252) | 12);
                }
              } else {
                emit.accept("+reject CRC", s & 252);
              }
            }
          }
        }
        break;
      case "repair":
        // The receiver must acknowledge retries without applying a write twice.
        if (s == 0) {
          emit.accept("+apply", 1);
        }
        if (s == 1) {
          emit.accept("+ack", 2);
          if (bug) {
            emit.accept("apply duplicate", 3);
          } else {
            emit.accept("resend ack", 1);
          }
        }
        break;
      case "graph":
        for (int i = 0; i < 3; i++) {
          if ((n & (1 << (3 * s + i))) != 0) {
            if (i == 2) {
              emit.accept("+goal", i);
            } else {
              emit.accept("move", i);
            }
          }
        }
        break;
      case "stress":
        // A bounded binary tree avoids deep recursion in the host.
        for (int i = 0; i < 2; i++) {
          if (2 * s + i + 1 < n) {
            emit.accept("branch", 2 * s + i + 1);
          }
        }
        break;
    }
    return row;
  }

  void run(Backend b, Mode mode) throws Exception {
    var m = new Model<Integer>(List.of(0), this::successors);
    var props = new ArrayList<Property<Integer>>();
    props.add(invariant("safe", this::safe));
    if (!lesson.equals("stress")) {
      var finish = atom("goal", this::goal).eventually();
      var work = step("work", (Integer s, String a, Integer t) -> a.startsWith("+"));
      props.addAll(
          List.of(
              reachable("possible", this::goal),
              ltl("live", finish),
              ltl("weak", finish, weak(work)),
              ltl("strong", finish, strong(work))));
    }
    var r = m.check(new Options(b, mode, Map.of(), null), props);
    var g = r.complete();
    StringBuilder out =
        new StringBuilder(n + " " + mode + " " + g.states() + " " + g.edges() + " " + g.depth());
    for (var x : r.results()) {
      if (x.trace() != null) m.replay(x.trace(), mode);
      out.append(" ").append(x.name()).append("=").append(x.verdict());
    }
    System.out.println(out);
  }

  public static void main(String[] args) throws Exception {
    String lesson = args.length > 0 ? args[0] : "counter";
    Backend b = args.length > 1 ? Backend.parse(args[1]) : Backend.BOTH;
    int n = args.length > 2 ? Integer.parseInt(args[2]) : 0;
    if (lesson.equals("graph")) {
      for (int i = 0; i < (n == 0 ? 512 : n); i++)
        for (Mode mode : Mode.values()) new Lab(lesson, i, false).run(b, mode);
    } else new Lab(lesson, n, n == 1).run(b, Mode.Terminal);
  }
}
