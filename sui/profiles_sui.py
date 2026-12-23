"""Local Sui scenario recipes for conformance.py."""


def counter(h):
    body = "c::create(s.ctx());"
    value = 0
    for a in h:
        actor = "@0xb" if a == 1 else "@0xa"
        body += f"s.next_tx({actor}); let mut v = s.take_shared<c::Counter>();"
        if a == 1:
            value += 1
            body += "c::increment(&mut v);"
        else:
            value = 2
            body += "c::set_value(&mut v, 2, s.ctx());"
        body += "ts::return_shared(v);"
    body += "s.next_tx(@0xa); let v = s.take_shared<c::Counter>();"
    body += f"assert!(c::owner(&v) == @0xa && c::value(&v) == {value}, 11); ts::return_shared(v);"
    return body, value


def owned(h):
    body = "c::create(0, @0xa, s.ctx());"
    owner, value = 0, 0
    for a in h:
        body += f"s.next_tx(@0x{10+owner:x}); let mut v = s.take_from_sender<c::Object>();"
        if a == 1:
            value = 1
            body += "c::set_value(&mut v, 1); ts::return_to_sender(&s, v);"
        else:
            owner ^= 1
            body += f"c::transfer(v, @0x{10+owner:x});"
    body += f"s.next_tx(@0x{10+owner:x}); let v = s.take_from_sender<c::Object>();"
    return body + f"assert!(c::get_value(&v) == {value}, 11); c::delete(v);", 2*owner + value


def color(h):
    body = "let mut v = c::new(0,0,0,s.ctx()); let blue = c::new(0,0,255,s.ctx());"
    for a in h:
        body += "c::update(&mut v,255,0,0);" if a == 1 else "c::copy_into(&blue,&mut v);"
    value = h[-1] if h else 0
    body += "let (r,g,b) = c::get_color(&v);"
    body += f"assert!(r == {255*(value==1)} && g == 0 && b == {255*(value==2)}, 11);"
    return body + "c::delete(v); c::delete(blue);", value


def warrior(h):
    body = "let mut w = c::new_warrior(s.ctx());"
    for i, a in enumerate(h):
        if i:
            body += "transfer::public_transfer(c::unequip(&mut w), @0xb);"
        body += f"let sword = c::new_sword({a}, s.ctx()); let id = object::id(&sword);"
        body += "c::equip(&mut w, sword);"
    if h:
        body += "let last = c::unequip(&mut w); assert!(object::id(&last) == id, 11);"
        body += "transfer::public_transfer(last, @0xa);"
    return body + "transfer::public_transfer(w, @0xa);", len(h)


SUI = {
    "basics::counter": ("increment", "set_two", counter),
    "basics::object_basics": ("set_one", "send", owned),
    "color_object::example": ("paint_red", "copy_blue", color),
    "simple_warrior::example": ("equip_one", "equip_two", warrior),
}
