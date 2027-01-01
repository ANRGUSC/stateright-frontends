//! The stock Stateright backend. No dependency on the temporal fork.
mod model;
#[path = "../../common/protocol.rs"]
pub mod protocol;

use model::Check;
use protocol::run_log::RunLog;
use protocol::*;
use serde::Deserialize;
use serde_json::{json, Value};
use std::sync::{Arc, Mutex};

#[derive(Clone, Copy, Deserialize)]
enum Mode {
    Terminal,
    Tlc,
}

struct Graph {
    // Asked again only when a trace is exported.
    client: Arc<Mutex<Client>>,
    initial: Vec<usize>,
    // Includes synthetic stutters.
    rows: Rows,
    // By state kind. Source predicates include Boolean combinations of atoms.
    labels: Vec<Vec<bool>>,
    stats: Value,
}

impl Graph {
    fn label(&self, state: usize, node: usize) -> bool {
        self.labels[self.rows.sources[state] as usize][node]
    }
}

/// The client reserves the empty action name for synthetic stutters.
const STUTTER: u32 = u32::MAX;

// Both BFS and the concurrent liveness thread can enumerate the same row.
// Freeze each client callback once before the native checks to avoid duplicate
// IPC, lock ordering and nondeterministic callback order. The client assigns dense IDs
// in discovery order. Expanding IDs in order therefore gives BFS depths.
fn load(
    req: &Request<Mode>,
    client: Arc<Mutex<Client>>,
    log: &mut RunLog,
) -> Result<std::result::Result<Graph, &'static str>> {
    let mut initial = Vec::new();
    for &id in &req.initial {
        if id == initial.len() {
            initial.push(id);
        } else if id > initial.len() {
            return Err("non-dense initial IDs".into());
        }
    }
    let limits = &req.limits;
    let mut depth = vec![0; initial.len()];
    if limits.states.is_some_and(|n| initial.len() > n) {
        return Ok(Err("States"));
    }
    let mut rows = Rows::default();
    let mut edges = 0;
    let labels = {
        let mut client = client.lock().unwrap();
        while rows.count() < depth.len() {
            let id = rows.count();
            client.load(id)?;
            log.rows(&client, false);
            let real = client.rows.steps(id);
            let stutter = (real.is_empty() || matches!(req.mode, Mode::Tlc)).then_some(Step {
                kind: STUTTER,
                to: u32::try_from(id)?,
            });
            rows.push(client.rows.sources[id], real.iter().copied().chain(stutter));
            for s in rows.steps(id) {
                if s.to as usize == depth.len() {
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
        }
        client
            .kinds
            .states
            .iter()
            .map(|truth| {
                let mut values = vec![false; req.nodes.len()];
                for (i, n) in req.nodes.iter().enumerate() {
                    values[i] = match n.op.as_str() {
                        "state" => truth.contains(&i),
                        "not" => !values[n.left],
                        "and" => values[n.left] && values[n.right],
                        "or" => values[n.left] || values[n.right],
                        "implies" => !values[n.left] || values[n.right],
                        _ => false, // temporal/step nodes cannot be used as predicates
                    };
                }
                values
            })
            .collect()
    };
    let stats = json!({"states":rows.count(),"edges":edges,"depth":depth.last()});
    Ok(Ok(Graph {
        client,
        initial,
        rows,
        labels,
        stats,
    }))
}

fn inconclusive(reason: &str) -> Value {
    json!({"verdict":"Inconclusive","reason":reason})
}

fn main() -> Result<()> {
    deadline()?;
    let raw: Value = receive()?;
    let req: Request<Mode> = serde_json::from_value(raw.clone())?;
    req.validate()?;
    let replay = load_replay()?;
    let mut log = RunLog::new("stateright");
    log.request(&raw);
    let client = Arc::new(Mutex::new(Client::new(
        &req.version,
        &req.nodes,
        &req.initial,
        req.limits.states,
    )?));
    let mut report = json!({"version":req.version,"backend":"stateright"});
    match load(&req, Arc::clone(&client), &mut log)? {
        Err(reason) => {
            log.rows(&client.lock().unwrap(), true);
            log.event("explore", "inconclusive", json!({"reason":reason}));
            report["results"] = json!(vec![inconclusive(reason); req.queries.len()]);
        }
        Ok(g) => {
            let graph = Arc::new(g);
            log.rows(&client.lock().unwrap(), true);
            log.event("explore", "done", json!({"stats":graph.stats}));
            report["complete"] = graph.stats.clone();
            let mut results = Vec::new();
            for (i, q) in req.queries.iter().enumerate() {
                log.query_start(i);
                results.push(match Check::new(Arc::clone(&graph), &req.nodes, q) {
                    Ok(c) => c.run()?,
                    Err(why) => inconclusive(why),
                });
                log.query_finish(i, results.last().unwrap());
            }
            report["results"] = Value::Array(results);
        }
    }
    log.event("evidence", "running", json!({}));
    check_and_record(
        raw,
        &client.lock().unwrap(),
        &[("upstream", &report)],
        replay,
        Vec::new(),
    )?;
    log.event("evidence", "done", json!({"record_requested":std::env::var_os("SR_RECORD").is_some(),"replay_requested":std::env::var_os("SR_REPLAY").is_some()}));
    log.report(&report);
    send(report)
}
