//! Only closed reachable graphs and pure state predicates enter this adapter.
//! No host-language arithmetic or callback semantics are guessed.
use srtl_symbolic::{induction::Answer, Backend, Expr, Options, Problem, Verdict as ResultKind};
use stateright::{
    temporal::{Graph, Trace, Verdict},
    Model,
};
use std::{
    env,
    io::Write,
    time::{Duration, Instant},
};
use Expr::*;

fn mode() -> String {
    env::var("SR_SYMBOLIC").unwrap_or_else(|_| "auto".into())
}
pub fn enabled() -> bool {
    match mode().as_str() {
        "auto" => ["MANYAN", "Z3", "SPOCK"]
            .iter()
            .any(|k| env::var_os(k).is_some()),
        "manyan" | "z3" | "bfs" | "audit" => true,
        _ => false,
    }
}

// Split irregular rows into guarded runs, retaining constant and affine slices.
fn row(values: &[usize], base: usize, budget: &mut usize) -> Option<Expr> {
    *budget = budget.checked_sub(1)?;
    let first = values[0];
    if values.iter().all(|&v| v == first) {
        return Some(Const(first as u64));
    }
    if first >= base && values.iter().enumerate().all(|(k, &v)| v == first + k) {
        return Some(Add(Input.into(), Const((first - base) as u64).into()));
    }
    let mid = values.len() / 2;
    Some(Ite(
        Lt(Input.into(), Const((base + mid) as u64).into()).into(),
        row(&values[..mid], base, budget)?.into(),
        row(&values[mid..], base + mid, budget)?.into(),
    ))
}

fn guarded(id: usize, yes: Expr, no: Expr) -> Expr {
    Ite(
        Eq(State(0).into(), Const(id as u64).into()).into(),
        yes.into(),
        no.into(),
    )
}

struct Translation {
    problem: Problem,
    depth: usize,
}

fn lower(rows: &[Vec<usize>], root: usize, bad: &[bool]) -> Option<Translation> {
    let n = rows.len();
    let width = rows.iter().map(Vec::len).max()?;
    if root >= n
        || n != bad.len()
        || width == 0
        || width > 4096
        || n.checked_mul(width)? > 1_048_576
    {
        return None;
    }
    let mut budget = 96usize;
    let mut next = State(0);
    let mut failure = Const(0);
    // Default to a self loop. Duplicate the last actual edge for unused slots.
    for (id, r) in rows.iter().enumerate().rev() {
        if r.is_empty() || r.iter().any(|&to| to >= n) {
            return None;
        }
        if bad[id] {
            budget = budget.checked_sub(1)?;
            failure = guarded(id, Const(1), failure)
        }
        if r.iter().all(|&to| to == id) {
            continue;
        }
        let mut value = row(r, 0, &mut budget)?;
        if r.len() < width && r.len() > 1 {
            value = Ite(
                Lt(Input.into(), Const(r.len() as u64).into()).into(),
                value.into(),
                Const(*r.last()? as u64).into(),
            )
        }
        next = guarded(id, value, next);
    }
    // Compute the actual eccentricity instead of assuming a traversal order.
    let mut todo = std::collections::VecDeque::from([(root, 0usize)]);
    let mut reached = vec![false; n];
    reached[root] = true;
    let mut depth = 0;
    while let Some((s, d)) = todo.pop_front() {
        depth = d;
        if d > 256 {
            return None;
        }
        for &to in &rows[s] {
            if !std::mem::replace(&mut reached[to], true) {
                todo.push_back((to, d + 1))
            }
        }
    }
    if reached.contains(&false) {
        return None;
    }
    let problem = Problem {
        initial: vec![root as u64],
        choices: width as u64,
        next: vec![next],
        bad: failure,
    };
    problem.validate(depth).ok()?;
    // Differential check of every predicate and transition, including padding.
    for (id, r) in rows.iter().enumerate() {
        let state = [id as u64];
        if problem.is_bad(&state) != bad[id] {
            return None;
        }
        for k in 0..width {
            if problem.step(&state, k as u64) != [r[k.min(r.len() - 1)] as u64] {
                return None;
            }
        }
    }
    Some(Translation { problem, depth })
}

fn report(policy: &str, backend: &str, status: &str, elapsed: Duration) {
    if let Some(path) = env::var_os("SR_SYMBOLIC_REPORT") {
        if let Ok(mut file) = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(path)
        {
            let line = serde_json::json!({"policy":policy,"backend":backend,"status":status,"us":elapsed.as_micros()});
            let _ = file.write_all(format!("{line}\n").as_bytes());
        }
    }
}

pub fn check<M: Model>(g: &Graph<'_, M>, pred: impl Fn(&M::State) -> bool, reach: bool) -> Verdict
where
    M::State: std::cmp::Eq,
    M::Action: Clone + PartialEq,
{
    let native = || {
        if reach {
            g.reach(&pred)
        } else {
            g.invariant(&pred)
        }
    };
    if !enabled() {
        return native();
    }
    let start = Instant::now();
    let fallback = |why: &str| {
        report(why, "explicit", "fallback", start.elapsed());
        native()
    };
    let [root] = g.initial() else {
        return fallback("multiple initial states");
    };
    let n = g.states().len();
    if n > 4096 || g.stats().edges > 1_048_576 {
        return fallback("graph budget");
    }
    let width = (0..n).map(|i| g.edges(i).len()).max().unwrap_or(0);
    let setting = mode();
    if setting == "auto" && width < 512 {
        return fallback("small alphabet");
    }
    if n.saturating_mul(width) > 1_048_576 {
        return fallback("validation budget");
    }
    let rows: Vec<Vec<_>> = (0..n)
        .map(|i| g.edges(i).iter().map(|e| e.to).collect())
        .collect();
    let bad: Vec<_> = g.states().iter().map(|s| pred(s) == reach).collect();
    let Some(Translation { problem, depth }) = lower(&rows, *root, &bad) else {
        return fallback("unsupported translation");
    };
    let options = Options {
        backend: match setting.as_str() {
            "manyan" => Backend::Manyan,
            "z3" => Backend::Z3,
            "bfs" => Backend::Bfs,
            _ => Backend::Auto,
        },
        timeout: Duration::from_millis(500),
        ..Options::default()
    };
    let (answer, why) = problem.dispatch(depth, &options);
    let (backend, status, hit) = match answer {
        Answer::Proved => ("Spock".to_owned(), "proved", false),
        Answer::Bounded(out) => {
            let name = out
                .attempts
                .last()
                .map(|(b, _)| format!("{b:?}"))
                .unwrap_or_default();
            match out.verdict {
                ResultKind::SafeThrough(d) if d == depth => (name, "complete_bound", false),
                ResultKind::Violation(inputs) => {
                    let mut id = *root;
                    let mut path = Trace {
                        start: id,
                        prefix: Vec::new(),
                        cycle: Vec::new(),
                    };
                    for a in inputs {
                        if a >= problem.choices {
                            return fallback("input out of range");
                        }
                        let k = (a as usize).min(rows[id].len() - 1);
                        path.prefix.push((id, k));
                        id = rows[id][k];
                    }
                    if !bad[id] || !g.replay(&path) {
                        return fallback("witness mismatch");
                    }
                    (name, "replayed", true)
                }
                _ => return fallback("unknown or incomplete"),
            }
        }
    };
    if hit != bad.contains(&true) {
        return fallback("verdict mismatch");
    }
    report(&why, &backend, status, start.elapsed());
    // Preserve canonical shortest paths and client-side replay, including
    // parallel edges, rather than returning a solver-dependent witness.
    if hit {
        native()
    } else if reach {
        Verdict::Unreachable
    } else {
        Verdict::Verified
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn closed_graph_and_guards() {
        let rows = vec![vec![1, 2, 3], vec![2, 1], vec![2], vec![0]];
        let t = lower(&rows, 0, &[false, true, false, false]).unwrap();
        assert_eq!(t.depth, 1);
        assert_eq!(t.problem.step(&[1], 2), [1]);
        assert!(t.problem.is_bad(&[1]));
        assert!(lower(&[vec![0], vec![1]], 0, &[false, false]).is_none());
        assert!(lower(&[vec![1]], 0, &[false]).is_none());
        assert!(lower(&[vec![]], 0, &[false]).is_none());
    }
    #[test]
    fn wide_and_deep() {
        let mut rows = vec![vec![1; 512], vec![2], vec![2]];
        rows[0][511] = 2;
        let t = lower(&rows, 0, &[false, false, true]).unwrap();
        assert_eq!(t.problem.step(&[0], 511), [2]);
        let deep: Vec<_> = (0..300).map(|i| vec![(i + 1).min(299)]).collect();
        assert!(lower(&deep, 0, &[false; 300]).is_none());
    }
}
