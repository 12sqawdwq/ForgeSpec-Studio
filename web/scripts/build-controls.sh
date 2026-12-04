#!/bin/sh
set -eu
cd "$(dirname "$0")/../cpui"
cargo build --target wasm32-unknown-unknown --release --locked
wasm-bindgen --target web --out-dir ../public/controls --out-name controls target/wasm32-unknown-unknown/release/forgespec_controls.wasm
