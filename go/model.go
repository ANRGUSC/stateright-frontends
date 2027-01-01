// Package stateright checks finite Go state machines with Stateright or Stateright-TL.
package stateright

import (
	"fmt"
	"reflect"
)

// Model callbacks must be deterministic. States and all data they reference
// are immutable. Next lists every enabled transition in stable order. Return an
// error to abort exploration, or an empty slice for a genuine terminal state.
type Model[S any] struct {
	Initial []S
	Next    func(S) ([]Transition[S], error)
	// Key, if provided, must encode every distinction relevant to future
	// transitions, properties and fairness. Otherwise Go equality is used.
	Key func(S) string
}

type Transition[S any] struct {
	Action string
	To     S
}

type Mode string

const (
	// Terminal completes only dead ends with a synthetic self-loop.
	Terminal Mode = "Terminal"
	// TLC adds a synthetic self-loop at every state.
	TLC Mode = "Tlc"
)

// Limits are inclusive. Zero means unrestricted. Use a context for deadlines.
type Limits struct {
	States       uint64 `json:"states,omitempty"`
	Edges        uint64 `json:"edges,omitempty"`
	Depth        uint64 `json:"depth,omitempty"`
	ProductNodes uint64 `json:"product_nodes,omitempty"`
	ProductEdges uint64 `json:"product_edges,omitempty"`
}

type Backend string

const (
	All      Backend = "all"
	Both     Backend = "both"
	Upstream Backend = "stateright"
	TL       Backend = "stateright-tl"
	Sanguine Backend = "sanguine-tl"
)

type Options struct {
	// Backend selects and verifies a checker. If unset, Engine or SR_ENGINE selects it.
	Backend Backend
	// Engine defaults to SR_ENGINE, then stateright-engine on PATH.
	Engine string
	Mode   Mode
	Limits Limits
}

type Verdict string

const (
	Verified     Verdict = "Verified"
	Violated     Verdict = "Violated"
	Witness      Verdict = "Witness"
	Unreachable  Verdict = "Unreachable"
	Inconclusive Verdict = "Inconclusive"
)

// Stats counts graph edges including implicit stutters.
type Stats struct {
	States int `json:"states"`
	Edges  int `json:"edges"`
	Depth  int `json:"depth"`
}

type Report[S any] struct {
	Backend string `json:"backend,omitempty"`
	Mode    Mode   `json:"mode"`
	// Complete is nil if the graph could not be closed within the limits.
	Complete *Stats      `json:"complete,omitempty"`
	Results  []Result[S] `json:"results"`
}
type Result[S any] struct {
	Name    string    `json:"name"`
	Verdict Verdict   `json:"verdict"`
	Reason  string    `json:"reason,omitempty"`
	Trace   *Trace[S] `json:"trace,omitempty"`
}

// Trace begins at Start, takes Prefix once and repeats Cycle forever.
// Invariant violations and reachability witnesses have an empty Cycle.
type Trace[S any] struct {
	Start  S        `json:"start"`
	Prefix []Hop[S] `json:"prefix"`
	Cycle  []Hop[S] `json:"cycle"`
}
type Hop[S any] struct {
	// Slot disambiguates parallel transitions. A stutter uses slot -1.
	Slot   int    `json:"slot"`
	Action string `json:"action"`
	To     S      `json:"to"`
}

func (m Model[S]) key(s S) (any, error) {
	if m.Key != nil {
		return m.Key(s), nil
	}
	k := any(s)
	if k != nil && (!reflect.ValueOf(k).Comparable() || k != k) {
		return nil, fmt.Errorf("stateright: state of type %T needs a canonical Key", s)
	}
	return k, nil
}

// Replay re-executes a trace from an initial state, checking slot, action,
// successor identity, legal stuttering and cycle closure. It checks execution
// only. The Rust engine checks fairness and formula falsification on export.
func (m Model[S]) Replay(mode Mode, t Trace[S]) error {
	if mode == "" {
		mode = Terminal
	}
	if m.Next == nil || (mode != Terminal && mode != TLC) {
		return fmt.Errorf("stateright: invalid model or mode")
	}
	key, err := m.key(t.Start)
	if err != nil {
		return err
	}
	var current S
	found := false
	for _, s := range m.Initial {
		k, err := m.key(s)
		if err != nil {
			return err
		}
		if k == key {
			current = s
			found = true
			break
		}
	}
	if !found {
		return fmt.Errorf("stateright: invalid initial state")
	}
	for part, hops := range [][]Hop[S]{t.Prefix, t.Cycle} {
		entry := key
		for i, h := range hops {
			row, err := m.Next(current)
			if err != nil {
				return err
			}
			switch {
			case h.Slot == -1 && h.Action == "" && (mode == TLC || len(row) == 0):
			case h.Slot >= 0 && h.Slot < len(row) && row[h.Slot].Action == h.Action:
				current = row[h.Slot].To
			default:
				return fmt.Errorf("stateright: invalid transition in part %d at hop %d", part, i)
			}
			key, err = m.key(current)
			if err != nil {
				return err
			}
			want, err := m.key(h.To)
			if err != nil {
				return err
			}
			if key != want {
				return fmt.Errorf("stateright: wrong successor in part %d at hop %d", part, i)
			}
		}
		if part == 1 && entry != key {
			return fmt.Errorf("stateright: cycle does not close")
		}
	}
	return nil
}
