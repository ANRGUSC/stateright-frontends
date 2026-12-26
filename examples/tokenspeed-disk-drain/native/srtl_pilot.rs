// Test-only harness for the pinned TokenSpeed push.rs. Production behavior
// is unchanged; the two inserted probes observe JobGuard events.
use super::*;
use std::sync::{atomic::AtomicUsize, OnceLock};
use ts_disk::{Backend, DiskFile, ExecutorConfig, ALIGNMENT};

const WAIT: Duration = Duration::from_secs(3);

#[derive(Default)]
struct Probe {
    read_held: AtomicBool,
    write_held: AtomicBool,
    reply_count: AtomicUsize,
    drop_count: AtomicUsize,
    reply_while_write: AtomicUsize,
    drop_while_read: AtomicUsize,
    write_starts: AtomicUsize,
}
static PROBE: OnceLock<Arc<Probe>> = OnceLock::new();

pub(super) fn observe_reply() {
    if let Some(p) = PROBE.get() {
        p.reply_count.fetch_add(1, Ordering::SeqCst);
        if p.write_held.load(Ordering::SeqCst) {
            p.reply_while_write.fetch_add(1, Ordering::SeqCst);
        }
    }
}
pub(super) fn observe_drop() {
    if let Some(p) = PROBE.get() {
        p.drop_count.fetch_add(1, Ordering::SeqCst);
        if p.read_held.load(Ordering::SeqCst) {
            p.drop_while_read.fetch_add(1, Ordering::SeqCst);
        }
    }
}

// The gate waits inside the actual disk completion verifier. Only the
// selected block is held; other blocks use the ordinary execution path.
struct ReadGate {
    held_block: i32,
    probe: Arc<Probe>,
    entered: mpsc::Sender<()>,
    resume: Mutex<mpsc::Receiver<()>>,
}
impl SubchunkVerifier for ReadGate {
    fn verify(
        &self,
        _shard: u32,
        slot_id: i32,
        _slot_gen: u64,
        _subchunk_idx: u64,
        _subchunk_offset: u64,
        _data: &[u8],
    ) -> Result<(), PushError> {
        if slot_id == self.held_block {
            self.probe.read_held.store(true, Ordering::SeqCst);
            self.entered.send(()).expect("read gate entered");
            let completed = self.resume.lock().recv_timeout(Duration::from_secs(30));
            self.probe.read_held.store(false, Ordering::SeqCst);
            completed.map_err(|e| PushError::Seal(e.to_string()))?;
        }
        Ok(())
    }
}
struct WriteGate {
    gate_first: bool,
    probe: Arc<Probe>,
    entered: mpsc::Sender<()>,
    resume: Mutex<mpsc::Receiver<()>>,
}
impl PageWriter for WriteGate {
    fn write_depth(&self) -> NonZeroUsize {
        NonZeroUsize::MIN
    }
    fn write(&self, _: &str, _: &Spans) -> Result<(), String> {
        let before = self.probe.write_starts.fetch_add(1, Ordering::SeqCst);
        if self.gate_first && before == 0 {
            self.probe.write_held.store(true, Ordering::SeqCst);
            self.entered.send(()).expect("write gate entered");
            let completed = self.resume.lock().recv_timeout(Duration::from_secs(30));
            self.probe.write_held.store(false, Ordering::SeqCst);
            completed.map_err(|e| e.to_string())?;
        }
        // Fake transport completion, not a network/RDMA write.
        Ok(())
    }
}

#[derive(Default)]
struct Replies {
    done: usize,
    ack: usize,
    bad: usize,
}
fn collect(replies: &mpsc::Receiver<Vec<bytes::Bytes>>, counts: &mut Replies) {
    while let Ok(frames) = replies.try_recv() {
        match Message::decode(&frames) {
            Some(Message::Done { job: 1, ok: false }) => counts.done += 1,
            Some(Message::Cancelled { job: 1 }) => counts.ack += 1,
            _ => counts.bad += 1,
        }
    }
}
fn wait_until(mut f: impl FnMut() -> bool) -> bool {
    let until = Instant::now() + WAIT;
    loop {
        if f() {
            return true;
        }
        if Instant::now() >= until {
            return false;
        }
        thread::sleep(Duration::from_millis(1));
    }
}

#[test]
#[ignore = "invoked by the bounded implementation frontend"]
fn srtl_schedule() {
    let case = std::env::var("SRTL_CASE").expect("SRTL_CASE");
    let schedule = std::env::var("SRTL_PREFIX").expect("SRTL_PREFIX");
    let dual = match case.as_str() {
        "read" => false,
        "read_write" => true,
        _ => panic!("unsupported case"),
    };
    let probe = Arc::new(Probe::default());
    assert!(PROBE.set(probe.clone()).is_ok());
    let n = if dual { 2 } else { 1 };
    let (read_entered_tx, read_entered) = mpsc::channel();
    let (read_release, read_resume) = mpsc::channel();
    let (write_entered_tx, write_entered) = mpsc::channel();
    let (write_release, write_resume) = mpsc::channel();
    let scratch = tempfile::tempdir().expect("tempdir");
    let path = scratch.path().join("pilot-disk.bin");
    let file = DiskFile::create(&path, (n * ALIGNMENT) as u64).expect("disk");
    let ring = Arc::new(Memory::map(n * ALIGNMENT).expect("ring"));
    let executor = Arc::new(Executor::start(
        file,
        &[(ring.address(), ring.size())],
        ExecutorConfig {
            backend: Backend::Psync,
            queue_depth: n,
            write_queue_depth: 1,
            max_io_bytes: ALIGNMENT,
            write_bytes_per_second: 1 << 30,
        },
    ).expect("executor"));
    let holder = Holder::with_bound(
        PushSource {
            pack_slots: 0,
            read_ahead: n,
            verifier: Some(Arc::new(ReadGate {
                held_block: n as i32,
                probe: probe.clone(),
                entered: read_entered_tx,
                resume: Mutex::new(read_resume),
            })),
            executor: executor.clone(),
            disk_layout: HostLayout {
                groups: vec![ts_l3::GroupLayout {
                    packing: 1,
                    block_bytes: ALIGNMENT,
                    shard_count: 1,
                }],
                lcm_block_bytes: ALIGNMENT,
                num_lcm_blocks: n,
                owner_rank: 0,
                tp_rank: 0,
            },
            ring,
            slot_bytes: ALIGNMENT,
            writer: Arc::new(WriteGate {
                gate_first: dual,
                probe: probe.clone(),
                entered: write_entered_tx,
                resume: Mutex::new(write_resume),
            }),
        },
        OFFER_PUSH_ACCEPT_WINDOW,
        OFFER_PUSH_DEADLINE,
        Duration::from_secs(40),
    ).expect("holder");
    let (received, replies) = mpsc::channel();
    let reader = Sockets::start_at("127.0.0.1", 0, received).expect("reader");
    let (unused, _requests) = mpsc::channel();
    let sockets = Arc::new(Sockets::start_at("127.0.0.1", 0, unused).expect("holder socket"));
    let offer = (1, 1, 1);
    let key = JobKey { reply_to: format!("127.0.0.1:{}", reader.port()), job: 1 };
    let pages: Vec<_> = (1..=n as i32).map(|block_id| PeerPageView {
        group_id: 0, slot: block_id - 1, tier: PeerTier::Disk, block_id, slot_gen: 1,
    }).collect();
    holder.activate_offer(offer.0, offer.1, offer.2, &pages);
    holder.enqueue(
        Arc::downgrade(&sockets), key.clone(), offer, "local-mock".into(),
        Duration::from_secs(25),
        (1..=n as i32).map(|block| PushItem {
            slot_gen: 1, group: 0, block,
            spans: vec![PushSpan { offset: 0, address: 4096 * block as u64, length: 256 }],
        }).collect(),
    );
    read_entered.recv_timeout(WAIT).expect("ready disk callback");
    if dual {
        write_entered.recv_timeout(WAIT).expect("ready write");
    }
    let mut stopped = false;
    let mut read_released = false;
    let mut write_released = !dual;
    let mut counts = Replies::default();
    let mut ack_needed = 0;
    let mut early_unpin = false;
    let mut timed_out = false;

    for action in schedule.split(',').filter(|a| !a.is_empty()) {
        collect(&replies, &mut counts);
        match action {
            "C" | "T" => {
                // Retries before retirement may coalesce; after the terminal
                // reply, each observed retry must receive its own ACK.
                ack_needed = if counts.done != 0 { counts.ack + 1 } else { 1 };
                holder.cancel(&sockets, key.clone());
                stopped = true;
            }
            "V" => {
                let held = probe.read_held.load(Ordering::SeqCst);
                let drained = holder.cancel_offer(offer.0, offer.1, offer.2);
                early_unpin |= held && drained;
                stopped = true;
            }
            "R" => {
                assert!(stopped && !read_released);
                read_release.send(()).expect("release read");
                read_released = true;
                timed_out |= !wait_until(|| !probe.read_held.load(Ordering::SeqCst));
            }
            "W" => {
                assert!(stopped && !write_released);
                write_release.send(()).expect("release write");
                write_released = true;
                timed_out |= !wait_until(|| !probe.write_held.load(Ordering::SeqCst));
            }
            _ => panic!("unknown schedule action"),
        }
        if stopped && write_released {
            timed_out |= !wait_until(|| {
                collect(&replies, &mut counts);
                counts.done >= 1 && counts.ack >= ack_needed
            });
        }
        if read_released && write_released {
            timed_out |= !wait_until(|| holder.state.running.lock().is_empty());
        }
        collect(&replies, &mut counts);
        // Return a measured failed progress observation rather than pruning
        // the schedule. The driver treats it as a bounded failure.
        if timed_out { break; }
    }
    let data = serde_json::json!({
        "registered": !holder.state.running.lock().is_empty(),
        "read_held": probe.read_held.load(Ordering::SeqCst),
        "write_held": probe.write_held.load(Ordering::SeqCst),
        "reply_attempts": probe.reply_count.load(Ordering::SeqCst),
        "drops": probe.drop_count.load(Ordering::SeqCst),
        "reply_while_write": probe.reply_while_write.load(Ordering::SeqCst),
        "drop_while_read": probe.drop_while_read.load(Ordering::SeqCst),
        "write_starts": probe.write_starts.load(Ordering::SeqCst),
        "done": counts.done,
        "acks": counts.ack,
        "unexpected": counts.bad,
        "ack_needed": ack_needed,
        "early_unpin": early_unpin,
        "timed_out": timed_out,
    });
    println!("SRTL_NATIVE {data}");
    // Always clean up the fresh fixture AFTER recording the observed prefix.
    holder.cancel_offer(offer.0, offer.1, offer.2);
    if !read_released { let _ = read_release.send(()); }
    if !write_released { let _ = write_release.send(()); }
    assert!(wait_until(|| holder.state.running.lock().is_empty()), "cleanup");
    holder.shutdown();
    executor.close(Duration::from_secs(5)).expect("close executor");
}
