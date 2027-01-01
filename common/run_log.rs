//! Optional presentation-only telemetry. No changes to wire protocol or verdicts.
use super::Client;
use serde_json::{json, Value};
use std::{
    fs::{File, OpenOptions},
    io::Write,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const SAMPLE_ROWS: usize = 128;
const SAMPLE_ACTIONS: usize = 24;
const TRACE_HOPS: usize = 200;

pub struct RunLog {
    file: Option<File>,
    backend: &'static str,
    sampled: usize,
    last_count: usize,
    last_write: Instant,
}

impl RunLog {
    pub fn new(backend: &'static str) -> Self {
        let file = std::env::var_os("SR_RUN_LOG").and_then(|p| {
            match OpenOptions::new().create(true).append(true).open(p) {
                Ok(f) => Some(f),
                Err(e) => {
                    eprintln!("Run inspector disabled: {e}");
                    None
                }
            }
        });
        Self {
            file,
            backend,
            sampled: 0,
            last_count: 0,
            last_write: Instant::now(),
        }
    }

    pub fn enabled(&self) -> bool {
        self.file.is_some()
    }

    /// A complete JSON line is the unit of observation. The UI ignores an unfinished
    /// trailing line. Comparison workers run sequentially; use one file per run.
    pub fn event(&mut self, stage: &str, status: &str, data: Value) {
        let Some(file) = &mut self.file else { return };
        let event = json!({
            "format":"modelcheck-run/1",
            "time_ms":SystemTime::now().duration_since(UNIX_EPOCH)
                .unwrap_or_default().as_millis() as u64,
            "backend":self.backend,
            "process":std::process::id(),
            "stage":stage,"status":status,"data":data
        });
        let result = serde_json::to_vec(&event)
            .map_err(std::io::Error::other)
            .and_then(|mut line| {
                line.push(b'\n');
                file.write_all(&line)
            });
        if let Err(e) = result {
            eprintln!("Run inspector disabled: {e}");
            self.file = None;
        }
    }

    pub fn request(&mut self, raw: &Value) {
        if self.enabled() {
            self.event("properties", "done", json!({"request":raw}));
            self.event("explore", "running", json!({}));
        }
    }

    /// Rows received may include lookahead from a batch, especially with a bound.
    /// Do not claim these counts are exact graph statistics until exploration ends.
    pub fn rows(&mut self, client: &Client, force: bool) {
        let n = client.rows.count();
        if !self.enabled() || (!force && n == self.last_count) {
            return;
        }
        let upto = n.min(SAMPLE_ROWS);
        if !force && upto == self.sampled && self.last_write.elapsed() < Duration::from_millis(500)
        {
            return;
        }
        let preview: Vec<Value> = (self.sampled..upto)
            .map(|id| {
                let steps = client.rows.steps(id);
                let actions: Vec<_> = steps
                    .iter()
                    .take(SAMPLE_ACTIONS)
                    .map(|s| {
                        let k = &client.kinds.actions[s.kind as usize];
                        json!({"name":k.name,"to":s.to,"truth":k.truth})
                    })
                    .collect();
                json!({"id":id,"truth":client.kinds.states[client.rows.sources[id] as usize],
                    "actions":actions,"omitted_actions":steps.len()-actions.len()})
            })
            .collect();
        self.sampled = upto;
        self.last_count = n;
        self.last_write = Instant::now();
        self.event(
            "explore",
            "running",
            json!({
                "received_rows":n,"discovered_ids":client.known,
                "preview":preview,"preview_limit":SAMPLE_ROWS,"per_row_action_limit":SAMPLE_ACTIONS
            }),
        );
    }

    pub fn query_start(&mut self, i: usize) {
        if self.enabled() {
            self.event("check", "running", json!({"query_index":i}));
        }
    }
    pub fn query_finish(&mut self, i: usize, result: &Value) {
        if self.enabled() {
            self.event(
                "check",
                "result",
                json!({"query_index":i,"result":compact_result(result)}),
            );
        }
    }
    pub fn report(&mut self, report: &Value) {
        if self.enabled() {
            let results: Vec<_> = report["results"]
                .as_array()
                .into_iter()
                .flatten()
                .map(compact_result)
                .collect();
            self.event(
                "complete",
                "done",
                json!({
                    "report":{"backend":report["backend"],"complete":report["complete"],
                    "results":results,"comparison":report["comparison"]}
                }),
            );
        }
    }
}

pub fn compact_result(result: &Value) -> Value {
    if let Some(trace) = result.get("trace") {
        let prefix = trace["prefix"].as_array().map_or(0, Vec::len);
        let cycle = trace["cycle"].as_array().map_or(0, Vec::len);
        if prefix.saturating_add(cycle) > TRACE_HOPS {
            return json!({"verdict":result["verdict"],"reason":result["reason"],
                "trace_omitted":{"start":trace["start"],"prefix_hops":prefix,"cycle_hops":cycle}});
        }
    }
    result.clone()
}
