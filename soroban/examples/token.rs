#![no_std]
mod common;
use common::{encode, load, save, State};
use soroban_sdk::{contract, contractimpl, Env};

// Owner, recipient, remaining delegated allowance, cumulative delegated spend.
const INITIAL: State = (10, 0, 0, 0);

#[contract]
pub struct Token;

#[contractimpl]
impl Token {
    pub fn approve(env: Env, amount: u32) {
        let (owner, recipient, _, spent) = load(&env, INITIAL);
        if amount <= owner {
            save(&env, (owner, recipient, amount, spent));
        }
    }

    pub fn spend(env: Env, amount: u32) {
        let (owner, recipient, allowance, spent) = load(&env, INITIAL);
        if amount <= allowance && amount <= owner {
            save(
                &env,
                (
                    owner - amount,
                    recipient + amount,
                    allowance - amount,
                    spent + amount,
                ),
            );
        }
    }

    pub fn transfer(env: Env, amount: u32) {
        let (owner, recipient, allowance, spent) = load(&env, INITIAL);
        if amount <= owner {
            save(&env, (owner - amount, recipient + amount, allowance, spent));
        }
    }

    pub fn observe(env: Env) -> u32 {
        encode(load(&env, INITIAL))
    }
}
