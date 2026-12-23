# When Correct Components Fail to Recover Together

### Compositional Model Checking of Kafka Producer Recovery Through Envoy

**TL;DR:** Even when Apache Kafka correctly elects a new leader and a producer refreshes its metadata, a write can still fail if the surrounding networking infrastructure hasn't recovered. Using **Stateright-TL** and **Stateright Frontends** alongside experiments on real Kafka and Envoy binaries, we examined how routing consistency, retry behavior, and recovery assumptions interact to determine end-to-end reliability.

---

## Reliability Is a System-Level Property

Consider an application writing records to Apache Kafka through an Envoy proxy. Kafka manages replicated partitions, elects leaders, and supports producer retries, while Envoy handles network connectivity between clients and brokers.

Ultimately, the application cares about a single property that spans both components: **when a broker fails, will a pending write eventually succeed?** Answering this requires looking past individual components to understand how replication, producer state, routing, and network recovery mechanisms interact.

<figure class="case-figure" aria-labelledby="case-architecture-caption">
<div class="case-kicker">01 / Verification boundary</div>
<div class="case-diagram">
<div class="case-node"><div class="case-icon"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="4" y="5" width="24" height="17" rx="3"/><path d="M12 27h8m-4-5v5M10 13l3 3-3 3m6 0h6"/></svg></div><strong>Application</strong><span>Producer and pending write</span></div>
<span class="case-arrow" aria-hidden="true">→</span>
<div class="case-node"><div class="case-icon"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="8" y="5" width="16" height="22" rx="3"/><path d="M3 12h14m-4-4 4 4-4 4M29 20H15m4-4-4 4 4 4"/></svg></div><strong>Envoy</strong><span>Network connectivity</span></div>
<span class="case-arrow" aria-hidden="true">→</span>
<div class="case-node"><div class="case-icon"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="4" y="4" width="24" height="6" rx="2"/><rect x="4" y="13" width="24" height="6" rx="2"/><rect x="4" y="22" width="24" height="6" rx="2"/><path d="M9 7h.1M9 16h.1M9 25h.1m6-18h8m-8 9h8m-8 9h8"/></svg></div><strong>Kafka brokers</strong><span>Replication and leadership</span></div>
</div>
<div class="case-band"><strong>Recovery coordination</strong><span>Service discovery · routing consistency · leader readiness</span></div>
<figcaption id="case-architecture-caption">The application’s successful write depends on the combined behavior of the producer, proxy, broker group and their recovery environment.</figcaption>
</figure>

---

## What We Observed

We tested three behaviors: duplicate suppression, broker failover, and the broker identity checking introduced in Kafka’s [**KIP-1242**](https://cwiki.apache.org/confluence/spaces/KAFKA/pages/399278683/KIP-1242%2BDetection%2Band%2Bhandling%2Bof%2Bmisrouted%2Bconnections).

| Scenario | Recorded Result |
| --- | --- |
| **Lost acknowledgment (idempotence enabled)** | One record stored |
| **Lost acknowledgment (idempotence disabled)** | Two records stored, as expected |
| **Failover with correct routing** | Write completed |
| **Failover with an injected configuration fault** | Write timed out |
| **Restoration of correct routing** | Pending write completed |
| **Kafka 4.4 identity checking** | Detected routing inconsistency; recovery still depended on networking infrastructure |

We observed the Kafka 3.x failover outcomes across four Kafka–Envoy version combinations, then extended the study to Kafka 4.4 to evaluate what identity checking adds. The takeaway is clear: **detecting a routing inconsistency is not the same as restoring the conditions required for a write to succeed.**

---

## Safety vs. Liveness

These experiments highlight two distinct reliability properties:

* **Safety (Duplicate Suppression):** Can a retried write create an unintended duplicate? In our lost-acknowledgment tests, Kafka's idempotent producer prevented duplicates within the tested session.
* **Liveness (Recovery):** Does every pending write eventually reach an outcome—and more specifically, does it eventually succeed?

Assuming time advances, a delivery deadline guarantees *eventual resolution* (either an acknowledgment or a timeout). Guaranteeing *eventual success*, however, requires explicit assumptions about infrastructure availability and recovery.

<figure class="case-figure" aria-labelledby="case-properties-caption">
<div class="case-kicker">02 / Two kinds of guarantee</div>
<div class="case-comparison">
<div class="case-panel">
<div class="case-label">Safety</div>
<strong>Duplicate suppression</strong>
<div class="case-outcome case-success">At most one stored copy</div>
<p>Within the tested producer session.</p>
</div>
<div class="case-panel">
<div class="case-label">Liveness</div>
<strong>Eventual resolution</strong>
<div class="case-outcomes"><span class="case-outcome case-success">Acknowledgment</span><span class="case-outcome case-neutral">Timeout</span></div>
<p>A deadline can bound pending work when time advances.</p>
</div>
</div>
<figcaption id="case-properties-caption">Resolution and success are distinct properties: both outcomes resolve the pending write in the deadline model, while acknowledgment meets the success goal.</figcaption>
</figure>

---

## Combining Real Executions with Temporal Model Checking

We ran real Kafka and Envoy binaries to observe broker elections, producer retries, delivery outcomes, and routing behavior. Those observations informed finite-state models that we analyzed using two tools:

* **Stateright Frontends**, which allows externally implemented transition models to participate in state exploration.
* **Stateright-TL**, which checks temporal properties across those models.

<figure class="case-figure" aria-labelledby="case-evidence-caption">
<div class="case-kicker">03 / From observations to model results</div>
<div class="case-diagram">
<div class="case-node"><div class="case-icon"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="5" y="4" width="22" height="24" rx="3"/><path d="M10 11h12m-12 5h12m-12 5h7"/></svg></div><strong>Real executions</strong><span>Recorded behavior</span></div>
<span class="case-arrow" aria-hidden="true">→</span>
<div class="case-node"><div class="case-icon"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="16" cy="6" r="3"/><circle cx="6" cy="25" r="3"/><circle cx="26" cy="25" r="3"/><path d="M14.5 9 7.5 22m10-13 7 13M9 25h14"/></svg></div><strong>Finite-state model</strong><span>Explicit assumptions</span></div>
<span class="case-arrow" aria-hidden="true">→</span>
<div class="case-node"><div class="case-icon"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="5" y="4" width="22" height="24" rx="3"/><path d="m10 14 3 3 7-7M10 23h12"/></svg></div><strong>Temporal checking</strong><span>Scoped property verdicts</span></div>
</div>
<div class="case-band"><strong>Consistency evidence</strong><span>Compare modeled properties with observed outcomes; keep the abstraction boundary explicit.</span></div>
<figcaption id="case-evidence-caption">Stateright Frontends connects the supplied transition model to the checker. The evidence from executions informs the model, and Stateright-TL checks its temporal claims.</figcaption>
</figure>

Assuming eventual leader readiness, stable connectivity restoration, reachable service discovery, and completing protocol steps, we verified **eventual acknowledgment** in our untimed recovery model. In the timed model, assuming time advances, **eventual resolution** held, with timeout as a valid outcome.

Real-world experiments test actual implementations under controlled conditions, whereas models abstract away internal scheduling and networking to systematically explore possible executions. Agreement between the two provides consistency evidence for the scenarios we studied, though a general implementation-level guarantee would require establishing that the real system conforms to the model.

---

## Takeaways for System Designers

Modern distributed systems are built from independently developed databases, brokers, proxies, service meshes, and orchestrators. End-to-end reliability emerges from how these pieces interact, and compositional model checking provides a systematic way to test those seams.

* **Specify recovery at the application boundary**, where successful completion actually matters.
* **Include networking infrastructure and service discovery** inside your verification boundary.
* **Make assumptions explicit** regarding connectivity, readiness, recovery coordination, and delivery deadlines.
* **Pair controlled experiments with systematic exploration** to uncover edge cases in cross-component recovery.

While we deliberately injected configuration faults to test infrastructure resilience, the broader engineering opportunity is clear: we need better guidance and verification coverage for cross-component recovery.

**Further reading:** [Stateright Frontends](https://anrgusc.github.io/stateright-frontends/) · [Stateright-TL](https://github.com/ANRGUSC/stateright-tl) · [Apache Kafka KIP-1242](https://cwiki.apache.org/confluence/spaces/KAFKA/pages/399278683/KIP-1242%2BDetection%2Band%2Bhandling%2Bof%2Bmisrouted%2Bconnections)
