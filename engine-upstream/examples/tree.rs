include!("../../common/tree.rs");
use stateright::Checker;
fn main() {
    let n = size();
    let c = Tree(n).checker().threads(1).spawn_bfs().join();
    assert_eq!(c.unique_state_count(), n);
    assert!(c.discovery("safe").is_none());
    println!("{n} Verified");
}
