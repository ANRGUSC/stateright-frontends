module publisher::escrow {
    use publisher::roles;

    struct Order has key {
        buyer: address,
        seller: address,
        locked: u64,
        paid: u64,
        returned: u64,
    }

    public entry fun open(admin: &signer, buyer: address, seller: address, amount: u64) {
        roles::check(admin, @publisher);
        assert!(amount > 0 && buyer != seller, 10);
        move_to(admin, Order { buyer, seller, locked: amount, paid: 0, returned: 0 });
    }

    // Either the buyer accepts delivery or the seller cancels the order.
    public entry fun settle(caller: &signer, delivered: bool) acquires Order {
        let order = borrow_global_mut<Order>(@publisher);
        assert!(order.locked > 0, 11);
        if (delivered) {
            roles::check(caller, order.buyer);
            order.paid = order.locked;
        } else {
            roles::check(caller, order.seller);
            order.returned = order.locked;
        };
        order.locked = 0;
    }
}
