use super::{protocol::*, Graph, STUTTER};
use serde_json::{json, Value};
use stateright::{BfsChecker, Fairness, Model, Path, Property, Specification, Verdict};
use std::{collections::HashSet, sync::Arc};

const NAME: &str = "query";

#[derive(Clone, Copy, PartialEq)]
enum Test {
    Invariant(usize),
    Reach(usize),
    Recover(usize),
    Eventually(usize),
    LeadsTo(usize, usize),
    Always(usize),
    Recur(usize),
    Stable(usize),
}

pub(super) struct Check {
    graph: Arc<Graph>,
    test: Test,
    fair: Vec<Assumption>,
    // For each fairness class, the action kinds that take it.
    taken: Vec<Vec<bool>>,
}

// Use source and outgoing slot as the action. This preserves parallel edges
// and permits state-dependent client fairness even though the upstream callback
// receives only an action. None is a private edge used only for FG.
#[derive(Clone, Copy, PartialEq)]
pub(super) struct Edge {
    from: usize,
    slot: Option<usize>,
}

impl Check {
    pub(super) fn new(
        graph: Arc<Graph>,
        nodes: &[Node],
        q: &Query,
    ) -> std::result::Result<Self, &'static str> {
        let mut state = vec![false; nodes.len()];
        for (i, n) in nodes.iter().enumerate() {
            state[i] = match n.op.as_str() {
                "state" => true,
                "not" => n.left < i && state[n.left],
                "and" | "or" | "implies" => {
                    n.left < i && n.right < i && state[n.left] && state[n.right]
                }
                _ => false,
            };
        }
        let pred = |id: usize| {
            if state.get(id) == Some(&true) {
                Ok(id)
            } else {
                Err("Unsupported: expected a state predicate")
            }
        };
        if q.fair
            .iter()
            .any(|f| nodes.get(f.id).is_none_or(|a| a.op != "step"))
        {
            return Err("Invalid fairness class");
        }
        if !matches!(q.kind, Kind::Ltl) && !q.fair.is_empty() {
            return Err("Unexpected fairness");
        }
        let n = nodes.get(q.root).ok_or("Invalid formula root")?;
        let test = match q.kind {
            Kind::Invariant => Test::Invariant(pred(q.root)?),
            Kind::Reach => Test::Reach(pred(q.root)?),
            Kind::Recover => Test::Recover(pred(q.root)?),
            Kind::CtlStar => return Err("Unsupported: use Stateright-TL for CTL*"),
            Kind::Ltl => {
                let a = nodes.get(n.left).ok_or("Invalid operand")?;
                match (n.op.as_str(), a.op.as_str()) {
                    ("leads_to", _) => Test::LeadsTo(pred(n.left)?, pred(n.right)?),
                    ("always", "eventually") => Test::Recur(pred(a.left)?),
                    ("eventually", "always") => Test::Stable(pred(a.left)?),
                    ("always", "implies") if nodes[a.right].op == "eventually" => {
                        Test::LeadsTo(pred(a.left)?, pred(nodes[a.right].left)?)
                    }
                    ("eventually", _) => Test::Eventually(pred(n.left)?),
                    ("always", _) => Test::Always(pred(n.left)?),
                    _ => return Err("Unsupported: use Stateright-TL for this LTL formula"),
                }
            }
        };
        let kinds = &graph.client.lock().unwrap().kinds;
        let taken = q.fair.iter().map(|f| kinds.on_actions(f.id)).collect();
        Ok(Self {
            graph: Arc::clone(&graph),
            test,
            fair: q.fair.clone(),
            taken,
        })
    }

    fn stable(&self) -> bool {
        matches!(self.test, Test::Stable(_))
    }

    fn goal(&self, s: &usize) -> bool {
        match self.test {
            Test::Invariant(i)
            | Test::Reach(i)
            | Test::Recover(i)
            | Test::Eventually(i)
            | Test::LeadsTo(_, i)
            | Test::Recur(i) => self.graph.label(*s, i),
            Test::Always(_) => false,
            Test::Stable(_) => *s == self.graph.rows.count(),
        }
    }
    fn trigger(&self, s: &usize) -> bool {
        match self.test {
            Test::LeadsTo(i, _) => self.graph.label(*s, i),
            Test::Recur(_) => true,
            Test::Always(i) => !self.graph.label(*s, i),
            _ => unreachable!(),
        }
    }

    fn takes(&self, taken: &[bool], e: &Edge) -> bool {
        e.slot.is_some_and(|k| {
            let kind = self.graph.rows.steps(e.from)[k].kind;
            kind != STUTTER && taken[kind as usize]
        })
    }

    // A counterexample to FG p must visit !p infinitely often. A synthetic
    // exit to a goal state makes this extra weak class enabled everywhere.
    // A run avoiding that goal can take the class only from !p. Original
    // fairness classes never match an exit. See the reduction in README.md.
    fn bad_or_exit(&self, e: &Edge) -> bool {
        let Test::Stable(i) = self.test else {
            unreachable!()
        };
        e.slot.is_none() || !self.graph.label(e.from, i)
    }

    pub(super) fn run(self) -> Result<Value> {
        let expected = self.graph.rows.count() + usize::from(self.stable());
        let reach = matches!(self.test, Test::Reach(_));
        let goal = |s: &usize| self.goal(s);
        let trigger = |s: &usize| self.trigger(s);
        let query = match self.test {
            Test::Invariant(_) => Property::always(NAME, &goal),
            Test::Reach(_) => Property::sometimes(NAME, &goal),
            Test::Recover(_) => Property::always_reachable(NAME, &goal),
            Test::Eventually(_) | Test::Stable(_) => Property::eventually(NAME, &goal),
            Test::Always(_) | Test::Recur(_) | Test::LeadsTo(_, _) => {
                Property::leads_to(NAME, &trigger, &goal)
            }
        };
        let check = &self;
        let classes: Vec<_> = self
            .taken
            .iter()
            .map(|taken| move |e: &Edge| check.takes(taken, e))
            .collect();
        let bad_or_exit = |e: &Edge| self.bad_or_exit(e);
        let mut assuming: Vec<Fairness<Edge>> = Vec::new();
        for (f, class) in self.fair.iter().zip(&classes) {
            assuming.push(if f.strong {
                Fairness::strong(class)
            } else {
                Fairness::weak(class)
            });
        }
        if self.stable() {
            assuming.push(Fairness::weak(&bad_or_exit))
        }
        let report = BfsChecker::default().check(
            &self,
            &Specification {
                properties: &[query, Property::always("coverage", &|_| true)],
                assuming: &assuming,
            },
        );
        // The coverage invariant keeps BFS running after a query discovery.
        // Never certify a search where upstream's fingerprints merged IDs.
        if report.unique_state_count() != expected {
            return Ok(super::inconclusive(
                "Upstream state count differs from exact client IDs",
            ));
        }
        match report.discovery(NAME) {
            Some(path) => {
                let verdict = if reach { "Witness" } else { "Violated" };
                let trace = self.trace(path)?;
                Ok(json!({"verdict":verdict,"trace":trace}))
            }
            None if report.verdict(NAME) == Verdict::Unknown => {
                Ok(super::inconclusive("Upstream left the query unresolved"))
            }
            None => Ok(json!({"verdict":if reach {"Unreachable"} else {"Verified"}})),
        }
    }

    fn trace(&self, path: Path<usize, Edge>) -> Result<Value> {
        let cycle = path.loop_start();
        let steps = path.into_vec();
        let start = steps[0].0;
        let mut seen = HashSet::new();
        let mut hops = vec![];
        let mut client = self.graph.client.lock().unwrap();
        for &(id, action) in &steps {
            if id >= self.graph.rows.count() {
                return Err("private state in trace".into());
            }
            if seen.insert(id) {
                client.fetch(id, 1)?;
            }
            if let Some(e) = action {
                let k = e.slot.ok_or("private exit in trace")?;
                let s = self.graph.rows.steps(id)[k];
                hops.push(if s.kind == STUTTER {
                    json!({"slot":-1,"to":s.to,"action":""})
                } else {
                    json!({"slot":k,"to":s.to,"action":client.kinds.actions[s.kind as usize].name})
                });
            }
        }
        let split = cycle.unwrap_or(hops.len());
        if cycle.is_some() && (split >= hops.len() || steps[split].0 != steps.last().unwrap().0) {
            return Err("invalid upstream cycle".into());
        }
        Ok(json!({"start":start,"prefix":&hops[..split],"cycle":&hops[split..]}))
    }
}

impl Model for Check {
    type State = usize;
    type Action = Edge;
    fn init_states(&self) -> Vec<usize> {
        self.graph.initial.clone()
    }
    fn actions(&self, &from: &usize, out: &mut Vec<Edge>) {
        if from < self.graph.rows.count() {
            out.extend((0..self.graph.rows.steps(from).len()).map(|k| Edge {
                from,
                slot: Some(k),
            }));
            if self.stable() {
                out.push(Edge { from, slot: None })
            }
        }
    }
    fn next_state(&self, &from: &usize, e: Edge) -> Option<usize> {
        Some(match e.slot {
            Some(k) => self.graph.rows.steps(from)[k].to as usize,
            None => self.graph.rows.count(),
        })
    }
}
