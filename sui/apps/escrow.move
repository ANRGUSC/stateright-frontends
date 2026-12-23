module demo::machine;
#[test_only]
use sui::test_scenario as ts;

public struct Escrow has key {
    id: UID, buyer: address, seller: address,
    held: u64, refunded: u64, paid: u64, delivered: bool,
}

public fun confirm(e: &mut Escrow, ctx: &TxContext) {
    if (ctx.sender() == e.seller && e.held > 0) e.delivered = true
}

public fun settle(e: &mut Escrow, ctx: &TxContext) {
    if (ctx.sender() != e.buyer) return;
    if (e.delivered) e.paid = e.paid + e.held
    else e.refunded = e.refunded + e.held;
    e.held = 0;
}

#[test_only]
public fun observe(actions: vector<u8>): u64 {
    let mut s = ts::begin(@0xA);
    transfer::share_object(Escrow {
        id: object::new(ts::ctx(&mut s)), buyer: @0xA, seller: @0xB,
        held: 5, refunded: 0, paid: 0, delivered: false,
    });
    actions.do!(|a| {
        ts::next_tx(&mut s, if (a == 1) @0xA else @0xB);
        let mut e = ts::take_shared<Escrow>(&s);
        if (a == 0) confirm(&mut e, ts::ctx(&mut s))
        else settle(&mut e, ts::ctx(&mut s));
        ts::return_shared(e);
    });
    ts::next_tx(&mut s, @0xA);
    let e = ts::take_shared<Escrow>(&s);
    let out = e.held + 10 * e.refunded + 100 * e.paid + (if (e.delivered) 1000 else 0);
    ts::return_shared(e);
    ts::end(s);
    out
}
