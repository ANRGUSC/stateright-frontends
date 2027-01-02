module swap {
  var x: int
  var y: int
  action init = {
    nondet i = Set(0, 1).oneOf()
    all { x' = i, y' = 2 }
  }
  action step = all { y' = x, x' = y }
  val distinct = x != y
}
