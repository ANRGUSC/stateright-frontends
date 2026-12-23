#![no_std]
mod common;
use common::{encode, load, save, State};
use soroban_sdk::{contract, contractimpl, Env};

// One 9-unit payout proposal, approval bitmap and execution count.
const INITIAL: State = (15, 0, 0, 0);

#[contract]
pub struct Treasury;

#[contractimpl]
impl Treasury {
    pub fn approve(env: Env, member: u32) {
        let (vault, paid, mask, executions) = load(&env, INITIAL);
        if executions == 0 && member < 3 {
            save(&env, (vault, paid, mask | (1 << member), 0));
        }
    }

    pub fn revoke(env: Env, member: u32) {
        let (vault, paid, mask, executions) = load(&env, INITIAL);
        if executions == 0 && member < 3 {
            save(&env, (vault, paid, mask & !(1 << member), 0));
        }
    }

    pub fn execute(env: Env) {
        let (vault, paid, mask, executions) = load(&env, INITIAL);
        if executions == 0 && mask.count_ones() >= 2 {
            save(&env, (vault - 9, paid + 9, mask, 1));
        }
    }

    pub fn observe(env: Env) -> u32 {
        encode(load(&env, INITIAL))
    }
}
