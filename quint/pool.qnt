module pool {
  pure val ids = 1.to(3)
  var free: Set[int]
  var used: int -> bool
  action init = all { free' = ids, used' = ids.mapBy(i => false) }
  action take(i: int): bool = all { free' = free.exclude(Set(i)), used' = used.set(i, true) }
  action step = { nondet j = free.oneOf() take(j) }
  val safe = ids.forall(i => free.contains(i) != used.get(i))
  val done = free == Set()
  temporal live = always(eventually(done))
}
