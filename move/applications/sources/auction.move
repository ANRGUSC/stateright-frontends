module publisher::auction {
    use publisher::roles;

    struct Lot has key {
        alice: address, bob: address,
        left: u64, right: u64, bid: u64, bob_leads: bool,
        sold: bool, proceeds: u64,
    }

    public entry fun open(admin: &signer, alice: address, bob: address) {
        roles::check(admin, @publisher);
        assert!(alice != bob, 30);
        move_to(admin, Lot { alice, bob, left: 10, right: 10, bid: 0,
                            bob_leads: false, sold: false, proceeds: 0 });
    }

    public entry fun offer(caller: &signer, bob: bool, price: u64) acquires Lot {
        let lot = borrow_global_mut<Lot>(@publisher);
        roles::check(caller, if (bob) lot.bob else lot.alice);
        assert!(!lot.sold && price > lot.bid, 31);
        if (lot.bob_leads) {
            lot.right = lot.right + lot.bid;
        } else {
            lot.left = lot.left + lot.bid;
        };
        if (bob) {
            assert!(price <= lot.right, 32);
            lot.right = lot.right - price;
        } else {
            assert!(price <= lot.left, 32);
            lot.left = lot.left - price;
        };
        lot.bob_leads = bob;
        lot.bid = price;
    }

    public entry fun close(admin: &signer) acquires Lot {
        roles::check(admin, @publisher);
        let lot = borrow_global_mut<Lot>(@publisher);
        assert!(!lot.sold && lot.bid > 0, 33);
        lot.sold = true;
        lot.proceeds = lot.bid;
        lot.bid = 0;
    }
}
