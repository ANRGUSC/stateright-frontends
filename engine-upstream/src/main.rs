//! The stock Stateright backend. No dependency on the temporal fork.
mod model;
#[path = "../../common/protocol.rs"]
pub mod protocol;

use model::Check;
use protocol::*;
use serde::Deserialize;
use serde_json::{json, Value};
use std::sync::Arc;

#[derive(Clone, Copy, Deserialize)]
enum Mode {
    Terminal,
    Tlc,
}

struct Graph {
    schema: Schema,
    initial: Vec<usize>,
    rows: Vec<Row>,
    // Source predicates include Boolean combinations of state atoms.
    labels: Vec<Vec<bool>>,
    stats: Value,
}

// Both BFS and the concurrent liveness thread can enumerate the same row.
// Freeze each client callback once before the native checks to avoid duplicate
// IPC, lock ordering and nondeterministic callback order. The client assigns dense IDs
// in discovery order. Expanding IDs in order therefore gives BFS depths.
fn load(req: &Request<Mode>) -> Result<std::result::Result<Graph, &'static str>> {
    let mut initial = Vec::new();
    for &id in &req.initial {
        if id == initial.len() {
            initial.push(id);
        } else if id > initial.len() {
            return Err("non-dense initial IDs".into());
        }
    }
    if initial.is_empty() {
        return Err("empty initial set".into());
    }
    let limits = &req.limits;
    let schema = Schema::new(&req.nodes);
    let mut depth = vec![0; initial.len()];
    if limits.states.is_some_and(|n| initial.len() > n) {
        return Ok(Err("States"));
    }
    let mut rows = Vec::new();
    let mut labels = Vec::new();
    let mut edges = 0;
    while rows.len() < depth.len() {
        let id = rows.len();
        let row = completed(&schema, id, req.mode)?;
        for a in &row.actions {
            if a.to > depth.len() {
                return Err("non-dense successor ID".into());
            }
            if a.to == depth.len() {
                if limits.depth.is_some_and(|n| depth[id] >= n) {
                    return Ok(Err("Depth"));
                }
                if limits.states.is_some_and(|n| depth.len() >= n) {
                    return Ok(Err("States"));
                }
                depth.push(depth[id] + 1);
            }
            edges += 1;
            if limits.edges.is_some_and(|n| edges > n) {
                return Ok(Err("Edges"));
            }
        }
        let mut values = vec![false; req.nodes.len()];
        for (i, n) in req.nodes.iter().enumerate() {
            values[i] = match n.op.as_str() {
                "state" => row.truth.contains(&i),
                "not" => !values[n.left],
                "and" => values[n.left] && values[n.right],
                "or" => values[n.left] || values[n.right],
                "implies" => !values[n.left] || values[n.right],
                _ => false, // temporal/step nodes cannot be used as predicates
            };
        }
        labels.push(values);
        rows.push(row);
    }
    let stats = json!({"states":rows.len(),"edges":edges,"depth":depth.last()});
    Ok(Ok(Graph {
        schema,
        initial,
        rows,
        labels,
        stats,
    }))
}

fn completed(schema: &Schema, id: usize, mode: Mode) -> Result<Row> {
    let mut row = schema.expand(id)?;
    // The client reserves the empty action name for synthetic stutters.
    if row.actions.is_empty() || matches!(mode, Mode::Tlc) {
        row.actions.push(Action {
            name: String::new(),
            to: id,
            truth: vec![],
        });
    }
    Ok(row)
}

fn inconclusive(reason: &str) -> Value {
    json!({"verdict":"Inconclusive","reason":reason})
}

fn main() -> Result<()> {
    deadline()?;
    let req: Request<Mode> = receive()?;
    req.validate()?;
    let mut report = json!({"version":VERSION,"backend":"stateright"});
    match load(&req)? {
        Err(reason) => report["results"] = json!(vec![inconclusive(reason); req.queries.len()]),
        Ok(g) => {
            let graph = Arc::new(g);
            report["complete"] = graph.stats.clone();
            let mut results = Vec::new();
            for q in &req.queries {
                results.push(match Check::new(Arc::clone(&graph), &req.nodes, q) {
                    Ok(c) => c.run(req.mode)?,
                    Err(why) => inconclusive(why),
                });
            }
            report["results"] = Value::Array(results);
        }
    }
    send(report)
}
