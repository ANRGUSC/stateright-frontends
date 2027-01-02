//! A declarative transition system is itself the specification. Do not use a
//! caller-supplied formula as evidence about an unrelated callback model.
use serde::Deserialize;
use serde_json::{json, Value};
use srtl_symbolic::{induction::Answer, Backend, Expr, Options, Problem, Verdict};
use std::time::{Duration, Instant};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    version: String,
    initial: Vec<u64>,
    choices: u64,
    next: Vec<Value>,
    bad: Value,
    depth: usize,
}

fn parse(v: &Value, budget: &mut usize) -> Option<Expr> {
    use Expr::*;
    *budget = budget.checked_sub(1)?;
    if let Some(c) = v.as_u64() {
        return Some(Const(c));
    }
    if v.as_str() == Some("input") {
        return Some(Input);
    }
    match v.as_array()?.as_slice() {
        [op, i] if op == "state" => Some(State(i.as_u64()?.try_into().ok()?)),
        [op, a, b] => {
            let left = parse(a, budget)?.into();
            match op.as_str()? {
                "div" => Some(Div(left, b.as_u64()?)),
                "mod" => Some(Mod(left, b.as_u64()?)),
                other => {
                    let right = parse(b, budget)?.into();
                    Some(match other {
                        "add" => Add(left, right),
                        "sub" => Sub(left, right),
                        "mul" => Mul(left, right),
                        "lt" => Lt(left, right),
                        "eq" => Eq(left, right),
                        _ => return None,
                    })
                }
            }
        }
        [op, c, t, f] if op == "if" => Some(Ite(
            parse(c, budget)?.into(),
            parse(t, budget)?.into(),
            parse(f, budget)?.into(),
        )),
        _ => None,
    }
}

pub fn check(raw: Value) -> crate::protocol::Result<Value> {
    let req: Request = serde_json::from_value(raw)?;
    let mut budget = 4096;
    let p = Problem {
        initial: req.initial,
        choices: req.choices,
        next: req
            .next
            .iter()
            .map(|v| parse(v, &mut budget))
            .collect::<Option<Vec<_>>>()
            .ok_or("invalid arithmetic update")?,
        bad: parse(&req.bad, &mut budget).ok_or("invalid state predicate")?,
    };
    // Even a zero-step query must describe a well-formed transition.
    p.validate(req.depth.max(1))?;
    let backend = match std::env::var("SR_SYMBOLIC").as_deref() {
        Ok("off" | "bfs") => Backend::Bfs,
        Ok("manyan") => Backend::Manyan,
        Ok("z3") => Backend::Z3,
        Ok("auto" | "audit") | Err(_) => Backend::Auto,
        _ => return Err("invalid SR_SYMBOLIC".into()),
    };
    let opt = Options {
        backend,
        timeout: Duration::from_secs(4),
        ..Options::default()
    };
    let start = Instant::now();
    let (answer, policy) = p.dispatch(req.depth, &opt);
    let mut response = json!({"version":req.version,"depth":req.depth,"policy":policy,"scope":"arithmetic model","us":start.elapsed().as_micros()});
    match answer {
        Answer::Proved => {
            response["verdict"] = json!("proved");
            response["backend"] = json!("Spock");
        }
        Answer::Bounded(out) => {
            response["attempts"] = json!(out
                .attempts
                .iter()
                .map(|(b, r)| json!({"backend":format!("{b:?}"),"reason":r}))
                .collect::<Vec<_>>());
            response["backend"] = json!(out.attempts.last().map(|(b, _)| format!("{b:?}")));
            match out.verdict {
                Verdict::SafeThrough(d) if d == req.depth => {
                    response["verdict"] = json!("safe_through")
                }
                Verdict::Violation(inputs) => {
                    if p.replay(&inputs, req.depth) != Verdict::Violation(inputs.clone()) {
                        return Err("arithmetic replay failed".into());
                    }
                    response["verdict"] = json!("violation");
                    response["inputs"] = json!(inputs)
                }
                Verdict::Unknown(e) => {
                    response["verdict"] = json!("unknown");
                    response["reason"] = json!(e)
                }
                _ => return Err("incorrect horizon".into()),
            }
        }
    }
    Ok(response)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reject_ambiguous_or_unsafe_arithmetic() {
        let mut req = json!({"version":"stateright/arithmetic-1","initial":[0],"choices":4,"depth":3,"next":[0],"bad":0});
        for bad in [
            json!(["state", 1]),
            json!("input"),
            json!(["div", 1, 0]),
            json!(["sub", 0, 1]),
            json!(["unsupported", 2, 4]),
            json!(-1),
        ] {
            req["bad"] = bad;
            assert!(check(req.clone()).is_err());
        }
        req["bad"] = json!(0);
        req["fair"] = json!([]);
        assert!(check(req).is_err());
    }
}
