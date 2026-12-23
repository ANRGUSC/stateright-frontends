#![no_std]
mod common;
use common::{encode, load, save, State};
use soroban_sdk::{contract, contractimpl, Env};

// Available credits of the two bidders, seller proceeds and high bidder.
// Before close, the gap in total credits is the deposit held by the auction.
const INITIAL: State = (10, 10, 0, 0);

#[contract]
pub struct Auction;

#[contractimpl]
impl Auction {
    pub fn bid(env: Env, bidder: u32, amount: u32) {
        let (mut a, mut b, paid, leader) = load(&env, INITIAL);
        let held = 20 - a - b - paid;
        if paid != 0 || !(1..=2).contains(&bidder) || amount <= held || amount > 10 {
            return;
        }
        if leader == 1 {
            a += held;
        } else if leader == 2 {
            b += held;
        }
        if bidder == 1 {
            a -= amount;
        } else {
            b -= amount;
        }
        save(&env, (a, b, 0, bidder));
    }

    pub fn settle(env: Env) {
        let (a, b, paid, leader) = load(&env, INITIAL);
        if leader > 0 && paid == 0 {
            save(&env, (a, b, 20 - a - b, leader));
        }
    }

    pub fn observe(env: Env) -> u32 {
        encode(load(&env, INITIAL))
    }
}
