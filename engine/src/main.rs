//! Stateright-TL owns exploration and verification. The client owns the concrete
//! state, its identity, enabled transitions, and proposition evaluation.
#[path = "../../common/protocol.rs"]
pub mod protocol;
use protocol::*;
use serde::Serialize;
use serde_json::{json, Value};
use stateright::{temporal::*, Model};
use std::{cell::RefCell, collections::HashMap, rc::Rc};

type Table = HashMap<usize, Vec<usize>>;
type Expr = Formula<usize, Action>;
type Class = Fairness<usize, Action>;
struct Remote {
    schema: Schema,
    initial: Vec<usize>,
    labels: RefCell<Rc<Table>>,
}
impl Remote {
    fn expand(&self, id: usize) -> Result<Vec<Action>> {
        let row = self.schema.expand(id)?;
        let mut labels = self.labels.borrow_mut();
        if let Some(old) = labels.get(&id) {
            if *old != row.truth {
                return Err("state labels changed during replay".into());
            }
        } else {
            // After exploration, formula closures share the frozen table.
            Rc::get_mut(&mut labels)
                .ok_or("unknown state during replay")?
                .insert(id, row.truth);
        }
        Ok(row.actions)
    }
}

impl Model for Remote {
    type State = usize;
    type Action = Action;

    fn init_states(&self) -> Vec<usize> {
        self.initial.clone()
    }
    fn actions(&self, id: &usize, out: &mut Vec<Action>) {
        // Model::actions is infallible. Never turn transport failure into
        // an empty row (which would give a spurious terminal state).
        match self.expand(*id) {
            Ok(row) => out.extend(row),
            Err(e) => {
                eprintln!("expanding client state {id}: {e}");
                std::process::exit(1)
            }
        }
    }
    fn next_state(&self, _: &usize, a: Action) -> Option<usize> {
        Some(a.to)
    }
}

// Keep one immutable table of state propositions. Only real edges carry
// action propositions, so a synthesized stutter makes every step atom false.
fn compile(nodes: &[Node], labels: &Rc<Table>) -> Result<Vec<Expr>> {
    let mut exprs: Vec<Expr> = Vec::with_capacity(nodes.len());
    for (i, n) in nodes.iter().enumerate() {
        let left = || exprs.get(n.left).cloned().ok_or("bad left operand");
        let right = || exprs.get(n.right).cloned().ok_or("bad right operand");
        let f = match n.op.as_str() {
            "state" => {
                let t = Rc::clone(labels);
                Expr::state(&n.name, move |s| t[s].contains(&i))
            }
            "step" => Expr::step(&n.name, move |_, a, _| {
                a.is_some_and(|a| a.truth.contains(&i))
            }),
            // validate() excludes quantified nodes from every LTL root.
            "exists" | "forall" => Expr::constant(false),
            "not" => !left()?,
            "next" => left()?.next(),
            "always" => left()?.always(),
            "eventually" => left()?.eventually(),
            "and" => left()?.and(right()?),
            "or" => left()?.or(right()?),
            "implies" => left()?.implies(right()?),
            "until" => left()?.until(right()?),
            "weak_until" => left()?.weak_until(right()?),
            "release" => left()?.release(right()?),
            "leads_to" => left()?.leads_to(right()?),
            _ => return Err(format!("unknown operator {}", n.op).into()),
        };
        exprs.push(f);
    }
    Ok(exprs)
}

fn compile_star(nodes: &[Node], labels: &Rc<Table>) -> Result<Vec<CtlStar<usize>>> {
    let mut exprs: Vec<CtlStar<usize>> = Vec::with_capacity(nodes.len());
    for (i, n) in nodes.iter().enumerate() {
        let left = || exprs.get(n.left).cloned().ok_or("bad left operand");
        let right = || exprs.get(n.right).cloned().ok_or("bad right operand");
        let f = match n.op.as_str() {
            "state" => {
                let t = Rc::clone(labels);
                CtlStar::state(&n.name, move |s| t[s].contains(&i))
            }
            // A different query in the batch may use action predicates.
            // validate() excludes them from any CTL* formula.
            "step" => CtlStar::constant(false),
            "exists" => left()?.exists(),
            "forall" => left()?.forall(),
            "not" => !left()?,
            "next" => left()?.next(),
            "always" => left()?.always(),
            "eventually" => left()?.eventually(),
            "and" => left()?.and(right()?),
            "or" => left()?.or(right()?),
            "implies" => left()?.implies(right()?),
            "until" => left()?.until(right()?),
            "weak_until" => left()?.weak_until(right()?),
            "release" => left()?.release(right()?),
            "leads_to" => left()?.leads_to(right()?),
            _ => return Err(format!("unknown operator {}", n.op).into()),
        };
        exprs.push(f);
    }
    Ok(exprs)
}

fn fairness(nodes: &[Node], assumptions: &[Assumption]) -> Result<Vec<Class>> {
    assumptions
        .iter()
        .map(|a| {
            let id = a.id;
            let n = nodes
                .get(id)
                .filter(|n| n.op == "step")
                .ok_or("bad fairness class")?;
            let taken = move |_: &usize, action: &Action, _: &usize| action.truth.contains(&id);
            Ok(if a.strong {
                Class::strong(&n.name, taken)
            } else {
                Class::weak(&n.name, taken)
            })
        })
        .collect()
}

#[derive(Serialize)]
struct Step<'a> {
    slot: i64,
    action: &'a str,
    to: usize,
}
fn trace(g: &Graph<Remote>, t: &Trace) -> Result<Value> {
    if !g.replay(t) {
        return Err("Client transition replay failed".into());
    }
    let hops = |path: &[Hop]| {
        path.iter()
            .map(|&(i, k)| {
                let e = &g.edges(i)[k];
                Step {
                    slot: e.index.map_or(-1, |x| x as i64),
                    action: e.action.as_ref().map_or("", |a| a.name.as_str()),
                    to: g.states()[e.to],
                }
            })
            .collect::<Vec<_>>()
    };
    Ok(json!({"start":g.states()[t.start],"prefix":hops(&t.prefix),"cycle":hops(&t.cycle)}))
}
fn inconclusive(r: &Reason) -> Value {
    json!({"verdict":"Inconclusive","reason":format!("{r:?}")})
}

fn main() -> Result<()> {
    deadline()?;
    let req: Request<Mode> = receive()?;
    req.validate()?;
    let b = req.limits;
    let limits = Limits {
        states: b.states,
        edges: b.edges,
        depth: b.depth,
        product_nodes: b.product_nodes,
        product_edges: b.product_edges,
        ..Limits::default()
    };
    let model = Remote {
        schema: Schema::new(&req.nodes),
        initial: req.initial,
        labels: RefCell::default(),
    };
    let g = match Graph::explore(&model, req.mode, limits) {
        Ok(g) => g,
        Err(r) => {
            return send(
                json!({"version":VERSION,"backend":"stateright-tl","results":vec![inconclusive(&r);req.queries.len()]}),
            )
        }
    };
    let labels = Rc::clone(&model.labels.borrow());
    let exprs = compile(&req.nodes, &labels)?;
    let stars = if req.queries.iter().any(|q| matches!(q.kind, Kind::CtlStar)) {
        compile_star(&req.nodes, &labels)?
    } else {
        Vec::new()
    };
    let mut results = Vec::new();
    for q in &req.queries {
        let f = exprs.get(q.root).ok_or("missing formula")?;
        let fs = fairness(&req.nodes, &q.fair)?;
        let p = |s: &usize| labels[s].contains(&q.root);
        let v = match q.kind {
            Kind::Invariant => g.invariant(p),
            Kind::Reach => g.reach(p),
            Kind::Recover => g.always_reachable(p),
            Kind::Ltl => g.check(f, &fs),
            // Without assumptions a violation is only the failing initial state,
            // which v0.4 clients require. With them it may include a fair path.
            Kind::CtlStar if fs.is_empty() => g.check_ctl_star(&stars[q.root]),
            Kind::CtlStar => g.check_fair_ctl_star(&stars[q.root], &fs),
        };
        results.push(match v {
            Verdict::Verified => json!({"verdict":"Verified"}),
            Verdict::Unreachable => json!({"verdict":"Unreachable"}),
            Verdict::Inconclusive(r) => inconclusive(&r),
            Verdict::Witness(t) => json!({"verdict":"Witness","trace":trace(&g,&t)?}),
            Verdict::Violated(t) => {
                if matches!(q.kind, Kind::Ltl)
                    && (!g.fair(&t, &fs) || g.holds(&t, f) != Some(false))
                {
                    return Err("failed independent lasso check".into());
                }
                if matches!(q.kind, Kind::CtlStar) && !t.cycle.is_empty() && !g.fair(&t, &fs) {
                    return Err("CTL* evidence is not a fair path".into());
                }
                json!({"verdict":"Violated","trace":trace(&g,&t)?})
            }
        })
    }
    send(
        json!({"version":VERSION,"backend":"stateright-tl","complete":g.stats(),"results":results}),
    )
}
