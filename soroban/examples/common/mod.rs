// These fixtures use small units and four independently observable fields.
use soroban_sdk::{symbol_short, Env};

pub type State = (u32, u32, u32, u32);

pub fn load(env: &Env, initial: State) -> State {
    env.storage()
        .instance()
        .get(&symbol_short!("STATE"))
        .unwrap_or(initial)
}

pub fn save(env: &Env, state: State) {
    env.storage()
        .instance()
        .set(&symbol_short!("STATE"), &state);
}

pub fn encode((a, b, c, d): State) -> u32 {
    assert!(a <= 255 && b <= 255 && c <= 255 && d <= 255);
    u32::from_be_bytes([a as u8, b as u8, c as u8, d as u8])
}
