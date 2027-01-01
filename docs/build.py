"""Build static, offline-capable documentation from the examples and their test oracle."""

import json, os, re, shutil, subprocess, sys, tempfile, textwrap
from html import escape, unescape
from pathlib import Path
from urllib.parse import urljoin
import markdown
from pygments.formatters import HtmlFormatter
from lessons import LANGUAGES, LESSONS

root = Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0, str(root / "tests"))
from labs import LESSONS as EXPECT, verify
from inspect_trace import html, validate

repo = "https://github.com/ANRGUSC/stateright-frontends"
source = repo + "/blob/main/"
site = Path("site")
site.mkdir(exist_ok=True)
pages = {}
titles = {}
search = []
if list(EXPECT) != list(LESSONS):
    raise ValueError("Update the documentation to match lesson order")


def read(f):
    return Path(f).read_text(encoding="utf-8")


def write(f, s):
    (site / f).write_text(s, encoding="utf-8")


def md(text):
    return markdown.markdown(
        text,
        extensions=["fenced_code", "tables", "toc", "codehilite", "sane_lists"],
        extension_configs={"codehilite": {"guess_lang": False}},
    )


def code(lang, s):
    return md("```" + lang + "\n" + textwrap.dedent(s).strip() + "\n```")


def local(f):
    """Render package docs and rebase repository links relative to their originals."""
    text = read(f).split("\n", 1)[1]

    def resolve(m):
        href = m[1]
        if ":" in href or href.startswith("#"):
            return m[0]
        return "](" + urljoin(source + str(f), href) + ")"

    return md(re.sub(r"\]\(([^)]+)\)", resolve, text))


def link(slug, title, attr=""):
    return f'<a href="{slug}.html" {attr}>{escape(title)}</a>'


def tabs(lang, suffix=""):
    return (
        '<nav class="switch" aria-label="Switch language">'
        + "".join(
            link(l + suffix, v[0], 'aria-current="page"' if l == lang else "")
            for l, v in LANGUAGES.items()
        )
        + (
            "".join(
                link(slug, title, 'aria-current="page"' if lang == slug else "")
                for slug, title in [("blood", "Blood"), ("rattle", "Rattle")]
            )
            if not suffix
            else ""
        )
        + "</nav>"
    )


def toc(lang):
    return (
        '<ol class="lessons">'
        + "".join(
            f'<li>{link(lang+"-"+k,v[0])}<small>{escape(v[1])}</small></li>'
            for k, v in LESSONS.items()
        )
        + "</ol>"
    )


def add(slug, title, body, section="Guide", lang=None):
    pages[slug] = (title, body, section, lang)
    titles[slug] = title
    content = " ".join(
        unescape(
            re.sub(r"<[^>]+>", " ", re.sub("<pre>.*?</pre>", " ", body, flags=re.S))
        ).split()
    )
    search.append(
        [
            title + (" · " + LANGUAGES[lang][0] if lang else ""),
            slug + ".html",
            content[:5500],
        ]
    )


def parts(lang, k, s, begin, end):
    idx = list(LESSONS).index(k)
    if lang == "python":
        tag = r'^(?: +)(?:el)?if lesson == "(\w+)":'
    else:
        tag = r'^\s*case "?(\w+)"?:'
    matches = list(re.finditer(tag, s, re.M))
    blocks = [
        s[m.start() : n.start()]
        for m, n in zip(matches, matches[1:])
        if m[1] in (str(idx), k)
    ]
    if len(blocks) != 3:
        raise ValueError((lang, k, len(blocks)))
    start = s.rfind("\n", 0, s.index(begin)) + 1
    batch = s[start : s.index(end, start)].rstrip()
    if batch.endswith("\n}"):
        batch = batch[:-1]
    if lang == "java":
        batch = batch.removesuffix("\n  }")
    return [code(lang, snippet) for snippet in blocks + [batch]]


def trace(k, bug):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "run.json"
        line = subprocess.check_output(
            [sys.executable, "python/lab.py", k, "both", str(bug)],
            text=True,
            timeout=30,
            env=dict(os.environ, SR_RECORD=str(f)),
        )
        verify(line, bug, "Terminal", EXPECT[k][bug])
        data = json.loads(read(f))
        validate(data)
        return data


def results(k):
    out = "| Variant | States | Edges | Depth | Safe | Possible | Live | Weak | Strong |\n|---|---:|---:|---:|---|---|---|---|---|\n"
    for name, (n, e, d, answers) in zip(["Intact", "Fault"], EXPECT[k]):
        vs = " | ".join(
            dict(V="Verified", W="Witness", X="Violated")[a] for a in answers
        )
        out += f"| {name} | {n} | {e} | {d} | {vs} |\n"
    return md(out)


def examples():
    for k in LESSONS:
        data = trace(k, 1)
        write("trace-" + k + ".html", html(data))
        if k == "commit":
            write("explorer.html", html(data))
        hops = data["tl"]["results"][0]["trace"]["prefix"]
        sequence = " → ".join(x["action"] for x in hops)
        for lang, (name, file, prepare, cmd, begin, end) in LANGUAGES.items():
            n = list(LESSONS).index(k) + 1
            title, goal, explanation, fault, exercise = LESSONS[k]
            safe, progress, actions, queries = parts(lang, k, read(file), begin, end)
            commands = "\n".join(
                line
                for line in (prepare, f"{cmd} {k} both 0", f"{cmd} {k} both 1")
                if line
            )
            body = tabs(lang, "-" + k) + f'<p class="lead">{escape(goal)}</p>'
            body += md(
                f"Run from the repository root after [setting up {name}]({lang}.html). The final argument selects the intact model (`0`) or a deliberate fault (`1`). Replace `both` with `stateright-tl` or `stateright` to select one engine."
            )
            body += code("sh", commands)
            body += md(
                "## Read the results\n\nThe first three counts describe the completed graph. Depth is the longest shortest path from a start state. All examples here use Terminal completion."
            )
            body += results(k)
            body += md(
                "**Safe** checks every reachable state. **Possible** asks for one path to the goal. **Live** asks whether every execution reaches the goal. **Weak** and **Strong** repeat the last question with fairness on the group of real actions whose names start with `+`."
            )
            body += md("## Model the choices\n\n" + explanation)
            body += (
                actions
                + md("### Safety predicate")
                + safe
                + md("### Progress goal")
                + progress
            )
            body += (
                "<details><summary>Build the property batch and replay traces</summary>"
                + queries
                + "</details>"
            )
            body += f'<p><a href="{source+file}">Full {escape(name)} source →</a></p>'
            body += md("## Inspect the failure\n\n" + fault)
            body += (
                f'<div class="callout"><small>ONE VIOLATING PREFIX</small><p>{escape(sequence)}</p>'
                + link("trace-" + k, "Step through this trace →")
                + "</div>"
            )
            body += md("## Try a change\n\n" + exercise)
            if n < 8:
                key = list(LESSONS)[n]
                body += (
                    '<p class="next">'
                    + link(lang + "-" + key, "Next · " + LESSONS[key][0] + " →")
                    + "</p>"
                )
            else:
                body += (
                    '<p class="next">'
                    + link("raft", "Case study · Upgrade a Raft cluster →")
                    + "</p>"
                )
            add(lang + "-" + k, title, body, f"Lesson {n:02} / 08 · {name}", lang)


def language_pages():
    for lang, (name, *_) in LANGUAGES.items():
        body = tabs(lang) + md(
            "Start with [the engine setup](install.html), then use the library in a project of your own. All commands on this page assume the repository root unless stated otherwise."
        )
        if lang == "python":
            body += md(
                "### Checking existing coroutines?\n\n"
                "[Try the asyncio guide](asyncio.html) on CPython 3.11–3.13. "
                "The lost-update example runs without a checker executable."
            )
        body += "<h2>Eight experiments</h2>" + toc(lang)
        body += "<h2>Installation and API</h2>" + local(lang + "/README.md")
        if lang == "javascript":
            body += md(
                "## TypeScript with immutable state\n\nThe shared runtime ships type declarations. Compile this example using the strict command above."
            ) + code("ts", read("javascript/retry.ts"))
        add(lang, name, body, "Language guide", lang)


def rattle_page():
    body = tabs("rattle")
    body += md(
        "The Rattle worker adapter uses the same checkers and Python property "
        "API as the other frontends. It is an experimental source-checkout "
        "integration with its own examples and conformance tests."
    )
    body += md("[Case study · How a fully written HTTP response disappeared in a Rattle implementation](rattle/case-studies/rattle-http1/index.html)")
    body += local("rattle/README.md")
    body += md("## Inspect the channel transition function")
    body += code("rust", read("rattle/channel.rt"))
    body += md(
        "The executable provides one initial state or a list of possible "
        "successors. The Python harness defines properties and replays the "
        "checker reports. Review the "
        f"[driver]({source}rattle/channel.py) and "
        f"[mailbox replay]({source}rattle/mailbox.py)."
    )
    add("rattle", "Rattle frontend", body, "Experimental language guide")


CASE_STUDIES = [
    ("raft.html", "Mixed-version Raft",
     "Model a rolling upgrade across two versions of etcd Raft."),
    ("rattle/case-studies/rattle-http1/index.html", "Rattle HTTP/1.1",
     "Study end-to-end response delivery across locally verified engines."),
    ("rattle-raft.html", "Rattle Raft",
     "Use a finite model to study distributed safety and progress."),
    ("kafka-envoy.html", "Kafka and Envoy",
     "See why a detected wrong-broker connection still timed out, and how route repair restored a pending write."),
    ("react.html", "React stale response",
     "Check an asynchronous interface and its response-ordering guarantee."),
]


CONTRACTS = {
    "evm": ("Solidity", "Ethereum EVM · Payable calls, events and reverts"),
    "soroban": ("Soroban (Rust)", "Stellar · Native Rust and compiled Wasm"),
    "move": ("Aptos Move", "Local ledger · Signed transactions and rollback"),
    "sui": ("Sui Move", "Object ownership · Transfers and shared objects"),
}


def home():
    contracts = "".join(
        f'<a href="{slug}.html"><strong>{name}</strong>'
        f'<small>{description} <span>→</span></small></a>'
        for slug, (name, description) in CONTRACTS.items()
    )
    study_cards = "".join(
        f'<a href="{href}"><strong>{escape(title)}</strong>'
        f'<small>{escape(description)} <span>→</span></small></a>'
        for href, title, description in CASE_STUDIES
    )
    cards = "".join(
        f'<a href="{k}.html"><strong>{LANGUAGES[k][0]}</strong><small>{req} <span>→</span></small></a>'
        for k, req in [
            ("go", "Go 1.23+"),
            ("c", "C11 · json-c"),
            ("cpp", "C++17 · json-c"),
            ("java", "JDK 17+"),
            ("python", "Python 3.10+"),
            ("javascript", "Node.js · ESM"),
        ]
    )
    return f"""<section class="hero"><div><small>ANRG USC &nbsp; / &nbsp; MODEL CHECKING</small>
    <h1>Can a packet get<br>lost forever?</h1>
    <p>Write a protocol in Go, C, C++, Java, Python, JavaScript or TypeScript. Explore every choice in a finite model, compare two checkers and replay executions. Experimental frontends also cover Blood, Rattle, TLA+ specifications and smart contracts.</p>
    <div class="actions">{link("install","Get started →",'class="primary"')}{link("trace-delivery","Explore a trace")}<a href="#case-studies">Case studies</a><a href="#smart-contracts">Smart contracts</a></div></div>
    <div class="figure">{read("docs/link.svg")}<small>EXAMPLE 03 &nbsp; / &nbsp; LOSSY DELIVERY</small>
    <div>Eventually delivered <b class="bad">Violated</b></div>
    <div>With fair delivery <b>Verified</b></div></div></section>
    <h2 id="case-studies">Case studies</h2><p>Explore how model checking complements implementation testing in real-world systems.</p>
    <section class="cards" aria-labelledby="case-studies">{study_cards}</section>
    <h2 id="general-purpose-languages">General-purpose languages</h2><p>Follow eight runnable experiments in any of the six client libraries.</p>
    <section class="cards" aria-labelledby="general-purpose-languages">{cards}</section>
    <h2 id="python-asyncio">Can two coroutines lose an update?</h2>
    <p>Run existing Python asyncio code under different I/O and timer schedules.
    Replay a failing assertion, compare arbitrary and deadline-ordered timers, or check
    whether a lock can starve a client. Start with CPython 3.11–3.13.</p>
    <div class="actions">{link("asyncio","Try the asyncio examples →",'class="primary"')}</div>
    <h2 id="experimental-frontends">Experimental language and specification frontends</h2>
    <section class="cards" aria-labelledby="experimental-frontends">
    <a href="blood.html"><strong>Blood</strong><small>Native verify models · Multi-step recovery <span>→</span></small></a>
    <a href="rattle.html"><strong>Rattle</strong><small>Native workers · Python adapter <span>→</span></small></a>
    <a href="tla.html"><strong>TLA+</strong><small>Existing specifications · Stateright-TL <span>→</span></small></a>
    </section>
    <h2 id="smart-contracts">Smart contracts</h2>
    <p>Can an auction settle while a bidder is still owed a refund? Explore this and other
    questions in 16 bounded escrow, token, auction and multisig examples.
    Each experimental frontend works with Stateright and Stateright-TL.</p>
    <section class="cards contracts" aria-labelledby="smart-contracts">{contracts}</section>
    <h2>Where to go next</h2><section class="further">
    <div>{link("guide","Design a finite model")}<p>Choose the right state, expose failure scenarios and decide when fairness is justified.</p></div>
    <div>{link("raft","Upgrade a Raft cluster")}<p>Watch two versions of etcd Raft exchange messages and find a rollout that blocks a write.</p></div>
    <div>{link("testing","Test the checkers")}<p>Compare the engines against an independent graph oracle, TLC and injected faults.</p></div></section>"""


nav = [
    ("Learn", ["install", "guide", "backends", "sanguine", "replay"]),
    ("Case studies", None),
    ("Languages", ["go", "c", "cpp", "java", "python", "javascript"]),
    ("Experimental frontends", ["blood", "rattle", "tla"]),
    ("Smart contracts", list(CONTRACTS)),
    ("Faults and contracts", ["discovery", "faults", "histories", "raftfaults", "prepare-vote"]),
    ("Reference", ["testing", "performance", "wire", "troubleshooting"]),
]


def render():
    for slug, (title, body, section, lang) in pages.items():
        items = ""
        for category, keys in nav:
            items += f"<h4>{category}</h4>"
            if keys is None:
                for href, label, _ in CASE_STUDIES:
                    current = ' aria-current="page"' if href == slug + ".html" else ""
                    items += f'<a href="{href}"{current}>{escape(label)}</a>'
                continue
            for key in keys:
                items += link(
                    key, titles[key], 'aria-current="page"' if slug == key else ""
                )
                if key == lang:
                    items += (
                        '<div class="sub">'
                        + "".join(
                            link(
                                lang + "-" + k,
                                v[0],
                                'aria-current="page"' if slug == lang + "-" + k else "",
                            )
                            for k, v in LESSONS.items()
                        )
                        + "</div>"
                    )
        content = (
            body
            if slug == "index"
            else f"<small>{escape(section.upper())}</small><h1>{escape(title)}</h1>"
            + body
        )
        article = content.replace("<table>", '<div class="scroll"><table>').replace(
            "</table>", "</table></div>"
        )
        write(
            slug + ".html",
            f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>{escape(title)}{" · "+LANGUAGES[lang][0] if lang else ""} | Stateright Frontends</title>
        <link rel="stylesheet" href="style.css"><script src="search.js" defer></script><script src="ui.js" defer></script></head>
        <body><header><div><button aria-controls="menu" aria-expanded="false" id="toggle" aria-label="Toggle menu">☰</button>
        <a class="brand" href="index.html"><i>↻</i> Stateright <span>Frontends</span></a>
        <div id="search"><input id="q" type="search" placeholder="Search guides and examples" aria-label="Search documentation" autocomplete="off"><div id="hits" hidden></div></div>
        <a class="git" href="{repo}">GitHub →</a></div></header>
        <div class="layout"><aside id="menu">{items}</aside><main>{article}<footer>Stateright Frontends &nbsp; / &nbsp; ANRG USC &nbsp; · &nbsp; <a href="LICENSE.txt">BSD-3-Clause</a> &nbsp; · &nbsp; <a href="{repo}/issues">Report an issue</a></footer></main></div></body></html>""",
        )
    write(
        "style.css",
        read("docs/style.css")
        + "\n"
        + HtmlFormatter(style="friendly").get_style_defs(".codehilite"),
    )
    story = site / "rattle/case-studies/rattle-http1"
    story.mkdir(parents=True, exist_ok=True)
    shutil.copy2("docs/rattle-http1.html", story / "index.html")
    shutil.copy2("docs/ui.js", site)
    shutil.copy2("LICENSE", site / "LICENSE.txt")
    write("search.js", "const entries = " + json.dumps(search))
    for path in site.glob("*.html"):
        for ref in re.findall(r'(?:href|src)="([^"]+)"', read(path)):
            if (
                not ref.startswith(("#", "https:", "http:"))
                and not (site / ref.split("#")[0]).is_file()
            ):
                raise RuntimeError((path, ref))
    print(
        f"Built {len(pages)} searchable pages and 8 example viewers. Internal targets exist."
    )


if __name__ == "__main__":
    add("index", "Home", home())
    for slug, title in [
        ("install", "Installation"),
        ("guide", "Modeling a protocol"),
        ("sanguine", "Sanguine-TL backend"),
        ("replay", "Replay a failure"),
        ("troubleshooting", "Troubleshooting"),
    ]:
        body = read("docs/" + slug + ".md").split("\n", 1)[1]
        add(slug, title, md(body.replace("](sanguine.md)", "](sanguine.html)")))
    readme = read("README.md")
    add(
        "backends",
        "Switch checkers",
        md(
            readme.split("## Select a backend")[1]
            .split("## Design the harness")[0]
            .replace("engine-upstream/README.md", source + "engine-upstream/README.md")
            .replace("docs/sanguine.md", "sanguine.html")
        ),
    )
    for slug, title, file in [
        ("raft", "Raft rolling upgrade", "go/examples/raft/README.md"),
        ("react", "React stale response", "examples/react/README.md"),
        ("rattle-raft", "Evaluating a Rattle Raft implementation", "docs/rattle-raft.md"),
        ("kafka-envoy", "Kafka detected the wrong broker. Why did the write still fail?", "docs/kafka-envoy.md"),
        ("discovery", "Choosing properties", "docs/discovery.md"),
        ("asyncio", "Real asyncio code", "docs/asyncio.md"),
        ("faults", "Fault campaigns", "docs/faults.md"),
        ("histories", "Client histories", "docs/histories.md"),
        ("raftfaults", "Raft partitions", "go/examples/raftfaults/README.md"),
        ("prepare-vote", "Prepare and vote", "examples/prepare-vote/README.md"),
        ("testing", "Validation and CI", "tests/README.md"),
        ("performance", "Time and memory", "benchmarks/README.md"),
        ("wire", "Wire protocol", "PROTOCOL.md"),
    ]:
        add(
            slug, title, local(file),
            "Case study" if slug in ("raft", "react", "rattle-raft", "kafka-envoy") else "Reference",
        )
    language_pages()
    add("blood", "Blood frontend", tabs("blood") + local("blood/README.md"), "Experimental language guide")
    rattle_page()
    add(
        "tla", "TLA+ specifications",
        md("The experimental TLA+ frontend checks existing specifications with Stateright-TL, including CTL* queries. "
           "It is a standalone tool from the source checkout, separate from the six general-purpose client libraries. "
           f"See the [source guide]({repo}/tree/main/tla) for supported syntax, setup and scope."),
        "Experimental specification frontend",
    )
    for slug, (name, _) in CONTRACTS.items():
        intro = md(
            "[Install both checkers](install.html) · "
            f"[Browse the source]({repo}/tree/main/{slug}) · "
            "[All smart contracts](index.html#smart-contracts)"
        )
        add(slug, name, intro + local(f"{slug}/README.md"), "Experimental smart contract frontend")
    examples()
    render()
