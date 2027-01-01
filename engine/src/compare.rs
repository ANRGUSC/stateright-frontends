//! Compare native checkers on one harness. Never promote a one-sided
//! result to agreement. Store evidence only when explicitly requested.
#[path = "../../common/protocol.rs"]
#[allow(dead_code)]
mod protocol;
use protocol::run_log::RunLog;
use protocol::{receive as from_client, send as to_client, *};
use serde::Deserialize;
use serde_json::{json, Value};
use std::env;
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, Command, Stdio};
struct Worker(Child);
impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}
fn receive(reader: &mut impl BufRead) -> Result<Value> {
    let mut line = String::new();
    if reader.read_line(&mut line)? == 0 {
        return Err("peer closed without a message".into());
    }
    Ok(serde_json::from_str(&line)?)
}
fn send(out: &mut impl Write, msg: &Value) -> Result<()> {
    serde_json::to_writer(&mut *out, msg)?;
    writeln!(out)?;
    out.flush()?;
    Ok(())
}
/// Kinds a checker has been told about. All processes number them alike.
#[derive(Default)]
struct Sent {
    states: usize,
    actions: usize,
}
fn send_rows(
    out: &mut impl Write,
    client: &Client,
    from: usize,
    count: usize,
    sent: &mut Sent,
) -> Result<()> {
    let kinds = &client.kinds;
    let mut text = Vec::new();
    if sent.states < kinds.states.len() || sent.actions < kinds.actions.len() {
        let new = Definitions {
            states: kinds.states[sent.states..].to_vec(),
            actions: kinds.actions[sent.actions..].to_vec(),
        };
        serde_json::to_writer(&mut text, &new)?;
        (sent.states, sent.actions) = (kinds.states.len(), kinds.actions.len());
    }
    let mut body: Vec<u32> = Vec::new();
    for id in from..from + count {
        let steps = client.rows.steps(id);
        body.extend([client.rows.sources[id], u32::try_from(steps.len())?]);
        body.extend(steps.iter().flat_map(|s| [s.kind, s.to]));
    }
    let bytes = |words: &[u32]| -> Vec<u8> { words.iter().flat_map(|w| w.to_le_bytes()).collect() };
    let head = [count, text.len(), body.len()].map(u32::try_from);
    let [count, text_len, body_len] = head;
    out.write_all(&bytes(&[count?, text_len?, body_len?]))?;
    out.write_all(&text)?;
    out.write_all(&bytes(&body))?;
    out.flush()?;
    Ok(())
}
#[derive(Deserialize)]
struct Expand {
    expand: usize,
    count: usize,
}
fn run(
    binary: &str,
    backend: &str,
    req: &Value,
    client: &mut Client,
    cached: bool,
    log: &mut RunLog,
) -> Result<Value> {
    log.event(
        "dispatch",
        "running",
        json!({"checker":backend,"cached_rows":cached}),
    );
    // Resolve the sibling first so a release works outside PATH.
    let sibling =
        env::current_exe()?.with_file_name(format!("{}{}", binary, env::consts::EXE_SUFFIX));
    let mut child = Worker(
        Command::new(if sibling.is_file() {
            sibling
        } else {
            binary.into()
        })
        .env_remove("SR_RECORD")
        .env_remove("SR_REPLAY")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?,
    );
    let mut input = child.0.stdin.take().unwrap();
    let mut output = BufReader::new(child.0.stdout.take().unwrap());
    // The checkers always get blocks, whatever the client speaks.
    let mut req = req.clone();
    req["version"] = json!(BATCHED);
    send(&mut input, &req)?;
    let mut sent = Sent::default();
    loop {
        let msg = receive(&mut output)?;
        if msg["version"] != BATCHED {
            return Err("wrong child protocol".into());
        }
        if msg.get("expand").is_some() {
            let ask = Expand::deserialize(&msg)?;
            let held = client.rows.count().saturating_sub(ask.expand);
            let count = if cached && held > 0 {
                held.min(ask.count)
            } else {
                client.fetch(ask.expand, ask.count)?
            };
            log.rows(client, false);
            send_rows(&mut input, client, ask.expand, count, &mut sent)?;
        } else {
            drop(input);
            if !child.0.wait()?.success()
                || msg["backend"] != backend
                || msg["results"].as_array().ok_or("missing results")?.len()
                    != req["queries"].as_array().ok_or("missing queries")?.len()
            {
                return Err(format!("invalid {backend} response").into());
            }
            log.event("dispatch", "done", json!({"checker":backend}));
            // The child may not have the instrumentation (e.g. Sanguine or a released binary).
            if log.enabled() {
                let mut child_log = RunLog::new(match backend {
                    "stateright-tl" => "stateright-tl",
                    "stateright" => "stateright",
                    _ => "sanguine-tl",
                });
                child_log.report(&msg);
            }
            return Ok(msg);
        }
    }
}
pub fn run_comparison(all: bool) -> Result<()> {
    let request: Value = from_client()?;
    let version = request["version"].as_str().unwrap_or_default().to_owned();
    let nodes = Vec::<Node>::deserialize(&request["nodes"])?;
    let initial = Vec::<usize>::deserialize(&request["initial"])?;
    if ![SINGLE, BATCHED].contains(&version.as_str()) {
        return Err("expected stateright/1 or stateright/2".into());
    }
    let mut client = Client::new(&version, &nodes, &initial, None)?;
    let replay = load_replay()?;
    let mut log = RunLog::new(if all { "all" } else { "both" });
    log.request(&request);
    log.event("dispatch", "queued", json!({"checkers":if all {vec!["stateright-tl","stateright","sanguine-tl"]} else {vec!["stateright-tl","stateright"]}}));
    let cached = env::var_os("SR_CACHE_ROWS").as_deref() == Some(std::ffi::OsStr::new("1"));
    let tl = run(
        "stateright-engine",
        "stateright-tl",
        &request,
        &mut client,
        false,
        &mut log,
    )?;
    let up = run(
        "stateright-upstream",
        "stateright",
        &request,
        &mut client,
        cached,
        &mut log,
    )?;
    let sanguine = if all {
        Some(run(
            "sanguine-engine",
            "sanguine-tl",
            &request,
            &mut client,
            cached,
            &mut log,
        )?)
    } else {
        None
    };
    let mut reports = vec![("tl", &tl), ("upstream", &up)];
    if let Some(ref sg) = sanguine {
        reports.push(("sanguine", sg));
    }
    let mut merged = tl.clone();
    merged["version"] = json!(version);
    merged["backend"] = json!(if all { "all" } else { "both" });
    let mut mismatch = Vec::new();
    for (name, report) in reports.iter().skip(1) {
        for k in ["states", "edges", "depth"] {
            if tl["complete"][k] != report["complete"][k] {
                mismatch.push(format!("graph {k} differs: TL vs {name}"));
            }
        }
        if tl.get("complete").is_some() != report.get("complete").is_some() {
            mismatch.push(format!("graph completeness differs: TL vs {name}"));
        }
    }
    let mut comparison = Vec::new();
    for (i, r) in merged["results"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .enumerate()
    {
        let mut definitive = None;
        let mut summary = Vec::new();
        let mut verdicts = serde_json::Map::new();
        let mut inconclusive = false;
        for &(name, report) in &reports {
            let x = &report["results"][i];
            let verdict = x["verdict"].as_str().ok_or("missing child verdict")?;
            let reach = request["queries"][i]["kind"] == "reach";
            let valid = match verdict {
                "Inconclusive" => {
                    inconclusive = true;
                    x.get("trace").is_none() && x["reason"].as_str().is_some_and(|s| !s.is_empty())
                }
                "Verified" | "Unreachable" | "Violated" | "Witness" => {
                    report.get("complete").is_some()
                        && reach == matches!(verdict, "Witness" | "Unreachable")
                        && x.get("trace").is_some() == matches!(verdict, "Witness" | "Violated")
                }
                _ => false,
            };
            if !valid {
                return Err(format!("invalid {name} verdict for query {i}").into());
            }
            if verdict != "Inconclusive" {
                if let Some((other_name, other_verdict)) = definitive {
                    if verdict != other_verdict {
                        mismatch.push(format!(
                            "query {i}: {other_name} {other_verdict} vs {name} {verdict}"
                        ));
                    }
                } else {
                    definitive = Some((name, verdict));
                }
            }
            let label = if name == "tl" { "TL" } else { name };
            summary.push(
                format!("{label}={verdict} {}", x["reason"].as_str().unwrap_or(""))
                    .trim_end()
                    .to_owned(),
            );
            let backend = report["backend"].as_str().ok_or("missing backend")?;
            verdicts.insert(backend.to_owned(), json!(verdict));
        }
        if inconclusive {
            *r = json!({"verdict":"Inconclusive","reason":summary.join(" | ")});
        }
        comparison.push(Value::Object(verdicts));
    }
    if all {
        merged["comparison"] = json!(comparison);
    }
    log.rows(&client, true);
    log.event("evidence", "running", json!({"comparison":true}));
    if !mismatch.is_empty() {
        log.event("evidence", "error", json!({"differences":mismatch}));
    }
    check_and_record(request, &client, &reports, replay, mismatch)?;
    log.event("evidence", "done", json!({"record_requested":env::var_os("SR_RECORD").is_some(),"replay_requested":env::var_os("SR_REPLAY").is_some(),"comparison":true}));
    log.report(&merged);
    to_client(merged)
}
