module demo::machine;
#[test_only]
use sui::test_scenario as ts;

public struct Book has key {
    id: UID, owner: address, delegate: address,
    balance: u64, received: u64, allowance: u64,
}

public fun approve(b: &mut Book, amount: u64, ctx: &TxContext) {
    if (ctx.sender() == b.owner) b.allowance = amount
}

public fun pay(b: &mut Book, amount: u64, ctx: &TxContext) {
    if (amount > b.balance) return;
    if (ctx.sender() != b.owner) {
        if (ctx.sender() != b.delegate || amount > b.allowance) return;
        b.allowance = b.allowance - amount;
    };
    b.balance = b.balance - amount;
    b.received = b.received + amount;
}

#[test_only]
public fun observe(actions: vector<u8>): u64 {
    let mut s = ts::begin(@0xA);
    transfer::share_object(Book {
        id: object::new(ts::ctx(&mut s)), owner: @0xA, delegate: @0xB,
        balance: 6, received: 0, allowance: 0,
    });
    actions.do!(|a| {
        ts::next_tx(&mut s, if (a == 1) @0xB else @0xA);
        let mut b = ts::take_shared<Book>(&s);
        if (a == 0) approve(&mut b, 3, ts::ctx(&mut s))
        else pay(&mut b, if (a == 1) 2 else 3, ts::ctx(&mut s));
        ts::return_shared(b);
    });
    ts::next_tx(&mut s, @0xA);
    let b = ts::take_shared<Book>(&s);
    let out = b.balance + 10 * b.received + 100 * b.allowance;
    ts::return_shared(b);
    ts::end(s);
    out
}
