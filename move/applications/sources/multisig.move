module publisher::multisig {
    use publisher::roles;

    struct Treasury has key {
        alice: address, bob: address, a: bool, b: bool, balance: u64, paid: u64,
    }

    public entry fun propose(admin: &signer, alice: address, bob: address) {
        roles::check(admin, @publisher);
        assert!(alice != bob, 40);
        move_to(admin, Treasury { alice, bob, a: false, b: false, balance: 10, paid: 0 });
    }

    // A single pending payment for seven units. Execute when both have voted.
    public entry fun approve(caller: &signer, bob: bool) acquires Treasury {
        let t = borrow_global_mut<Treasury>(@publisher);
        if (bob) {
            roles::check(caller, t.bob);
            assert!(!t.b, 41);
            t.b = true;
        } else {
            roles::check(caller, t.alice);
            assert!(!t.a, 41);
            t.a = true;
        };
        if (t.a && t.b) {
            t.balance = t.balance - 7;
            t.paid = 7;
        };
    }
}
