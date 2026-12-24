#!/usr/bin/env bash
# Run the existing, unmodified upstream regression tests. This is a
# cross-check, not schedule replay from the abstract checker.
set -euo pipefail
if [[ $# != 1 ]]; then
    echo "Usage: $0 /path/to/tokenspeed-checkout" >&2
    exit 2
fi
root=$(cd "$1" && pwd)
expected=6efc6e782a2ee7f674e49338a0da2849d0d861e7
actual=$(git -C "$root" rev-parse HEAD)
if [[ "$actual" != "$expected" ]]; then
    echo "Expected TokenSpeed PR #5063 head $expected, found $actual" >&2
    exit 2
fi
git -C "$root" diff --quiet
git -C "$root" diff --cached --quiet
cd "$root/tokenspeed-engine"
export PYO3_PYTHON="${PYO3_PYTHON:-$(command -v python3)}"
tests=(
    cancel_offer_waits_for_inflight_disk_read_retirement
    reader_cancel_replies_immediately_while_inflight_disk_read_keeps_pin_held
    read_failure_drains_other_inflight_disk_reads_before_retiring_job
    broken_executor_exits_push_job_without_deadlocking_on_inflight_read
    cancel_with_ready_chunk_and_inflight_read_drains_without_deadlock
)
log=$(mktemp)
trap 'rm -f "$log"' EXIT
for test_name in "${tests[@]}"; do
    cargo test --locked -p tokenspeed-control --lib "peer::push::tests::$test_name" -- --exact 2>&1 | tee "$log"
    # cargo exits successfully even if the filter selects zero tests.
    grep -F 'test result: ok. 1 passed; 0 failed;' "$log" >/dev/null
done
