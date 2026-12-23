// A transaction-local marker permits a dependency-free account equality test.
// No completed transaction leaves a marker in storage.
module publisher::roles {
    struct Present has key {}

    public fun check(caller: &signer, required: address) acquires Present {
        move_to(caller, Present {});
        assert!(exists<Present>(required), 1);
        let Present {} = move_from<Present>(required);
    }
}
