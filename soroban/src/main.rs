use soroban_sdk::{contract, contractimpl, symbol_short, Env, Symbol};

const COUNT: Symbol = symbol_short!("COUNT");

#[contract]
pub struct Counter;

#[contractimpl]
impl Counter {
    pub fn read(env: Env) -> u32 {
        env.storage().instance().get(&COUNT).unwrap_or(0)
    }

    pub fn inc(env: Env) {
        let next = Self::read(env.clone()).checked_add(1).unwrap();
        env.storage().instance().set(&COUNT, &next);
    }

    pub fn reset(env: Env) {
        env.storage().instance().remove(&COUNT);
    }
}

fn run(actions: impl IntoIterator<Item = String>) -> Result<u32, String> {
    let mut env = Env::default();
    env.set_config(soroban_sdk::testutils::EnvTestConfig {
        capture_snapshot_at_drop: false,
        ..Default::default()
    });
    let id = env.register(Counter, ());
    let client = CounterClient::new(&env, &id);
    for action in actions {
        match action.as_str() {
            "inc" => client.inc(),
            "reset" => client.reset(),
            _ => return Err(format!("unknown action {action}")),
        }
    }
    Ok(client.read())
}

fn main() -> Result<(), String> {
    println!("{}", run(std::env::args().skip(1))?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn instance_storage_and_isolation() {
        assert_eq!(run(["inc", "inc"].map(String::from)), Ok(2));
        assert_eq!(run([]), Ok(0));
        assert_eq!(run(["inc", "reset"].map(String::from)), Ok(0));
        assert!(run(["invalid".to_string()]).is_err());
    }
}
