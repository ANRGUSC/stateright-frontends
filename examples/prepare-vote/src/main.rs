//! Bounded prepare/vote model. Export the complete graph or fail before writing any row.
mod handler;

use std::{collections::HashMap, env, io::Write, panic::catch_unwind};

const C: usize = 3;
const ALL: u8 = 7;
const NAMES: [char; 4] = ['P', 'Q', 'R', 'C'];

#[derive(Clone, Copy, Hash, Eq, PartialEq)]
#[cfg_attr(not(espnow), derive(Default))]
struct Node {
    started: bool,
    votes: [Option<bool>; 3],
    decision: Option<bool>,
}

#[derive(Clone, Copy, Hash, Eq, PartialEq, Ord, PartialOrd, Debug)]
enum Packet {
    Start,
    Prepare(usize),
    Vote(usize, bool),
    Decision(usize, bool),
}

impl Packet {
    fn target(self) -> usize {
        match self {
            Self::Start | Self::Vote(..) => C,
            Self::Prepare(i) | Self::Decision(i, _) => i,
        }
    }
}

enum Plan {
    Idle,
    Prepare,
    Vote(bool),
    Decide(bool),
    Report(bool),
}

#[derive(Default, Clone, Eq, PartialEq, Hash)]
struct State {
    nodes: [Node; 4],
    packets: Vec<Packet>, // Sorted multiset. Every distinct packet can be selected next.
    willing: u8,
    reported: u8,
    down: Option<usize>,
    fault_used: bool,
    retried: bool,
    hazard: Option<&'static str>,
}

#[derive(Default)]
struct Options {
    no_retry: bool,
    flip_report: bool,
    clean: bool,
}

impl State {
    fn deliver(&mut self, p: Packet, opts: &Options) {
        let i = p.target();
        let willing = self.willing & (1 << i) != 0;
        // Catch only handler unwinds, never a state-bound or graph-construction failure.
        let Ok((node, plan)) = catch_unwind(|| handler::apply(self.nodes[i], willing, p)) else {
            self.hazard = Some("handlerPanic");
            return;
        };
        if !node.started && i == C {
            self.hazard = Some("startMismatch");
            return;
        }
        self.nodes[i] = node;
        match (p, plan) {
            (Packet::Start, Plan::Prepare) => self.packets.extend((0..C).map(Packet::Prepare)),
            (Packet::Prepare(_), Plan::Vote(yes)) => self.packets.push(Packet::Vote(i, yes)),
            (Packet::Vote(..), Plan::Decide(yes)) => {
                self.packets
                    .extend((0..C).map(|j| Packet::Decision(j, yes)));
            }
            (Packet::Decision(_, announced), Plan::Report(mut yes)) => {
                if opts.flip_report {
                    yes = !yes;
                }
                if Some(yes) != node.decision || yes != announced {
                    self.hazard = Some("reportMismatch");
                } else if self.reported & (1 << i) != 0 {
                    self.hazard = Some("duplicateReport");
                }
                self.reported |= 1 << i;
            }
            (Packet::Start, _) => self.hazard = Some("startMismatch"),
            (_, Plan::Idle) => {}
            _ => self.hazard = Some("unexpectedPlan"),
        }
        self.packets.sort_unstable();
    }

    fn facts(&self) -> Vec<&'static str> {
        let c = self.nodes[C];
        let peers = &self.nodes[..C];
        let mut labels = Vec::new();
        let mut mark = |name, yes| {
            if yes {
                labels.push(name);
            }
        };
        mark("started", c.started);
        mark("allVoted", c.votes.iter().all(Option::is_some));
        mark("decided", c.decision.is_some());
        mark("commit", c.decision == Some(true));
        mark("abort", c.decision == Some(false));
        mark("allReported", self.reported == ALL);
        mark("hazard", self.hazard.is_some());
        mark("crashed", self.down.is_some());
        mark("retried", self.retried);
        mark("faultInjected", self.fault_used);
        mark(
            "unanimityViolation",
            c.decision == Some(true) && (self.willing != ALL || c.votes != [Some(true); C]),
        );
        mark(
            "prematureDecision",
            c.decision.is_some() && c.votes.contains(&None),
        );
        mark(
            "conflictingReports",
            peers
                .iter()
                .any(|n| n.decision.is_some() && n.decision != c.decision),
        );
        labels.extend(self.hazard);
        labels
    }

    fn next(&self, opts: &Options) -> Vec<(String, State)> {
        let mut out = Vec::new();
        if self.hazard.is_some() {
            return out;
        }
        if !self.nodes[C].started {
            for willing in 0..=ALL {
                let mut t = State {
                    willing,
                    ..Self::default()
                };
                t.deliver(Packet::Start, opts);
                out.push((format!("start {willing:03b}"), t));
            }
            return out;
        }
        let inject = !opts.clean && !self.fault_used && self.reported != ALL;
        for (idx, &p) in self.packets.iter().enumerate() {
            if idx > 0 && self.packets[idx - 1] == p {
                continue; // identical copies have the same successor
            }
            let mut t = self.clone();
            t.packets.remove(idx);
            if inject {
                let mut lost = t.clone();
                lost.fault_used = true;
                out.push((format!("lose {p:?}"), lost));
                let mut dup = self.clone();
                dup.fault_used = true;
                dup.packets.insert(idx, p);
                out.push((format!("duplicate {p:?}"), dup));
            }
            if self.down == Some(p.target()) {
                out.push((format!("discard offline {p:?}"), t));
            } else {
                t.deliver(p, opts);
                out.push((format!("deliver {p:?}"), t));
            }
        }
        if let Some(i) = self.down {
            let mut t = self.clone();
            t.down = None;
            out.push((format!("restart {}", NAMES[i]), t));
        } else if inject {
            for (i, name) in NAMES.iter().enumerate() {
                let mut t = self.clone();
                t.down = Some(i);
                t.fault_used = true;
                // Votes before decision are volatile. Prepared status and decisions are durable.
                if i == C && t.nodes[C].decision.is_none() {
                    t.nodes[C].votes = [None; C];
                }
                out.push((format!("crash {name}"), t));
            }
        }
        if !opts.no_retry
            && self.down.is_none()
            && self.packets.is_empty()
            && self.reported != ALL
            && !self.retried
        {
            let mut t = self.clone();
            t.retried = true;
            for i in 0..C {
                match t.nodes[C].decision {
                    Some(v) if t.reported & (1 << i) == 0 => t.packets.push(Packet::Decision(i, v)),
                    None if t.nodes[C].votes[i].is_none() => t.packets.push(Packet::Prepare(i)),
                    _ => {}
                }
            }
            out.push(("timeout retry".into(), t));
        }
        out
    }
}

struct Row {
    facts: Vec<&'static str>,
    edges: Vec<(String, usize)>,
}

fn explore(opts: &Options, cap: usize) -> Result<Vec<Row>, &'static str> {
    let mut ids = HashMap::from([(State::default(), 0usize)]);
    let mut states = vec![State::default()];
    let mut rows = Vec::new();
    while rows.len() < states.len() {
        let current = &states[rows.len()];
        let mut row = Row {
            facts: current.facts(),
            edges: Vec::new(),
        };
        for (action, next) in current.next(opts) {
            let id = *ids.entry(next.clone()).or_insert_with(|| {
                states.push(next);
                states.len() - 1
            });
            if id >= cap {
                return Err("incomplete exploration at state cap");
            }
            row.edges.push((action, id));
        }
        rows.push(row);
    }
    Ok(rows)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut opts = Options::default();
    for arg in env::args().skip(1) {
        match arg.as_str() {
            "--clean" => opts.clean = true,
            "--no-retry" => opts.no_retry = true,
            "--flip-report" => opts.flip_report = true,
            _ => return Err(format!("unknown option: {arg}").into()),
        }
    }
    let rows = explore(&opts, 10_000)?;
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    for (id, row) in rows.into_iter().enumerate() {
        writeln!(out, "S\t{id}\t{}", row.facts.join(","))?;
        for (name, target) in row.edges {
            writeln!(out, "A\t{name}\t{target}")?;
        }
    }
    out.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn follow(s: State, action: &str) -> State {
        s.next(&Options::default())
            .into_iter()
            .find(|(a, _)| a == action)
            .unwrap_or_else(|| panic!("no action {action}"))
            .1
    }

    #[test]
    fn checkpoints_and_volatile_losses() {
        let s = follow(State::default(), "start 111");
        let s = follow(s, "deliver Prepare(0)");
        let s = follow(s, "deliver Vote(0, true)");
        assert_eq!(s.nodes[C].votes[0], Some(true));
        let t = follow(s.clone(), "crash C");
        assert_eq!(t.nodes[C].votes[0], None);
        assert!(follow(t, "restart C").nodes[C].started);
        let u = follow(s, "crash P");
        assert!(follow(u, "restart P").nodes[0].started);
    }

    #[test]
    fn duplicate_packets_really_deliver_twice() {
        let s = follow(State::default(), "start 111");
        let s = follow(s, "duplicate Prepare(1)");
        let s = follow(s, "deliver Prepare(1)");
        let s = follow(s, "deliver Prepare(1)");
        let s = follow(s, "deliver Vote(1, true)");
        let s = follow(s, "deliver Vote(1, true)");
        assert_eq!(s.nodes[C].votes, [None, Some(true), None]);
        assert!(!s
            .next(&Options::default())
            .iter()
            .any(|(a, _)| a.starts_with("lose")));
    }

    #[test]
    fn complete_graph_has_all_faults_and_no_bad_outcomes() {
        let rows = explore(&Options::default(), 10_000).unwrap();
        for kind in ["Prepare", "Vote", "Decision"] {
            for action in ["lose", "duplicate"] {
                let prefix = format!("{action} {kind}");
                assert!(rows
                    .iter()
                    .flat_map(|r| &r.edges)
                    .any(|(a, _)| a.starts_with(&prefix)));
            }
        }
        for expected in ["retried", "crashed", "abort", "commit", "allReported"] {
            assert!(rows.iter().any(|r| r.facts.contains(&expected)));
        }
        for row in rows {
            assert!(!row.facts.iter().any(|f| matches!(
                *f,
                "hazard" | "prematureDecision" | "conflictingReports" | "unanimityViolation"
            )));
            assert!(!row.edges.is_empty() || row.facts.contains(&"allReported"));
        }
    }

    #[test]
    fn negative_controls_and_bound() {
        assert!(explore(&Options::default(), 3).is_err());
        let no_retry = Options {
            no_retry: true,
            ..Options::default()
        };
        assert!(explore(&no_retry, 10_000)
            .unwrap()
            .iter()
            .any(|r| r.edges.is_empty() && !r.facts.contains(&"allReported")));
        let flip = Options {
            flip_report: true,
            ..Options::default()
        };
        assert!(explore(&flip, 10_000)
            .unwrap()
            .iter()
            .any(|r| r.edges.is_empty()
                && r.facts.contains(&"reportMismatch")
                && r.facts.contains(&"hazard")));
    }
}
