//! Execute a generated sequence of typed calls against one fresh Wasm instance.
use serde_json::{json, Value};
use soroban_sdk::{
    testutils::Address as _, xdr::ScVal, Address, Env, IntoVal, Symbol, TryFromVal, Val, Vec,
};

pub fn run(wasm: &[u8], calls: &[String]) -> Result<Value, String> {
    let mut env = Env::default();
    env.set_config(soroban_sdk::testutils::EnvTestConfig {
        capture_snapshot_at_drop: false,
        ..Default::default()
    });
    env.mock_all_auths();
    let actors = [Address::generate(&env), Address::generate(&env)];
    let id = env.register(wasm, ());
    let mut results = vec![];
    for raw in calls {
        let (name, fields): (String, std::vec::Vec<Value>) =
            serde_json::from_str(raw).map_err(|e| e.to_string())?;
        let mut args = Vec::<Val>::new(&env);
        for field in fields {
            let arg = if let Some(n) = field.get("actor") {
                let i = n.as_u64().ok_or("invalid actor")?;
                actors.get(i as usize).ok_or("unknown actor")?.into_val(&env)
            } else {
                let val: ScVal = serde_json::from_value(field).map_err(|e| e.to_string())?;
                Val::try_from_val(&env, &val).map_err(|_| "invalid input")?
            };
            args.push_back(arg);
        }
        let result = env.invoke_contract::<Val>(&id, &Symbol::new(&env, &name), args);
        results.push(ScVal::try_from_val(&env, &result).map_err(|_| "invalid output")?);
    }
    Ok(json!(results))
}
