module channel {
  var n: int
  action init = n' = 0
  action deliver = all { n >= 0, n < 2, n' = n + 1 }
  action lose = all { n < 2, n' = -n - 1 }
  action retry = all { n < 0, n' = -n - 1 }
  action step = any { all { n >= 0, any { deliver, lose } }, retry }
  val safe = -2 <= n and n <= 2
  val lossless = n >= 0
  val done = n == 2
  temporal weakDelivery = deliver.weakFair(Set(n)).implies(eventually(done))
  temporal strongDelivery = deliver.strongFair(Set(n)).implies(eventually(done))
}
