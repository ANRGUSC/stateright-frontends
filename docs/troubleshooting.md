# Diagnose a surprising result

| Symptom | What to inspect |
|---|---|
| Executable missing | Run `command -v stateright-engine stateright-upstream stateright-both` in the same shell. On Windows use `where.exe` for each file. Restart the IDE after changing PATH. |
| Comparison returns Inconclusive | Read both reasons. A TL-only formula or an upstream-only recovery check cannot get agreement. Run the supporting backend explicitly. |
| States, Edges or Depth exceeded | Lower the protocol size first. Check for an unbounded sequence number or a queue in which duplicates accumulate. Then raise the corresponding limit deliberately. |
| Product limit reached | The base graph may be complete. Split the temporal formula into independently meaningful queries and examine product node and edge limits. |
| Unexpected dead end | Inspect the final state's enabled actions. A swallowed callback exception or omitted restart can accidentally terminate the protocol. |
| No witness for the workload | Check initialization, guards and identity keys. A universal response property may be vacuous. |
| Step or action changed during replay | Replace wall-clock time and random draws with explicit choices. Sort outgoing messages deterministically and copy mutable state. |
| Exhaustion or timeout | Set a positive `SR_TIMEOUT_MS` for each native engine. Exit 124 means its deadline expired. Add independent deadlines around blocking host callbacks and workers. |
| High memory in comparison mode | Both reports and the replay table are retained. Establish small-case agreement first, then run the desired engine alone at scale. |
| Native link errors | Install json-c development files and zlib for the labs. Use the same target architecture and C runtime for the library and program. On macOS pass flags from `pkg-config --cflags --libs json-c`. |
| Node cannot import crc32 | Run the protocol lab on Node 22.2 or later. The base ESM package and channel support Node 18+. |
| Java cannot locate Gson | Install with Maven and include the Gson jar on the command line. Windows uses a semicolon between classpath entries. |

When reporting a discrepancy include the smallest reproducer, the selected mode and backend, exact property, fairness classes, limits and expected verdict. Include a recording only if the labels and graph are suitable for sharing.
