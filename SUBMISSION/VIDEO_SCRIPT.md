# MemoryMesh walkthrough: voiceover script

Total length 3:07. Voice: Piper `en_US-lessac-high`, generated offline. Screen footage: V1 (website walkthrough) and V2 (mapping the MemoryMesh repository).

| Time | Footage | On screen | Narration |
|---|---|---|---|
| 0:00 | Deck slide 1 | Title slide | This is MemoryMesh, our entry for S N H twenty-six, A I track, problem three: conflict-aware, long-term A I memory. |
| 0:08 | V1 0:00â€“0:22 | Landing page | Most A I memory just stores text and pulls it back. MemoryMesh turns a codebase and a team's decisions into a living knowledge graph, where every fact knows when it became true, and which file proves it. |
| 0:21 | V1 0:22â€“0:48 | Why it's different, how it works | Search finds every mention of a thing, but not which one is still true. MemoryMesh connects, maps, remembers, and answers, and every answer shows its source. |
| 0:31 | Deck slide 5 | Architecture slide | Under the hood, sources are read, each new claim is judged against what's already stored, the result is written to a tamper-evident ledger, and the app serves it back with sources. |
| 0:42 | V1 0:52â€“1:06 | Overview of the Atlas demo | Here's the Atlas demo, a fictional team. Four current facts, two kept as history, and one open conflict: is production on Python three point twelve, or three point ten? |
| 0:52 | V1 1:06â€“1:22 | Graph with time travel | The graph can rewind. Pick True on, or Known on, to see what was true on a date, or what the team knew on that date. Disputed links are dashed, and history is dotted. |
| 1:03 | V1 1:22â€“1:30 | Loading the same data again | Load the same data again, and nothing changes. Seven duplicates skipped, nothing written. |
| 1:09 | V1 1:30â€“1:44 | Ask | Ask a plain question, like which Python version production uses. The answer cites every fact, and says clearly that two sources disagree, instead of quietly picking one. |
| 1:20 | V1 1:44â€“2:00 | Memory timeline and audit log | The memory page keeps both dates for every fact. And the audit log links every change to the one before it with a fingerprint, so a quiet edit would show up. |
| 1:29 | V1 2:00â€“2:10 | Conflicts | In Conflicts, both claims sit side by side. The decision record scores zero point eight six, the Slack message zero point five six. MemoryMesh recommends one, but a person makes the call. |
| 1:42 | V2 0:12â€“0:26 | Add to memory: our own GitHub repo | Now, our own code. We paste the MemoryMesh GitHub repository and look it up. It was mapped before, so only files that changed will be read again. |
| 1:52 | V2 0:26â€“0:40 | Mapping progress | It connects, scans the file tree, reads code and docs, records facts with their sources, and builds a search index. Nothing had changed, so all one hundred and seventeen files were skipped, and it finished in about two seconds. |
| 2:07 | V2 0:40â€“0:52 | Repository overview | The overview shows one hundred and seventeen files, mostly Python, TypeScript and Markdown, and three thousand, seven hundred and fifty-five current facts, every one with a source. |
| 2:19 | V2 0:52â€“1:20 | Repository graph | In the graph, that's one thousand, four hundred and sixty-six nodes: modules, classes and functions, linked by calls and imports. Filter by type, focus on one part, and every link traces back to a file and line. |
| 2:33 | V2 1:58â€“2:10 | Ask about the codebase | Ask where the public A P I is defined, and the answer lists the exact files and lines. It's assembled locally, with no paid A P I. |
| 2:43 | V2 2:10â€“2:18 | Change impact and compare commits | You can also trace what a change would touch, or compare two commits to see which facts appeared, or stopped being true. |
| 2:50 | Deck slide 7 | Security slide | Anyone can try the read-only public demo on Render. It can be explored, but not changed. In our checks, nine out of nine write attempts were blocked. |
| 3:00 | Deck slide 11 | Thank you | MemoryMesh. Memory that knows what changed, when it changed, and who said so. Thank you. |
