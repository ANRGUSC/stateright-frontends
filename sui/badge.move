module demo::machine;

#[test_only]
use sui::test_scenario as ts;

public struct Badge has key {
    id: UID,
    points: u64,
}

public fun mint(owner: address, ctx: &mut TxContext) {
    transfer::transfer(Badge { id: object::new(ctx), points: 0 }, owner)
}

public fun award(b: &mut Badge) {
    b.points = b.points + 1
}

public fun send(b: Badge, to: address) {
    transfer::transfer(b, to)
}

// Both actors can award one point or hand the badge to the other actor.
// Encode the observation as 2 * points + owner index.
#[test_only]
public fun observe(actions: vector<u8>): u64 {
    let mut owner = @0xA;
    let mut s = ts::begin(owner);
    mint(owner, ts::ctx(&mut s));
    actions.do!(|action| {
        ts::next_tx(&mut s, owner);
        let mut b = ts::take_from_sender<Badge>(&s);
        if (action == 0) {
            award(&mut b);
            ts::return_to_sender(&s, b);
        } else {
            assert!(action == 1, 10);
            owner = if (owner == @0xA) @0xB else @0xA;
            send(b, owner);
        }
    });
    ts::next_tx(&mut s, owner);
    let b = ts::take_from_sender<Badge>(&s);
    let result = b.points * 2 + (if (owner == @0xA) 0 else 1);
    ts::return_to_sender(&s, b);
    ts::end(s);
    result
}
