module sequence {
  var n: int
  action init = n' = 0
  action inc = n' = n + 1
  action reset = n' = 0
  action twice = inc.then(inc)
  action step = if (n == 0) twice.expect(n == 2) else reset
  action repeated = 2.reps(i => inc)
  val safe = n == 0 or n == 2
  temporal progress = always(enabled(inc))
  temporal response = (n == 0).leadsTo(n == 2)
  temporal update = always(next(n) != n)
  temporal legal = always(step.orKeep(Set(n)))
  temporal changing = always(step.mustChange(Set(n)))
  temporal fairReset = reset.weakFair(Set(n))
  temporal fairStep = step.strongFair(Set(n))
  action local = { action bump(k: int): bool = n' = n + k
    bump(2) }
  action indexed = 3.reps(i => n' = n + i)
  action localValue = { pure def plus(k: int): int = k + 2
    n' = plus(n) }
  action wrong = inc.expect(n == 42)
  action branch = any { inc, reset }.then(inc)
  run check = init.then(step).expect(n == 2).then(step).expect(n == 0)
}
