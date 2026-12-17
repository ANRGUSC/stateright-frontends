//! Stateright Frontends wire format shared by the independently built adapters.
use serde::Deserialize;
use serde_json::{json, Value};
use std::io::{self, Write};

pub const VERSION: &str = "stateright/1";
pub type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Budget {
    pub states: Option<usize>,
    pub edges: Option<usize>,
    pub depth: Option<usize>,
    pub product_nodes: Option<usize>,
    pub product_edges: Option<usize>,
}

#[derive(Deserialize)]
pub struct Node {
    pub op: String,
    pub name: String,
    pub left: usize,
    pub right: usize,
}
#[derive(Clone, Deserialize)]
pub struct Assumption {
    pub id: usize,
    pub strong: bool,
}
#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Invariant,
    Reach,
    Recover,
    Ltl,
    CtlStar,
}
#[derive(Deserialize)]
pub struct Query {
    pub kind: Kind,
    pub root: usize,
    pub fair: Vec<Assumption>,
}
#[derive(Deserialize)]
pub struct Request<M> {
    pub version: String,
    pub mode: M,
    pub limits: Budget,
    pub initial: Vec<usize>,
    pub nodes: Vec<Node>,
    pub queries: Vec<Query>,
}
#[derive(Clone, Debug, PartialEq, Deserialize)]
pub struct Action {
    pub name: String,
    pub to: usize,
    pub truth: Vec<usize>,
}
#[derive(Debug, PartialEq, Deserialize)]
pub struct Row {
    pub truth: Vec<usize>,
    pub actions: Vec<Action>,
}

pub fn receive<T: serde::de::DeserializeOwned>() -> Result<T> {
    let mut line = String::new();
    io::stdin().read_line(&mut line)?;
    Ok(serde_json::from_str(&line)?)
}
pub fn send(msg: Value) -> Result<()> {
    let mut out = io::stdout().lock();
    serde_json::to_writer(&mut out, &msg)?;
    writeln!(out)?;
    out.flush()?;
    Ok(())
}

// A client bug that sends a step label on a state (or vice versa) can
// silently change a verdict. Reject it at the shared protocol boundary.
#[derive(PartialEq)]
enum Label {
    State,
    Step,
    Compound,
}

pub struct Schema(Vec<Label>);

impl Schema {
    pub fn new(nodes: &[Node]) -> Self {
        Self(
            nodes
                .iter()
                .map(|n| match n.op.as_str() {
                    "state" => Label::State,
                    "step" => Label::Step,
                    _ => Label::Compound,
                })
                .collect(),
        )
    }

    pub fn expand(&self, id: usize) -> Result<Row> {
        send(json!({"version":VERSION,"expand":id}))?;
        let row: Row = receive()?;
        if row.actions.iter().any(|a| a.name.is_empty()) {
            return Err("empty action reserved for synthetic stutters".into());
        }
        if row
            .truth
            .iter()
            .any(|&i| self.0.get(i) != Some(&Label::State))
            || row
                .actions
                .iter()
                .flat_map(|a| &a.truth)
                .any(|&i| self.0.get(i) != Some(&Label::Step))
        {
            return Err("invalid proposition ID or kind".into());
        }
        Ok(row)
    }
}

// Reject invalid requests before either backend indexes the expression table.
// Direct queries intentionally have identical input semantics on both engines.
impl<M> Request<M> {
    pub fn validate(&self) -> Result<()> {
        if self.version != VERSION || self.queries.is_empty() || self.initial.is_empty() {
            return Err("expected stateright/1, initial states and queries".into());
        }
        let mut count = 0;
        for &id in &self.initial {
            if id > count {
                return Err("non-dense initial IDs".into());
            }
            if id == count {
                count += 1;
            }
        }
        // A batch can share subexpressions across query kinds. Track the
        // admissible languages bottom-up, including unused operands safely.
        let mut linear = Vec::<bool>::new();
        let mut path = Vec::<bool>::new();
        let mut state = Vec::<bool>::new();
        for (i, n) in self.nodes.iter().enumerate() {
            let ok = match n.op.as_str() {
                "state" | "step" => !n.name.is_empty(),
                "not" | "next" | "always" | "eventually" | "exists" | "forall" => n.left < i,
                "and" | "or" | "implies" | "until" | "weak_until" | "release" | "leads_to" => {
                    n.left < i && n.right < i
                }
                _ => false,
            };
            if !ok {
                return Err(format!("bad operator or operands at node {i}").into());
            }
            let (a, b) = (n.left, n.right);
            let flags = match n.op.as_str() {
                "state" => (true, true, true),
                "step" => (true, false, false),
                "exists" | "forall" => (false, path[a], path[a]),
                "not" => (linear[a], path[a], state[a]),
                "next" | "always" | "eventually" => (linear[a], path[a], false),
                _ => (
                    linear[a] && linear[b],
                    path[a] && path[b],
                    matches!(n.op.as_str(), "and" | "or" | "implies") && state[a] && state[b],
                ),
            };
            linear.push(flags.0);
            path.push(flags.1);
            state.push(flags.2);
        }
        for q in &self.queries {
            let n = self.nodes.get(q.root).ok_or("invalid query root")?;
            match q.kind {
                Kind::Ltl if !linear[q.root] => return Err("path quantifier inside LTL".into()),
                Kind::CtlStar if !state[q.root] || !q.fair.is_empty() => {
                    return Err(
                        "CTL* requires a state formula without step atoms or fairness".into(),
                    )
                }
                Kind::Ltl | Kind::CtlStar => (),
                _ if n.op != "state" || !q.fair.is_empty() => {
                    return Err("direct queries require a state atom without fairness".into())
                }
                _ => (),
            }
            if q.fair
                .iter()
                .any(|a| self.nodes.get(a.id).is_none_or(|n| n.op != "step"))
            {
                return Err("fairness requires a step atom".into());
            }
        }
        Ok(())
    }
}

// Optional process-wide deadline also covers the native checker's CPU work.
pub fn deadline() -> Result<()> {
    if let Some(value) = std::env::var_os("SR_TIMEOUT_MS") {
        let ms: u64 = value.to_str().ok_or("invalid timeout")?.parse()?;
        if ms != 0 {
            std::thread::spawn(move || {
                std::thread::sleep(std::time::Duration::from_millis(ms));
                eprintln!("model checker deadline exceeded ({ms} ms)");
                std::process::exit(124)
            });
        }
    }
    Ok(())
}
