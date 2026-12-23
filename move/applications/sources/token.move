module publisher::token {
    use publisher::roles;

    struct Book has key {
        alice: address, bob: address, left: u64, right: u64, fees: u64,
    }

    public entry fun issue(admin: &signer, alice: address, bob: address, supply: u64) {
        roles::check(admin, @publisher);
        assert!(alice != bob && supply > 0, 20);
        move_to(admin, Book { alice, bob, left: supply, right: 0, fees: 0 });
    }

    // Charge a flat one-unit fee on a successful transfer.
    public entry fun transfer(caller: &signer, to_bob: bool, amount: u64) acquires Book {
        let book = borrow_global_mut<Book>(@publisher);
        assert!(amount > 0, 21);
        book.fees = book.fees + 1;
        if (to_bob) {
            roles::check(caller, book.alice);
            assert!(book.left > amount, 22);
            book.left = book.left - amount - 1;
            book.right = book.right + amount;
        } else {
            roles::check(caller, book.bob);
            assert!(book.right > amount, 22);
            book.right = book.right - amount - 1;
            book.left = book.left + amount;
        }
    }
}
