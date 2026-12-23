#![no_std]
mod common;
use common::{encode, load, save, State};
use soroban_sdk::{contract, contractimpl, Env};

// Buyer starts with 12 units. A fixed-price order closes at ledger 3.
const INITIAL: State = (12, 0, 0, 0);
const PRICE: u32 = 8;
const DEADLINE: u32 = 3;

#[contract]
pub struct Escrow;

#[contractimpl]
impl Escrow {
    pub fn deposit(env: Env, amount: u32) {
        let (buyer, _, _, phase) = load(&env, INITIAL);
        if phase == 0 && amount == PRICE && env.ledger().sequence() < DEADLINE {
            save(&env, (buyer - amount, amount, 0, 1));
        }
    }

    pub fn accept(env: Env) {
        let (buyer, held, _, phase) = load(&env, INITIAL);
        if phase == 1 && env.ledger().sequence() < DEADLINE {
            save(&env, (buyer, 0, held, 2));
        }
    }

    pub fn reclaim(env: Env) {
        let (buyer, held, _, phase) = load(&env, INITIAL);
        if phase == 1 && env.ledger().sequence() >= DEADLINE {
            save(&env, (buyer + held, 0, 0, 3));
        }
    }

    pub fn observe(env: Env) -> u32 {
        encode(load(&env, INITIAL))
    }
}
