// Binary tree numbered in breadth-first order. Each child is a distinct action.
use stateright::Model;
struct Tree(usize);
impl Model for Tree {
    type State = usize;
    type Action = usize;
    fn init_states(&self) -> Vec<usize> {
        vec![0]
    }
    fn actions(&self, s: &usize, actions: &mut Vec<usize>) {
        for child in [2 * s + 1, 2 * s + 2] {
            if child < self.0 {
                actions.push(child)
            }
        }
    }
    fn next_state(&self, _: &usize, a: usize) -> Option<usize> {
        Some(a)
    }
    fn properties(&self) -> Vec<stateright::Property<Self>> {
        vec![stateright::Property::always("safe", |m, s| *s < m.0)]
    }
}
fn size() -> usize {
    let n = std::env::args().nth(1).unwrap().parse().unwrap();
    assert!(n > 0);
    n
}
