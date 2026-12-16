//! Compare two native checkers on one harness. Never promote a one-sided
//! result to agreement. Store evidence only when explicitly requested.
use serde_json::{json, Value};
use std::io::{self, BufRead, BufReader, Write};
use std::process::{Child, Command, Stdio};
use std::{env, fs};
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const VERSION: &str = "stateright/1";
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
fn run(
    binary: &str,
    backend: &str,
    req: &Value,
    rows: &mut Vec<Value>,
    cached: bool,
) -> Result<Value> {
    // Resolve the sibling first so a release works outside PATH.
    let sibling =
        env::current_exe()?.with_file_name(format!("{}{}", binary, env::consts::EXE_SUFFIX));
    let mut child = Worker(
        Command::new(if sibling.is_file() {
            sibling
        } else {
            binary.into()
        })
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?,
    );
    let mut input = child.0.stdin.take().unwrap();
    let mut output = BufReader::new(child.0.stdout.take().unwrap());
    send(&mut input, req)?;
    loop {
        let msg = receive(&mut output)?;
        if msg["version"] != VERSION {
            return Err("wrong child protocol".into());
        }
        if let Some(id) = msg.get("expand") {
            let i = usize::try_from(id.as_u64().ok_or("invalid expansion")?)?;
            if i > rows.len() {
                return Err("non-dense state table".into());
            }
            if !cached || i == rows.len() {
                send(&mut io::stdout(), &msg)?;
                let row = receive(&mut io::stdin().lock())?;
                if i == rows.len() {
                    rows.push(row)
                } else if rows[i] != row {
                    return Err(format!(
                        "state {i} changed on re-expansion (check keys and determinism)"
                    )
                    .into());
                }
            }
            send(&mut input, &rows[i])?;
        } else {
            drop(input);
            if !child.0.wait()?.success()
                || msg["backend"] != backend
                || msg["results"].as_array().ok_or("missing results")?.len()
                    != req["queries"].as_array().ok_or("missing queries")?.len()
            {
                return Err(format!("invalid {backend} response").into());
            }
            return Ok(msg);
        }
    }
}
fn main() -> Result<()> {
    let request = receive(&mut io::stdin().lock())?;
    let mut rows = Vec::new();
    let replay = env::var_os("SR_REPLAY")
        .map(|path| -> Result<Value> {
            Ok(serde_json::from_reader(BufReader::new(fs::File::open(
                path,
            )?))?)
        })
        .transpose()?;
    let tl = run(
        "stateright-engine",
        "stateright-tl",
        &request,
        &mut rows,
        false,
    )?;
    let up = run(
        "stateright-upstream",
        "stateright",
        &request,
        &mut rows,
        env::var_os("SR_CACHE_ROWS").as_deref() == Some(std::ffi::OsStr::new("1")),
    )?;
    let mut merged = tl.clone();
    merged["backend"] = json!("both");
    let mut mismatch = Vec::new();
    for k in ["states", "edges", "depth"] {
        if tl["complete"][k] != up["complete"][k] {
            mismatch.push(format!("graph {k} differs"))
        }
    }
    for (i, r) in merged["results"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .enumerate()
    {
        let a = &tl["results"][i];
        let b = &up["results"][i];
        if a["verdict"] == "Inconclusive" || b["verdict"] == "Inconclusive" {
            let summary = |x: &Value| {
                format!(
                    "{} {}",
                    x["verdict"].as_str().unwrap_or("?"),
                    x["reason"].as_str().unwrap_or("")
                )
                .trim_end()
                .to_owned()
            };
            *r = json!({"verdict":"Inconclusive","reason":format!("TL={} | upstream={}",summary(a),summary(b))});
        } else if a["verdict"] != b["verdict"] {
            mismatch.push(format!(
                "query {i}: TL {} vs upstream {}",
                a["verdict"], b["verdict"]
            ));
        }
    }
    if let Some(old) = replay {
        if old["format"] != "sr-evidence/1"
            || old["request"] != request
            || old["rows"].as_array() != Some(&rows)
        {
            return Err("recorded model, formula, or successor table changed".into());
        }
        for (k, new) in [("tl", &tl), ("upstream", &up)] {
            let before = old[k]["results"]
                .as_array()
                .ok_or("missing saved verdicts")?;
            if before.len() != new["results"].as_array().unwrap().len()
                || before
                    .iter()
                    .enumerate()
                    .any(|(i, r)| r["verdict"] != new["results"][i]["verdict"])
            {
                mismatch.push(format!("{k} changed since recording"))
            }
        }
    }
    if let Some(path) = env::var_os("SR_RECORD") {
        let mut writer = io::BufWriter::new(fs::File::create_new(path)?);
        serde_json::to_writer(
            &mut writer,
            &json!({"format":"sr-evidence/1","request":request,"rows":rows,"tl":tl,"upstream":up,"differences":mismatch}),
        )?;
        writer.flush()?;
    }
    if !mismatch.is_empty() {
        return Err(mismatch.join(", ").into());
    }
    send(&mut io::stdout(), &merged)
}
