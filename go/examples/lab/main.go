// Exercise eight distributed-system lessons and bounded graph families.
package main

import (
	"context"
	"fmt"
	"hash/crc32"
	"log"
	"math/bits"
	"os"
	"strconv"

	gr "github.com/ANRGUSC/stateright-frontends/go"
)

func majority(bits3 int) bool { return bits.OnesCount(uint(bits3&7)) >= 2 }
func checksum(damaged bool) uint32 {
	payload := "commit"
	if damaged {
		payload = "commiu"
	}
	return crc32.ChecksumIEEE([]byte(payload))
}
func run(lesson string, backend gr.Backend, n int, bug bool, mode gr.Mode) {
	safe := func(s int) bool {
		switch lesson {
		case "counter":
			return s <= 3
		case "mutex":
			return s != 3
		case "delivery":
			return s != 2
		case "election":
			return !(majority(s) && majority(s>>3))
		case "commit":
			return ((s&48) == 0 || (s&192) == 0) && ((s&48) == 0 || (s&3) == 3)
		case "consensus":
			return !((s&64) != 0 && (s&128) != 0)
		case "framing":
			return (s & 32) == 0
		case "repair":
			return s != 3
		case "graph":
			return s != 2
		case "stress":
			return s < n
		}
		panic(lesson)
	}
	goal := func(s int) bool {
		switch lesson {
		case "counter":
			return s == 3
		case "mutex":
			return s == 2
		case "delivery":
			return s == 1
		case "election":
			return majority(s) || majority(s>>3)
		case "commit":
			return (s&48) == 48 || (s&192) == 192
		case "consensus":
			return (s & 192) != 0
		case "framing":
			return (s & 16) != 0
		case "repair":
			return s == 2
		case "graph":
			return s == 2
		case "stress":
			return s == n-1
		}
		panic(lesson)
	}
	successors := func(s int) ([]gr.Transition[int], error) {
		var row []gr.Transition[int]
		emit := func(action string, to int) { row = append(row, gr.Transition[int]{Action: action, To: to}) }
		switch lesson {
		case "counter":
			// A fourth increment is an off-by-one fault.
			if s < 3 || (bug && s == 3) {
				emit("+increment", s+1)
			}

		case "mutex":
			// Bits 0 and 1 are the critical-section occupants.
			if s == 0 || (bug && s == 2) {
				emit("enter A", s|1)
			}
			if s == 0 || (bug && s == 1) {
				emit("+enter B", s|2)
			}
			if (s & 1) != 0 {
				emit("+leave A", s^1)
			}
			if (s & 2) != 0 {
				emit("leave B", s^2)
			}

		case "delivery":
			// Lost packets leave the sender ready to retry.
			if s == 0 {
				emit("drop", 0)
				emit("+deliver", 1)
				if bug {
					emit("accept stale ack", 2)
				}
			}

		case "election":
			// A and B have one vote bit per voter. A double vote can elect both.
			for i := 0; i < 3; i++ {
				if (s&(9<<i)) == 0 || bug {
					if (s & (1 << i)) == 0 {
						emit("+vote A", s|(1<<i))
					}
					if (s & (8 << i)) == 0 {
						emit("+vote B", s|(8<<i))
					}
				}
			}

		case "commit":
			// Two-phase commit. Ready bits 1/2, durable decision 4/8.
			// Participants log commit at 16/32 or abort at 64/128.
			// The coordinator may crash once (256), then recover (512).
			if (s & 256) != 0 {
				if bug && (s&4) != 0 {
					emit("+forget decision", (s^260)|520)
				} else {
					emit("+recover log", (s^256)|512)
				}
			} else {
				if (s & 512) == 0 {
					emit("crash", s|256)
				}
				if (s & 12) == 0 {
					for i := 0; i < 2; i++ {
						if (s & (1 << i)) == 0 {
							emit("+prepare", s|(1<<i))
						}
					}
					if (s & 3) == 3 {
						emit("+log commit", s|4)
					}
					emit("+log abort", s|8)
				} else {
					for i := 0; i < 2; i++ {
						if (s & (80 << i)) == 0 {
							emit("lose decision", s)
							if (s & 4) != 0 {
								emit("+commit", s|(16<<i))
							} else {
								emit("+abort", s|(64<<i))
							}
						}
					}
				}
			}

		case "consensus":
			// Single-decree consensus. Two ballots, three acceptors.
			// Ballot 1 proposes zero. Ballot 2 reads one of three quorums,
			// then proposes one only if that quorum saw no accepted zero.
			// Low 3 bits retain ballot 1 history. Bits 3..5 count ballot 2.
			// Bits 6/7 are learned values, 8/9 identify the new proposal.
			if (s & 768) == 0 {
				for i := 0; i < 3; i++ {
					if (s & (1 << i)) == 0 {
						emit("+accept zero", s|(1<<i))
					}
					if (s&(7^(1<<i))) == 0 || bug {
						emit("+prepare one", s|512)
					} else {
						emit("+inherit zero", s|256)
					}
				}
			} else {
				for i := 0; i < 3; i++ {
					if (s & (8 << i)) == 0 {
						emit("+accept second", s|(8<<i))
					}
				}
			}
			if majority(s) && (s&64) == 0 {
				emit("+learn first", s|64)
			}
			if majority(s>>3) && (s&192) != 192 {
				if (s&256) != 0 && (s&64) == 0 {
					emit("+learn zero", s|64)
				}
				if (s&512) != 0 && (s&128) == 0 {
					emit("+learn one", s|128)
				}
			}

		case "framing":
			// Stop-and-wait over a lossy link with a real CRC32 implementation.
			// Frame in flight 1, damaged 2, received 4, ack in flight 8, done 16,
			// wrong bytes delivered 32, partition 64, healed 128.
			if (s & 16) == 0 {
				if (s & 64) != 0 {
					emit("+heal link", (s^64)|128)
				} else {
					if (s & 128) == 0 {
						emit("partition", s|64)
					}
					if (s & 8) != 0 {
						emit("drop ack", s^8)
						emit("+receive ack", (s^8)|16)
					} else if (s & 1) == 0 {
						emit("+send frame", s|1)
					} else {
						emit("lose frame", s&252)
						if (s & 2) == 0 {
							emit("flip bit", s|2)
						}
						if bug || checksum((s&2) != 0) == checksum(false) {
							if (s & 2) != 0 {
								emit("+deliver corrupt", (s&252)|44)
							} else {
								emit("+deliver and ack", (s&252)|12)
							}
						} else {
							emit("+reject CRC", s&252)
						}
					}
				}
			}

		case "repair":
			// The receiver must acknowledge retries without applying a write twice.
			if s == 0 {
				emit("+apply", 1)
			}
			if s == 1 {
				emit("+ack", 2)
				if bug {
					emit("apply duplicate", 3)
				} else {
					emit("resend ack", 1)
				}
			}

		case "graph":
			for i := 0; i < 3; i++ {
				if (n & (1 << (3*s + i))) != 0 {
					if i == 2 {
						emit("+goal", i)
					} else {
						emit("move", i)
					}
				}
			}

		case "stress":
			// A bounded binary tree avoids deep recursion in the host.
			for i := 0; i < 2; i++ {
				if 2*s+i+1 < n {
					emit("branch", 2*s+i+1)
				}
			}
		default:
			return nil, fmt.Errorf("unknown lesson %s", lesson)
		}
		return row, nil
	}
	m := gr.Model[int]{Initial: []int{0}, Next: successors}
	props := []gr.Property[int]{gr.Invariant("safe", safe)}
	if lesson != "stress" {
		finish := gr.Atom("goal", goal).Eventually()
		work := func(_ int, a string, _ int) bool { return a[0] == '+' }
		props = append(props, gr.Reachable("possible", goal), gr.LTL("live", finish), gr.LTL("weak", finish, gr.Weak("work", work)), gr.LTL("strong", finish, gr.Strong("work", work)))
	}
	r, err := gr.Check(context.Background(), m, gr.Options{Backend: backend, Mode: mode}, props...)
	if err != nil {
		log.Fatal(err)
	}
	g := r.Complete
	if g == nil {
		log.Fatal("incomplete graph")
	}
	fmt.Print(n, " ", mode, " ", g.States, " ", g.Edges, " ", g.Depth)
	for _, x := range r.Results {
		if x.Trace != nil {
			if err := m.Replay(mode, *x.Trace); err != nil {
				log.Fatal(err)
			}
		}
		fmt.Printf(" %s=%s", x.Name, x.Verdict)
	}
	fmt.Println()
}
func main() {
	lesson := "counter"
	backend := gr.Both
	n := 0
	if len(os.Args) > 1 {
		lesson = os.Args[1]
	}
	if len(os.Args) > 2 {
		backend = gr.Backend(os.Args[2])
	}
	if len(os.Args) > 3 {
		var err error
		n, err = strconv.Atoi(os.Args[3])
		if err != nil {
			log.Fatal(err)
		}
	}
	if lesson == "graph" {
		if n == 0 {
			n = 512
		}
		for i := 0; i < n; i++ {
			run(lesson, backend, i, false, gr.Terminal)
			run(lesson, backend, i, false, gr.TLC)
		}
	} else {
		run(lesson, backend, n, n == 1, gr.Terminal)
	}
}
