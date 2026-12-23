module demo::machine;
#[test_only]
use sui::test_scenario as ts;

public struct Sale has key {
    id: UID, seller: address, winner: address, high: u64,
    deposits: u64, refunds: u64, proceeds: u64, closed: bool,
}

public fun bid(sale: &mut Sale, amount: u64, ctx: &TxContext) {
    if (sale.closed || amount <= sale.high) return;
    sale.deposits = sale.deposits + amount;
    sale.refunds = sale.refunds + sale.high;
    sale.high = amount;
    sale.winner = ctx.sender();
}

public fun close(sale: &mut Sale, ctx: &TxContext) {
    if (!sale.closed && ctx.sender() == sale.seller) {
        sale.closed = true;
        sale.proceeds = sale.high;
    }
}

#[test_only]
public fun observe(actions: vector<u8>): u64 {
    let mut s = ts::begin(@0xC);
    transfer::share_object(Sale {
        id: object::new(ts::ctx(&mut s)), seller: @0xC, winner: @0x0,
        high: 0, deposits: 0, refunds: 0, proceeds: 0, closed: false,
    });
    actions.do!(|a| {
        ts::next_tx(&mut s, if (a == 0) @0xA else if (a == 1) @0xB else @0xC);
        let mut sale = ts::take_shared<Sale>(&s);
        if (a == 2) close(&mut sale, ts::ctx(&mut s))
        else bid(&mut sale, if (a == 0) 2 else 5, ts::ctx(&mut s));
        ts::return_shared(sale);
    });
    ts::next_tx(&mut s, @0xC);
    let sale = ts::take_shared<Sale>(&s);
    let winner = if (sale.winner == @0xA) 1 else if (sale.winner == @0xB) 2 else 0;
    let out = sale.high + 10 * sale.deposits + 100 * sale.refunds + 1000 * sale.proceeds
        + (if (sale.closed) 10000 else 0) + 100000 * winner;
    ts::return_shared(sale);
    ts::end(s);
    out
}
