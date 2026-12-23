# Kafka detected the wrong broker. Why did the write still fail?

### A recovery gap between Apache Kafka and Envoy—and how we might close it

**TL;DR:** We found that even after a Kafka cluster successfully replaces a failed leader, a healthy producer can repeatedly be sent to the wrong broker by its Envoy proxy until its write times out. Kafka 4.4.0's new broker identity check catches the misrouting before the write reaches the wrong broker, but it does not correct the route. We demonstrated a recovery mechanism that restores the route while the write is still pending. It works when the producer can rediscover the cluster; it fails when its only bootstrap address is unavailable. This suggests a concrete improvement: an optional Kafka-aware identity health check in Envoy, together with redundant bootstrap addresses.

---

## The failure: the new leader is healthy, but the producer cannot reach it

A Kafka producer writes records to a partition, whose leader is responsible for accepting writes. When a broker fails, Kafka can elect a replacement and inform the producer of the new leader's identity and address. Envoy, acting as a TCP proxy, connects the producer to the configured upstream destination.

Imagine that broker 2 is now the leader. Kafka's metadata correctly directs the producer toward broker 2, but the proxy's routing map points that logical destination at broker 3 instead. Broker 3 is alive and reachable, but it is a follower.

<figure class="case-figure" aria-labelledby="case-route-caption">
<div class="case-comparison">
<div class="case-panel">
<div class="case-label">Correct routing</div>
<strong>Producer requests broker 2</strong>
<div class="case-outcome case-success">Envoy → Broker 2 (leader)</div>
<p>The write can be acknowledged.</p>
</div>
<div class="case-panel">
<div class="case-label">Incorrect routing</div>
<strong>Producer requests broker 2</strong>
<div class="case-outcome case-neutral">Envoy → Broker 3 (follower)</div>
<p>The write cannot succeed on this route.</p>
</div>
</div>
<figcaption id="case-route-caption">The metadata is correct in both cases. The difference is where Envoy actually forwards the connection.</figcaption>
</figure>

The result is an availability failure at the application boundary. Retrying and refreshing metadata do not necessarily help: the producer already knows the correct leader. The missing step is repairing the proxy's route.

This is a deliberately injected configuration fault, not evidence that Envoy spontaneously swaps its destinations or that Kafka's leader election is defective. The finding is that the composed system lacks automatic recovery from this kind of routing inconsistency.

---

## What Kafka 4.4.0 fixed—and what it did not fix

In our earlier Kafka 3.x experiments, the producer reached the wrong broker and received a rejection when it attempted a write. Kafka 4.4.0 introduced [KIP-1242: Detection and handling of misrouted connections](https://cwiki.apache.org/confluence/spaces/KAFKA/pages/399278683/KIP-1242%2BDetection%2Band%2Bhandling%2Bof%2Bmisrouted%2Bconnections).

Once a producer knows the expected cluster and broker identities, it can include them in its initial protocol exchange. A broker that does not match can respond with `REBOOTSTRAP_REQUIRED`, directing the producer to rediscover the cluster rather than continue using that connection.

This is a useful improvement in detection, but it is not a repair mechanism. In our experiment, the producer rediscovered the correct leader, yet the incorrect proxy mapping persisted. The next connection encountered the same inconsistency and recovery made no progress. The pending write ultimately timed out.

<figure class="case-figure" aria-labelledby="case-loop-caption">
<div class="case-diagram">
<div class="case-node"><strong>Rediscover</strong><span>Kafka reports the correct leader</span></div>
<span class="case-arrow" aria-hidden="true">→</span>
<div class="case-node"><strong>Reconnect</strong><span>Proxy reaches the wrong broker</span></div>
<span class="case-arrow" aria-hidden="true">→</span>
<div class="case-node"><strong>Reject</strong><span>Identity check detects mismatch</span></div>
</div>
<div class="case-band"><strong>↻ Retry without route repair</strong><span>Discovery repeats, but the routing inconsistency remains. The real producer eventually times out.</span></div>
<figcaption id="case-loop-caption">Correct metadata and early error detection cannot substitute for correcting the underlying route.</figcaption>
</figure>

---

## Evidence from real Kafka and Envoy binaries

We studied a three-broker replicated Kafka 4.4.0 cluster and five producers, each with its own Envoy proxy. We confirmed that the replacement leader was elected and both surviving replicas were in sync. We compared correct and incorrect routes, broker identity checking, and coordinated route repair under controlled laboratory conditions.

The following results were observed locally with both Envoy 1.33.2 and 1.34.1.

| Condition | What happened | Pending write |
| --- | --- | --- |
| Correct route, identity check enabled | No rejection | **Succeeded** |
| Incorrect route, identity check disabled | 35 write rejections | **Timed out** |
| Incorrect route, identity check enabled | 16 connection rejections | **Timed out** |
| Route repaired, reachable bootstrap | 2 mismatches before recovery | **Succeeded** |
| Route repaired, sole bootstrap unavailable | 1 mismatch, then no recovery | **Timed out** |

These counts describe the two local runs, not fixed retry limits. The delivery deadline was 12 seconds; metadata discovery also had a separate blocking limit. Consumer readback confirmed all five initial records and exactly the two subsequent records whose writes succeeded. A timeout alone is not generally proof that a record was never stored.

The important comparison is between the second and third rows: **identity checking changed where the failure was detected, not whether the write succeeded.** Only restoring the conditions needed for recovery changed the application-level outcome.

For the earlier Kafka 3.x experiments and supporting evidence, see [the project report](https://github.com/ANRGUSC/kafka-envoy-mc/blob/main/FAILOVER.md). Our separate lost-acknowledgment controls also found the expected one stored record with idempotence enabled and two without it. Duplicate suppression is a different property; it does not solve this recovery problem.

---

## A prototype that recovered the original pending write

We built an external recovery coordinator to test whether correcting the networking configuration would suffice. On detecting a broker identity mismatch, the coordinator restored the affected proxy to a previously verified routing map. Kafka then handled reconnection and retries itself.

When bootstrap was reachable, the original pending write completed successfully, without a second application-level send. When the producer's only bootstrap address was unavailable, correcting the route did not restore discovery and the pending write still timed out.

<figure class="case-figure" aria-labelledby="case-repair-caption">
<div class="case-comparison">
<div class="case-panel">
<div class="case-label">Route repaired + reachable bootstrap</div>
<strong>Kafka rediscovers the cluster</strong>
<div class="case-outcome case-success">Original write succeeds</div>
<p>No application resend needed in this experiment.</p>
</div>
<div class="case-panel">
<div class="case-label">Route repaired + unavailable bootstrap</div>
<strong>Kafka cannot rediscover the cluster</strong>
<div class="case-outcome case-neutral">Original write times out</div>
<p>Fixing the route alone is insufficient.</p>
</div>
</div>
<figcaption id="case-repair-caption">Recovery requires both a usable route and discovery of the cluster. Repairing only one dependency may leave the application unavailable.</figcaption>
</figure>

The coordinator was a proof of concept, not a patch to Envoy. It used a trusted, known-good configuration in a local plaintext test environment. It did not discover arbitrary new broker addresses, implement production service discovery or inspect encrypted traffic.

---

## Proposed fix: make Envoy aware of broker identity

A successful TCP connection demonstrates that something is listening at an address. It does not establish that the destination is the Kafka broker the producer intends to reach.

We propose exploring an **optional Kafka-aware health checker in Envoy** that adaptively selects routes from trusted service-discovery information:

1. **Validate identity, not just connectivity.** Compare a destination's Kafka cluster and broker identity against the identity expected for that logical route.
2. **Recover the route.** Prefer a verified destination, exclude mismatches, and retire obsolete connections so clients can reconnect. If there is no verified destination, surface the failure rather than silently continuing to route to the wrong broker. Kafka remains responsible for write retries.
3. **Preserve discovery.** Deploy redundant reachable bootstrap addresses so a client can rediscover brokers after a failure.

Before proposing code upstream, we would need to work with Envoy maintainers on integration, trusted discovery, encrypted connections, bounded recovery behavior, and operational overhead. We would evaluate the design against all five cases above, including cases where configuration updates or leader readiness are delayed.

**Status:** This is a proposed design direction. The external recovery experiment is implemented; a native Envoy health checker has not been implemented or submitted upstream as part of this study.

---

## What model checking tells us about recovery

The experiments show that a finite retry deadline can end in failure even when the replacement leader is healthy. We used [Stateright Frontends](https://github.com/ANRGUSC/stateright-frontends) and [Stateright-TL](https://github.com/ANRGUSC/stateright-tl) to investigate the stronger property: *will every pending write eventually succeed?*

Our finite-state recovery model distinguishes three cases:

- **Persistent incorrect routing:** the untimed model admits a repeating recovery cycle that never acknowledges the write.
- **Coordinated repair:** every modeled execution eventually acknowledges in the absence of a deadline, assuming eventual leader readiness, stable route repair, reachable bootstrap and completing protocol steps.
- **Finite delivery deadline:** even eventual route repair does not guarantee success before the deadline. Acknowledgment or timeout satisfies eventual resolution, but only acknowledgment satisfies eventual success.

The real software exhibited finite retries ending in timeout; we did not observe an infinite loop in the actual binaries. The infinite cycle is a counterexample in the untimed model.

The models abstract network forwarding and internal scheduling and represent a stable successor leader. We have not proved that arbitrary Kafka and Envoy implementations refine these models. The value here is complementary: real executions establish the failure and demonstrate a concrete repair strategy, while temporal model checking makes the conditions required for eventual recovery explicit.

---

## Why this matters

Kafka's broker identity check is working as intended. The elected broker is healthy. Envoy can maintain a valid TCP connection to a live upstream. Yet the application's pending write fails.

This is precisely why recovery needs to be specified and verified across software boundaries. **Detecting a fault is not the same as recovering from it.** The practical next step is to develop and evaluate an identity-aware repair mechanism for the proxy, backed by resilient bootstrap configuration, rather than relying on repeated retries to correct a condition that retries alone cannot change.

**Evidence and further reading:** [Kafka–Envoy experiment repository](https://github.com/ANRGUSC/kafka-envoy-mc) · [Kafka 4.4.0 observations and model results](https://github.com/ANRGUSC/kafka-envoy-mc/blob/main/KIP1242.md) · [CI evidence](https://github.com/ANRGUSC/kafka-envoy-mc/actions/workflows/check.yml) · [Kafka KIP-1242](https://cwiki.apache.org/confluence/spaces/KAFKA/pages/399278683/KIP-1242%2BDetection%2Band%2Bhandling%2Bof%2Bmisrouted%2Bconnections) · [Stateright-TL](https://github.com/ANRGUSC/stateright-tl)

*Original study: December 18, 2026. Article revised December 23, 2026.*
