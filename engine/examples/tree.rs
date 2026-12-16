include!("../../common/tree.rs");
use stateright::temporal::*;
fn main() {
    let n = size();
    let m = Tree(n);
    let g = Graph::explore(&m, Mode::Terminal, Limits::default()).unwrap();
    assert_eq!(g.stats().states, n);
    assert!(matches!(g.invariant(|s| *s < n), Verdict::Verified));
    println!("{n} Verified");
}
