#[path = "../compare.rs"]
mod compare;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    compare::run_comparison(false)
}
