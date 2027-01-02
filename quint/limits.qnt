module limits {
 const N: int
 assume positive = N > 0
 var x: int
 action init = x' = 0
 action step = x' = (x+1) % N
 val safe = x < N
}
