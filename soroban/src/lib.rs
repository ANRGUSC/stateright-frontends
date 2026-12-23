#![no_std]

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

    pub fn add_after(env: Env, amount: u32, start: u32) {
        if env.ledger().sequence() >= start {
            let next = Self::read(env.clone()).checked_add(amount).unwrap();
            env.storage().instance().set(&COUNT, &next);
        }
    }

    pub fn reset(env: Env) {
        env.storage().instance().remove(&COUNT);
    }
}
