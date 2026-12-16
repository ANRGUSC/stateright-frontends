"""Independent comparison using stock TLC with explicit stuttering semantics."""

import subprocess, tempfile, itertools, sys
from pathlib import Path
from oracle import build, check, require


def tlc(jar, edges, fair, prop):
    relation = "{" + ",".join(f"<<{i},{j}>>" for i, j in edges) + "}"
    spec = r"""---- MODULE Trial ----
EXTENDS Naturals
VARIABLE x
Init == x = 0
Next == x' \in 0..1 /\ <<x,x'>> \in @REL@
Deliver == Next /\ x # 1 /\ x' = 1
Spec == Init /\ [][Next]_x @FAIR@
Safe == x # 1
Live == <>(x = 1)
====
""".replace("@REL@", relation).replace("@FAIR@", fair)
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "Trial.tla").write_text(spec)
        (Path(d) / "Trial.cfg").write_text("SPECIFICATION Spec\n" + prop + "\n")
        p = subprocess.run(
            [
                "java",
                "-XX:+UseParallelGC",
                "-Xmx256m",
                "-cp",
                jar,
                "tlc2.TLC",
                "-deadlock",
                "-workers",
                "1",
                "Trial",
            ],
            cwd=d,
            text=True,
            stdout=-1,
            stderr=-2,
            timeout=45,
        )
        if p.returncode == 0 and "No error has been found" in p.stdout:
            return "Verified"
        if p.returncode and (
            "Invariant Safe is violated" in p.stdout
            or "Temporal properties were violated" in p.stdout
        ):
            return "Violated"
        raise RuntimeError(p.stdout)


def main(jar):
    count = 0
    for mask in range(16):
        edges = [
            (i, j)
            for i, j in itertools.product(range(2), repeat=2)
            if mask & (1 << (2 * i + j))
        ]
        graph = [
            [(t, int(t == 1 and s != 1)) for s, t in edges if s == v] for v in range(2)
        ]
        for prop, fair, classes, index in [
            ("INVARIANT Safe", "", [], 0),
            ("PROPERTY Live", "", [], 2),
            ("PROPERTY Live", r"/\ WF_x(Deliver)", [(2, False)], 2),
            ("PROPERTY Live", r"/\ SF_x(Deliver)", [(2, True)], 2),
        ]:
            req, rows, _ = build(
                dict(
                    initial=[0], mode="Tlc", graph=graph, p=1, q=2, neg=0, fair=classes
                )
            )
            req["queries"] = [req["queries"][index]]
            verdict = tlc(jar, edges, fair, prop)
            for exe in ("stateright-engine", "stateright-upstream"):
                got = check(exe, req, rows)
                require(got == [verdict], (mask, exe, prop, fair, verdict, got))
            count += 1
    print(count, "TLC queries matched both Rust checkers")


if __name__ == "__main__":
    main(str(Path(sys.argv[1]).resolve()))
