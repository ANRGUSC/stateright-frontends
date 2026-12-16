import static org.anrgusc.Stateright.*;

import java.util.List;

public class Checks {
  record State(int id) {}

  static void expectFailure(Runnable f) {
    try {
      f.run();
      throw new AssertionError("bad replay accepted");
    } catch (IllegalArgumentException expected) {
    }
  }

  public static void main(String[] args) throws Exception {
    var m =
        new Model<State>(
            List.of(new State(0), new State(0), new State(1)),
            s ->
                s.id == 0
                    ? List.of(
                        new Transition<>("send Δ", new State(1)),
                        new Transition<>("send Δ", new State(2)))
                    : List.of(),
            State::id);
    for (var backend : Backend.values()) {
      var r =
          m.check(
              new Options(backend),
              List.of(reachable("target", s -> s.id == 2), reachable("missing", s -> s.id == 3)));
      var t = r.results().get(0).trace();
      if (r.complete().states() != 3
          || t.prefix().get(0).slot() != 1
          || r.results().get(1).verdict() != Verdict.Unreachable) throw new AssertionError();
      expectFailure(
          () -> m.replay(new Trace<>(new State(9), t.prefix(), List.of()), Mode.Terminal));
      expectFailure(() -> m.replay(new Trace<>(t.start(), List.of(), t.prefix()), Mode.Terminal));
      expectFailure(
          () ->
              m.replay(
                  new Trace<>(t.start(), List.of(new Hop<>(0, "send Δ", new State(2))), List.of()),
                  Mode.Terminal));
    }
    try {
      new Model<Integer>(
              List.of(0),
              s -> {
                throw new ArithmeticException();
              })
          .check(new Options(Backend.TL), List.of(invariant("ok", s -> true)));
      throw new AssertionError();
    } catch (ArithmeticException expected) {
    }
  }
}
