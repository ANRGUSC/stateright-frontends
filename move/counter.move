module 0x42::machine {
    public fun initial(): u64 { 0 }

    // Zero disables an action. Other results encode the new count plus one.
    public fun step(count: u64, action: u64): u64 {
        if (action == 0 && count < 2) {
            count + 2
        } else if (action == 1 && count > 0) {
            1
        } else {
            0
        }
    }
}
