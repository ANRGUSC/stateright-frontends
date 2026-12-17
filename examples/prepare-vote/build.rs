use std::{env, fs};

fn main() {
    println!("cargo:rustc-check-cfg=cfg(espnow)");
    println!("cargo:rerun-if-env-changed=ESP_2PC");
    if let Some(path) = env::var_os("ESP_2PC") {
        let file = fs::canonicalize(path).expect("ESP_2PC should point to transition.rs");
        println!("cargo:rerun-if-changed={}", file.display());
        println!("cargo:rustc-env=TRANSITION_RS={}", file.display());
        println!("cargo:rustc-cfg=espnow");
    }
}
