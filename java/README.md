# Java 17+

Install a [checker](../README.md#start-with-one-library). Use Maven to install the library in your local repository, then declare `org.anrgusc:stateright:0.3.0` as a dependency. Gson 2.13.2 is transitive.

```sh
mvn -f java/pom.xml install
CP="java/target/stateright-0.3.0.jar:$HOME/.m2/repository/com/google/code/gson/gson/2.13.2/gson-2.13.2.jar"
java -cp "$CP" java/Channel.java stateright Terminal 4
```

The [public API](src/main/java/org/anrgusc/Stateright.java) uses records, generic types and lambdas. Use a record with deeply immutable fields for state. The optional third argument to `Model` is a key function. Keys must have stable `equals` and `hashCode`. Arrays compare by identity by default.

```java
import static org.anrgusc.Stateright.*;
import java.util.List;

class Retry {
    public static void main(String[] args) throws Exception {
        var m = new Model<Boolean>(List.of(false), s -> s ? List.of() :
            List.of(new Transition<>("drop", false), new Transition<>("ack", true)));
        var done = atom("done", (Boolean s) -> s);
        var ack = step("ack", (Boolean s, String a, Boolean t) -> a.equals("ack"));
        var r = m.check(new Options(Backend.TL), List.of(
            ltl("progress", done.eventually()),
            ltl("fair progress", done.eventually(), weak(ack))));
        for (var x : r.results()) {
            System.out.println(x.name() + " " + x.verdict() + " " + x.reason());
            if (x.trace() != null) m.replay(x.trace(), r.mode());
        }
    }
}
```

See [Channel.java](Channel.java) for `Backend.UPSTREAM`, `Mode.Tlc`, bounds and per-query fairness. `Options(backend, mode, limits, engine)` accepts a map from [limit names](../PROTOCOL.md#wire-contract) to positive longs, or zero to disable a bound. A null engine selects the backend executable on PATH.

Use `invariant`, `reachable` or `alwaysReachable` with a state predicate. Compose `atom` and `step` using `not`, `and`, `or`, `implies`, `next`, `always`, `eventually`, `until`, `weakUntil`, `release` and `leadsTo`. Pass the result to `ltl` followed by optional `weak` or `strong` step assumptions. A null `complete()` indicates partial exploration. Check each verdict. On execution failure the process is destroyed and the exception propagates.

## Compare the engines

The library defaults to Stateright-TL. Set `new Options(Backend.BOTH)` to compare TL and original Stateright. Install all three executables for this mode. See the [capability table](../README.md#select-a-backend), the [eight example protocols](../docs/) and [recording and replay](../docs/replay.md).
