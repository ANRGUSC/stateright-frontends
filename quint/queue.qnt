module queue {
  type Packet = { id: int, tag: str }
  var buffer: List[Packet]
  var count: int
  action start = all { buffer' = [], count' = 9007199254740993 }
  action send(i: int): bool = all {
    buffer.length() < 2,
    buffer' = buffer.append({ id: i, tag: "ok" }),
    count' = count + 1
  }
  action pop = all {
    buffer.length() > 0,
    buffer' = buffer.tail(),
    count' = count - 1
  }
  action advance = any { send(0), send(1), pop }
  val safe = count == 9007199254740993 + buffer.length()
  val empty = buffer.length() == 0
  temporal drains = always(eventually(empty))
}
