---- MODULE Wide ----
EXTENDS Naturals
VARIABLE n
Init == n = 0
Next == IF n = 0 THEN n' \in 1..512 ELSE IF n = 512 THEN n' = 513 ELSE UNCHANGED n
Safe == n <= 513
====
