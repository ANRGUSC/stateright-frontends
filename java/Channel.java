import static org.anrgusc.Stateright.*;

import java.util.*;

public class Channel {
  public static void main(String[] args) throws Exception {
    Backend b = args.length > 0 ? Backend.parse(args[0]) : Backend.TL;
    Mode mode = args.length > 1 ? Mode.valueOf(args[1]) : Mode.Terminal;
    int n = args.length > 2 ? Integer.parseInt(args[2]) : 1;
    if (n < 1) throw new IllegalArgumentException("invalid count");
    long limit = args.length > 3 ? Long.parseLong(args[3]) : 0;
    var m =
        new Model<Integer>(
            List.of(0),
            i -> {
              if (i < 0) return List.of(new Transition<>("retry", -i - 1));
              if (i < n)
                return List.of(
                    new Transition<>("loss", -i - 1), new Transition<>("deliver", i + 1));
              return List.of();
            });
    var done = atom("done", (Integer i) -> i == n);
    var send = step("send", (Integer s, String a, Integer t) -> a.equals("deliver"));
    var either = done.or(done.not());
    var r =
        m.check(
            new Options(b, mode, Map.of("states", limit), null),
            List.of(
                invariant("safe", i -> Math.abs(i) <= n),
                reachable("backoff", i -> i < 0),
                invariant("lossless", i -> i >= 0),
                ltl("live", done.eventually()),
                ltl("weak", done.eventually(), weak(send)),
                ltl("strong", done.eventually(), strong(send)),
                ltl("response", done.not().leadsTo(done)),
                ltl("stable", done.always().eventually()),
                ltl("recurs", done.eventually().always()),
                ltl("first", send.next()),
                ltl("until", done.not().until(done)),
                ltl(
                    "operators",
                    either.weakUntil(done).and(done.release(either)).implies(either).always()),
                alwaysReachable("recover", i -> i == n)));
    var g = r.complete() == null ? new Stats(0, 0, 0) : r.complete();
    System.out.printf("%s %d %d %d%n", r.backend(), g.states(), g.edges(), g.depth());
    for (var x : r.results()) {
      if (x.trace() != null) m.replay(x.trace(), mode);
      System.out.println(x.name() + " " + x.verdict() + " " + x.reason());
    }
  }
}
