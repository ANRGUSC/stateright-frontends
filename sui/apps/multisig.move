module demo::machine;
#[test_only]
use sui::test_scenario as ts;

public struct Vault has key {
    id: UID, members: vector<address>, approvals: vector<address>,
    balance: u64, paid: u64,
}

public fun approve(v: &mut Vault, ctx: &TxContext) {
    let who = ctx.sender();
    if (v.paid == 0 && v.members.contains(&who) && !v.approvals.contains(&who))
        v.approvals.push_back(who)
}

public fun execute(v: &mut Vault) {
    if (v.approvals.length() >= 2 && v.balance >= 4 && v.paid == 0) {
        v.balance = v.balance - 4;
        v.paid = v.paid + 4;
    }
}

#[test_only]
public fun observe(actions: vector<u8>): u64 {
    let mut s = ts::begin(@0xA);
    let members = vector[@0xA, @0xB, @0xC];
    transfer::share_object(Vault {
        id: object::new(ts::ctx(&mut s)), members, approvals: vector[],
        balance: 9, paid: 0,
    });
    actions.do!(|a| {
        ts::next_tx(&mut s, if (a < 3) members[a as u64] else @0xD);
        let mut v = ts::take_shared<Vault>(&s);
        if (a == 3) execute(&mut v)
        else approve(&mut v, ts::ctx(&mut s));
        ts::return_shared(v);
    });
    ts::next_tx(&mut s, @0xA);
    let v = ts::take_shared<Vault>(&s);
    let out = v.balance + 10 * v.paid + 100 * v.approvals.length();
    ts::return_shared(v);
    ts::end(s);
    out
}
