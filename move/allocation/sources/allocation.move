module publisher::allocation {
    struct Pool has key { remaining: u64, awards: u64 }
    struct Receipt has key { amount: u64 }

    public entry fun start(owner: &signer, capacity: u64) {
        move_to(owner, Pool { remaining: capacity, awards: 0 });
    }

    public entry fun claim(recipient: &signer, amount: u64) acquires Pool {
        let pool = borrow_global_mut<Pool>(@publisher);
        // A failed request must roll back even this earlier write.
        pool.awards = pool.awards + 1;
        assert!(amount <= pool.remaining, 7);
        pool.remaining = pool.remaining - amount;
        move_to(recipient, Receipt { amount });
    }
}
