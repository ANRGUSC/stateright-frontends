"""Reviewed call recipes. Each returns test body and expected integer observation."""


def coin(h):
    amount = sum(h)
    return (
        "c::publish_balance(&alice); c::publish_balance(&bob);"
        "c::mint(&alice, @0x42, 8);"
        + "".join(f"c::transfer(&alice, @0xb, {a});" for a in h)
        + f"assert!(c::balance_of(@0xb) == {amount} && c::balance_of(@0x42) == {8-amount}, 11);",
        amount,
    )


def bucket(h):
    body = "let q = c::new<u64,u64>(2);"
    for i, a in enumerate(h):
        body += f"c::add(&mut q, {i}, {a});"
    body += f"assert!(c::length(&q) == {len(h)}, 11);"
    for i, a in enumerate(h):
        body += f"assert!(c::remove(&mut q, &{i}u64) == {a}, 12);"
    return body + "c::destroy_empty(q);", sum(h)


def vector(h):
    body = "let q = c::empty<u64>(2);"
    for a in h:
        body += f"c::push_back(&mut q, {a});"
    body += f"assert!(c::length(&q) == {len(h)}, 11);"
    for v in reversed(h):
        body += f"assert!(c::pop_back(&mut q) == {v}, 12);"
    return body + "c::destroy_empty(q);", sum(h)


def deque(h):
    expected = []
    body = "let q = c::new<u64>(4);"
    for a in h:
        expected.insert(0 if a == 1 else len(expected), a)
        body += f"c::push_{'front' if a == 1 else 'back'}(&mut q, {a});"
    body += f"assert!(c::length(&q) == {len(h)}, 11);"
    for v in expected:
        body += f"assert!(c::pop_front(&mut q) == {v}, 12);"
    return body + "assert!(c::is_empty(&q), 13);", sum(expected)


APTOS = {
    "named_addr::basic_coin": ("send_one", "send_two", coin),
    "dao_platform::bucket_table": ("add_one", "add_two", bucket),
    "post_mint_reveal_nft::big_vector": ("append_one", "append_two", vector),
    "ring_deque::ring_deque": ("push_front", "push_back", deque),
}
