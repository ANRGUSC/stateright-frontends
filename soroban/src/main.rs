mod history;
use soroban_counter::Counter;
use soroban_sdk::{testutils::Ledger, Env, IntoVal, Symbol, Val, Vec};

fn number(raw: &str) -> Result<u32, String> {
    raw.parse().map_err(|_| format!("expected u32: {raw}"))
}

// Each process runs a complete prefix. The observation is made only at the end.
fn run(wasm: Option<&[u8]>, read: &str, actions: &[String]) -> Result<u32, String> {
    let mut env = Env::default();
    env.set_config(soroban_sdk::testutils::EnvTestConfig {
        capture_snapshot_at_drop: false,
        ..Default::default()
    });
    env.ledger().set_sequence_number(1);
    env.ledger().set_timestamp(0);
    let id = match wasm {
        Some(bytes) => env.register(bytes, ()),
        None => env.register(Counter, ()),
    };
    for action in actions {
        if let Some(raw) = action.strip_prefix("@advance:") {
            let steps = number(raw)?;
            let ledger = env.ledger();
            let seq = ledger
                .sequence()
                .checked_add(steps)
                .ok_or("ledger overflow")?;
            let time = ledger.timestamp() + u64::from(steps) * 5;
            ledger.set_sequence_number(seq);
            ledger.set_timestamp(time);
            continue;
        }
        let mut fields = action.split(':');
        let name = fields.next().unwrap();
        if wasm.is_none() && !matches!(name, "inc" | "reset" | "add_after") {
            return Err(format!("unknown action {action}"));
        }
        let mut args = Vec::<Val>::new(&env);
        for field in fields {
            args.push_back(number(field)?.into_val(&env));
        }
        env.invoke_contract::<Val>(&id, &Symbol::new(&env, name), args);
    }
    Ok(env.invoke_contract::<u32>(&id, &Symbol::new(&env, read), Vec::new(&env)))
}

fn main() -> Result<(), String> {
    let args: std::vec::Vec<_> = std::env::args().skip(1).collect();
    let result = match args.as_slice() {
        [flag, path] if flag == "--spec" => {
            let bytes = std::fs::read(path).map_err(|e| e.to_string())?;
            let spec = soroban_spec::read::from_wasm(&bytes).map_err(|e| e.to_string())?;
            println!("{}", serde_json::json!(spec));
            return Ok(());
        }
        [flag, path, calls @ ..] if flag == "--history" => {
            let bytes = std::fs::read(path).map_err(|e| e.to_string())?;
            println!("{}", history::run(&bytes, calls)?);
            return Ok(());
        }
        [flag, path, read, calls @ ..] if flag == "--wasm" => {
            let bytes = std::fs::read(path).map_err(|e| e.to_string())?;
            run(Some(&bytes), read, calls)
        }
        calls => run(None, "read", calls),
    };
    println!("{}", result?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn instance_storage_and_isolation() {
        let check = |calls: &[&str]| {
            run(
                None,
                "read",
                &calls
                    .iter()
                    .map(|s| s.to_string())
                    .collect::<std::vec::Vec<_>>(),
            )
        };
        assert_eq!(check(&["inc", "inc"]), Ok(2));
        assert_eq!(check(&[]), Ok(0));
        assert_eq!(check(&["inc", "reset"]), Ok(0));
        assert_eq!(check(&["add_after:4:2"]), Ok(0));
        assert_eq!(check(&["@advance:1", "add_after:4:2"]), Ok(4));
        assert!(check(&["@advance:4294967295"]).is_err());
        assert!(check(&["invalid"]).is_err());
    }
}
