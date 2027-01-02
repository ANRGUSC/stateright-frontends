module wide {
  var n: int
  action init = n' = 0
  action step = {
    nondet x = (if (n == 0) 1.to(512) else if (n == 512) Set(513) else Set(n)).oneOf()
    n' = x
  }
  val safe = n <= 513
}
