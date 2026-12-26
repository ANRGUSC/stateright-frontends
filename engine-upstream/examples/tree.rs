include!("../../common/tree.rs");
use stateright::{Property, Specification, Verdict};
fn main() {
    let n = size();
    let safe = |s: &usize| *s < n;
    let tree = Tree(n);
    let report = tree.check(&Specification::new(&[Property::always("safe", &safe)]));
    assert_eq!(report.unique_state_count(), n);
    assert_eq!(report.verdict("safe"), Verdict::Satisfied);
    println!("{n} Verified");
}
