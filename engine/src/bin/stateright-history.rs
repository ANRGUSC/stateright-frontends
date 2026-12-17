//! One completed history per input line. Invalid input fails the stream.
use stateright::history::{check, History};
use std::io::{self, BufRead, Write};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let h: History = serde_json::from_str(&line?)?;
        serde_json::to_writer(&mut out, &check(&h)?)?;
        writeln!(out)?;
        out.flush()?;
    }
    Ok(())
}
