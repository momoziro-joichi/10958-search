# Search improvement log

## 2026-10-30 — bounded execution and memoization

Starting point: PR #1, commit `37416f7688c1d0af1ad5fdfa35a4b11009017f45`.
At inspection, PR #1 was open and main was still
`c036d134e49d582619fe08761165f3f9b550d828`.

### Changes

- Answer single-digit targets before memoization; these mostly unsuccessful
  queries previously occupied an unbounded cache.
- Limit other reverse-search cache entries to 50,000. This evicts saved results,
  not mathematical candidates.
- Look up power bases in the already-generated left DP table instead of
  recursively solving that same interval again.
- Add a Linux subprocess runner with wall-time and address-space budgets and
  explicit JSON statuses. No new exponent or value pruning was added.
- Add tests for cache behavior, runner success, bounded absence, timeout, and
  invalid arguments. Existing exact witness checks remain in place.

### Measurements

Environment: Linux x86_64, CPython 3.12.14. One fresh process per measurement,
768 MiB `RLIMIT_AS`, 60-second subprocess timeout. Same original four tests
before and after the solver changes, without the new runner/cache tests:

| Revision | Wall time (s) | Peak child RSS (KiB) |
| --- | ---: | ---: |
| Starting commit | 12.454 | 364332 |
| Optimized solver | 7.487 | 39080 |

Both passed. These are single-run observations, not a statistical benchmark.
Time includes process startup; RSS comes from `RUSAGE_CHILDREN.ru_maxrss`.
The complete expanded suite passed: 9 tests in 7.791 seconds.

Reproduce the current measurement from the repository root:

```python
import resource
import subprocess
import sys
import time

resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2, 768 * 1024**2))
started = time.perf_counter()
result = subprocess.run([sys.executable, '-m', 'unittest', '-q'], timeout=60)
print(result.returncode, time.perf_counter() - started,
      resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
```

The command now includes the five additional tests, so its runtime is not
directly comparable with the four-test table without selecting the same tests.

### 10958 attempt

```bash
python run_search.py --digits 123456789 --target 10958 --seconds 20 --memory-mib 512
```

Actual output:

```json
{"digits":"123456789","elapsed_seconds":20.025787,"expression":null,"max_abs_exponent":100,"memory_budget_mib":512,"status":"timeout","target":"10958","time_budget_seconds":20.0}
```

Exit status 2. No witness was returned, and the search did not finish.
This is neither a completed bounded negative result nor an impossibility proof.

Additional memory-limit check: `python run_search.py --seconds 10 --memory-mib 64`
returned `memory_limit` (exit 2) in 1.043795 seconds, with peak worker RSS
35,492 KiB. The budget is virtual address space, so RSS can be below 64 MiB
when the limit is reached. Default validation also passed for 123 (35 values),
1234 (261), and 12345 (2,453).

### Next work

1. Profile which interval tables dominate the budgeted nine-digit search;
   avoid increasing runtime budgets without measuring the bottleneck.
2. Add deterministic work partitioning and atomic, versioned checkpoints so
   interrupted searches can resume without repeating completed partitions.
3. Extend independent small-space oracle coverage (current DP/reverse comparison
   shares the same operation rules, while witness evaluation is independent).

Remaining limits: exponent absolute value <= 100; no checkpoint/resume yet;
full DP tables can still exhaust the process memory budget. The runner's memory
enforcement is Linux-only. No paid compute was used.


## 2026-10-30 — partition checkpoints and hybrid lookup

Starting commit: `ccfaab098bd90ba6270c092a4e7f1909365f599b`.

- Added `root_split` to constrain only the top-level split; recursive intervals
  retain all permitted splits. The union of all partitions plus concatenation
  covers the same bounded expression space.
- Added short-interval DP lookup (default <=4 digits) and balanced split order.
  Existing witness tests explicitly disable lookup to keep exercising reverse
  search, rather than silently comparing DP to itself.
- Added `resume_search.py`: atomic JSON replacement, exclusive process lock,
  input/code fingerprint validation, completed-partition skipping, and retry of
  unfinished partitions. No inside-partition continuation is claimed.
- 14 tests passed in 11.788s. New tests cover partition unions, independent exact
  witness values and digit order, checkpoint round trips, version mismatch,
  retry/skip semantics, and a real subprocess resume. This timing is not directly
  comparable with the historical four-test benchmark above.

### First partition pass

180-second total allocation, at most 20s per split, 512 MiB virtual-memory cap.
Completed splits 3,4,5,6,7 without a witness. Splits 1 and 2 timed out; split 8
hit the memory cap. A second pass used 180s total / 60s per split / 768 MiB,
reusing the checkpoint and skipping the five completed splits.

### Profiling observation

A separate 10-second cProfile sample of split 2 (512 MiB, interrupted by a
signal timer) recorded about 22.17 million calls. Fraction arithmetic wrappers
accounted for 3.476s cumulative, equality 1.882s, and full_dp 1.609s. Cumulative
times overlap and must not be summed. The profiler and one search worker ran
concurrently, so these are bottleneck observations, not clean speed benchmarks.

### Next priority

Avoid constructing an eight-digit forward table when one side of a top-level
split is only one digit. Explore reversing from the smaller side and exact
integer-exponent inversion; verify the new path against the existing reverse
solver on small inputs before using any prior negative results. Source changes
invalidate the checkpoint fingerprint and require a fresh checkpoint.

Reproduction:

```bash
python -m unittest -v
python resume_search.py --seconds 180 --per-split-seconds 60 --memory-mib 768 --checkpoint checkpoint_10958.json
```

The checkpoint is committed with the code so a later worker can resume it.
Only `not_found_bounded` partitions are skipped; an interrupted partition restarts.

### Saved second-pass result

| Split | Status | Attempts | Latest seconds |
| ---: | --- | ---: | ---: |
| 1 | timeout | 2 | 60.098 |
| 2 | not_found_bounded | 2 | 21.700 |
| 3 | not_found_bounded | 1 | 9.113 |
| 4 | not_found_bounded | 1 | 4.687 |
| 5 | not_found_bounded | 1 | 0.126 |
| 6 | not_found_bounded | 1 | 0.626 |
| 7 | not_found_bounded | 1 | 8.135 |
| 8 | memory_limit | 2 | 38.969 |

Overall: **incomplete**, no witness. Six splits (2 through 7) completed under the exponent bound; split 1 timed out and split 8 exceeded memory. This is not an impossibility proof.


## 2026-10-30 — invert single-digit edge operands

Starting commit: `f9100f21d8e041238195a947d61465279e8b536d`.
The remote head and local tracked file blob hashes were checked before editing;
PR #1 remained open and main unchanged.

### Changes and completeness within the cap

- For a single right digit b, solve the left targets T-b, T+b, T/b and T*b
  for +,-,*,/ respectively. Handle b=0 separately. For exponentiation, use
  exact roots and both signs for even b; zero exponent requires a nonzero base.
  No large left DP table is built for this split.
- For a single left digit a, check each integer exponent in the complete
  existing [-100,100] range and recursively construct only exponents for which
  a**b equals the exact target. Exclude zero to nonpositive powers. This avoids
  generating the entire right exponent table.
- Both paths recurse on strictly shorter intervals; other splits retain the
  existing algorithm. `edge_inversion=False` preserves the prior path for tests.
- The all-zero-base special case is exact under these rules: an all-zero string
  cannot produce a nonzero value when 0^0, negative powers of zero and division
  by zero are excluded; a string with any nonzero digit has a nonzero concat.

### Tests and checkpoint handling

15 tests passed in 55.833 seconds, under a 120s timeout and 768 MiB address-space
budget. The new differential test compares both edge splits, with short-table
lookup disabled, against the prior reverse implementation for all 64 strings
of length 3 over 0..3 and 1234,12345,2300,2331. It tests every forward value plus
sample negative targets, and independently evaluates returned expressions and
checks digit order. Existing tests continue to exercise the old reverse path.

The old checkpoint correctly failed the changed-source fingerprint check. It
is archived as `checkpoint_10958_before_edges.json`; the new checkpoint is
computed from scratch, without copying completed statuses from the old solver.

Search command (maximum 300s allocated, 45s per partition, 768 MiB per child):

```bash
python resume_search.py --seconds 300 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_10958.json
```

### Completed partition result

| Split | Status | Seconds | Peak RSS (KiB) |
| ---: | --- | ---: | ---: |
| 1 | not_found_bounded | 7.743 | 41888 |
| 2 | not_found_bounded | 8.442 | 163356 |
| 3 | not_found_bounded | 1.930 | 31692 |
| 4 | not_found_bounded | 1.011 | 17716 |
| 5 | not_found_bounded | 0.070 | 14444 |
| 6 | not_found_bounded | 0.609 | 23164 |
| 7 | not_found_bounded | 6.072 | 93100 |
| 8 | not_found_bounded | 5.666 | 36972 |

All eight partitions completed, with no expression found in the current bounded search. The sum of recorded worker wall times was 31.543464s; highest child RSS was 163,356 KiB. These are single-run observations. The completed checkpoint was resumed with subprocess launching mocked, confirming all eight partitions were skipped.

This is a completed negative result for the implemented integer-exponent domain [-100,100], not a proof for unrestricted powers. Next: strengthen independent small-space oracle coverage, then expose and validate configurable exponent limits before expanding the domain.

Cross-check: the unpartitioned runner also completed with `not_found_bounded` in 25.253217s, peak RSS 247,324 KiB, using a 60s/768MiB budget. Raw output is in `result_10958_unpartitioned.json`. It uses the same solver, so it checks partition orchestration but is not an independent proof of the solver.


## 2026-10-30 — independent syntax-tree oracle

Starting commit: `25c389a0ed16c9db9b33972219c65aa694c15ff0`.
PR #1 was open and unchanged. Local source, README, progress log and checkpoint
blob hashes matched the remote tree before editing.

Added `test_oracle.py`. Unlike the production interval DP, this oracle first
chooses all token boundaries, then all binary expression trees and operators.
It does not use production arithmetic-selection/root functions, memoization or
intermediate value deduplication. It still shares Python Fraction arithmetic;
that dependency is not an independent rational-arithmetic implementation.

Measured exhaustive validation (Linux, 120s timeout / 768MiB address-space cap):

- 256 inputs: every four-digit string over 0,1,2,3.
- 168,288 valid expression trees before final value deduplication.
- 21,359 distinct values summed separately for each input.
- 24,147 reverse queries, including absent half-integer targets.
- Forward value sets matched exactly; reverse membership matched the oracle;
  all returned witnesses evaluated exactly and preserved the input digit order.
- The exhaustive test passed in 16.824 seconds.

A second test checked hand-calculated 23/00/20 value sets and inclusion/exclusion
at positive and negative exponent limits 100/101; it passed in 0.001 seconds.
The earlier 15 tests were not rerun because their code and all solver/runner
files were unchanged. There are now 17 discoverable test methods.

The existing nine-digit checkpoint fingerprint was verified and is compatible.
Its eight completed partitions were retained; the completed search was not
repeated. Result remains **not_found_bounded** for integer exponents -100..100.
No claim is made for unrestricted exponents.

Next: make the exponent cap an explicit solver/CLI/checkpoint parameter, test
nondefault caps (especially 0 and boundaries), then budget an expanded search.
Do not modify the constant in place and silently reuse a completed checkpoint.


## 2026-10-30 — explicit exponent limits and checkpoint schema 2

Starting commit: `217ff9aa046205e8c0196a059cb21cd49b7fcb20`.
PR #1 remained open, with the previous head unchanged.

- Added nonnegative integer `max_abs_exponent` to make_solver, retaining default
  100. Every forward/reverse path captures the per-solver value, including both
  single-digit edge optimizations. Booleans, nonintegers and negative API caps
  are rejected; both CLIs reject negative caps.
- Added `--max-abs-exponent` to both runners, propagated it to worker processes,
  and report the actual selected cap in result JSON.
- Schema 2 checkpoint identity now includes the cap explicitly, together with
  the source fingerprint. Mismatched caps cannot reuse completed partitions.
- Kept cap zero meaningful: nonzero A^0 is allowed, rather than disabling powers.

Validation: all 21 tests passed in 69.015s with a 180s timeout and 768MiB
address-space budget. New tests compare caps 0,1,2,3 with the independent oracle
for 64 three-digit strings each (256 input/cap pairs), positive 100/101 and
negative 1/2 boundaries, cap-zero behavior, API validation, checkpoint mismatch,
and propagation through both CLIs. An extra assertion of the exact `(2^101)`
witness was subsequently added; the affected boundary test passed in 0.001s.

The old completed cap-100 checkpoint was rejected by the new source/schema
check and archived as `checkpoint_10958_cap100_schema1.json`. No completion
flags were copied forward. The expanded domains were freshly enumerated.

First expanded run:

```bash
python resume_search.py --max-abs-exponent 200 --seconds 400 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_10958.json
```

All eight partitions completed with `not_found_bounded`. That complete result
was retained as `checkpoint_10958_cap200.json` before starting the next domain:

```bash
python resume_search.py --max-abs-exponent 1000 --seconds 180 --per-split-seconds 20 --memory-mib 768 --checkpoint checkpoint_10958.json
```

The two total search allocations sum to 580 seconds, below the 600-second run
budget, and each child is capped at 768MiB of virtual address space. Actual
worker wall times and final statuses follow below. These are single observations,
not statistically controlled performance comparisons.

### Expanded-domain results

| Cap | Completed partitions | Sum of worker seconds | Peak RSS (KiB) |
| ---: | ---: | ---: | ---: |
| 200 | 8/8 | 28.843495 | 163916 |
| 1000 | 8/8 | 55.789549 | 171380 |

Both domains completed with **not_found_bounded**; no witness was returned. The cap-1000 checkpoint rejects the default cap 100 and skips all completed partitions when resumed with cap 1000 (verified without launching workers). There is still no claim about unrestricted integer powers or rational exponents.

Next: add independent cap-200/1000 small-space tests and strengthen checkpoint record validation; then assess further expansion with measured budgets instead of assuming completeness beyond the cap.


## 2026-10-30 — independent high-cap validation

Starting commit: `d4d23fe72f0d21dae465bb758494eed6b00a5d2a`. PR #1 remained
open and unmerged; main remained `c036d134e49d582619fe08761165f3f9b550d828`.
All local tracked source, test, documentation and checkpoint files matched
remote blob hashes before editing.

Added `test_large_limits.py` and parameterized the independent AST witness
evaluator's exponent limit (default unchanged). At caps 200 and 1000, the
independent tokenization/tree oracle enumerates 4,251 valid expressions across
eight input/cap pairs, then checks 2,558 reverse queries against both edge
inversion implementations with short-interval lookup disabled. Inputs are
2200, 2999, 1234 and 0000; 2999 exercises an exponent above 200. Exact value
and digit order are checked for oracle expressions and returned witnesses.

Additional cases exercise 2^N, 2^(0-N), and (1/2)^N at N=200 and N=1000,
with a restricted outer split; both reverse paths succeed at N and reject
the target at cap N-1. Evaluator tests check every power node even when
large powers cancel to zero, and reject 0^0, zero negative powers and
fractional exponents. No production search rules were changed.

Focused measurement: Linux/CPython 3.12, one process, 180s timeout and 768MiB
RLIMIT_AS. Three new tests passed in 7.795s (7.885562s including startup);
peak child RSS was 19,024KiB. Single-run measurements only.

Reproduce the new tests with `python -m unittest -v test_large_limits`;
run the entire suite with `python -m unittest -q`. Apply the resource/timeout
wrapper from the first log entry, changing timeout to 180 seconds.

The cap-1000 checkpoint's identity remains compatible. A mocked subprocess
that raises on any launch confirmed all eight partitions are skipped; the
checkpoint remained byte-identical. No nine-digit search was rerun, and no
new nine-digit timing or expanded absence claim is made. The result remains
**not_found_bounded for integer exponents -1000..1000**, not unrestricted
impossibility. No paid resources were used.

### Reproduced follow-up: checkpoint record validation

A temporary synthetic checkpoint with correct identity and partition
`{"1": {"status": "not_found_bounded"}}` was accepted by `load`, despite
missing digits, target, cap, root_split and attempts. This was a temporary
fixture, not an edit to the real checkpoint. Source fingerprints guard
version mismatch but do not validate each record's content or authenticate
a negative result. Existing real records contain those fields.

Next priority: reject malformed/contradictory checkpoint records and verify
found witnesses independently, with corruption tests. Changes to resume_search
will invalidate the source fingerprint: archive the current checkpoint and
perform a fresh budgeted run, rather than rewriting hashes or copying statuses.
Then profile larger exponent caps before choosing another bounded expansion.

Full-suite verification after the evaluator change: **24 tests passed in
78.795s**, 78.899774s including startup, peak child RSS 62,908KiB, with a
180s timeout and 768MiB RLIMIT_AS. This includes all earlier regressions,
CLI/timeout/resume tests, exhaustive small-space oracle and new high-cap tests.


## 2026-10-30 — validate checkpoint records before reuse

Starting commit: cf9871357c3867f91ce87d2a95af94001186eb37; PR #1 remained
open and main unchanged. Continued the locally staged work after an interrupted
session; its full-suite process result was unavailable, so it is not counted
as a successful run and the final suite was started again.

Fixed the reproduced acceptance of a completion-only partition record. Schema
3 validates required input/cap/split/attempt/timing/memory/status fields, rejects
duplicate JSON keys and noncanonical split keys, and checks aggregate completion
against all partitions. An incomplete aggregate with all partitions done is
allowed for crash recovery and finalized without worker launches. Worker JSON
is checked before persistence, including status/exit-code consistency; invalid
output becomes retryable worker_error. Equivalent rational target strings are
canonicalized before passing them to the subprocess.

Added five corruption/recovery test methods, and updated the existing mocked
retry test to use realistic worker metadata/exit codes. Coverage includes missing
fields, wrong types/inputs, non-finite timings, unknown statuses, duplicate keys,
contradictory completion, found record presence/digit checks, malformed worker
output, exit-code mismatch, and canonical rational targets.

The old cap-1000 checkpoint correctly failed the new source/schema identity
check and was archived unchanged as checkpoint_10958_cap1000_schema2.json.
No status or hash was copied to the new checkpoint. Previous cap-200 and
cap-100 files also remain historical records.

Remaining limitation: structural validation does not independently prove a
negative result or evaluate a found witness's value. Tests evaluate witnesses
exactly; production witness verification in a budgeted subprocess is next.
Then profile larger exponent caps and assess expansion within fixed budgets.

Final verification: 29 tests passed in 83.470 seconds (83.591125 seconds
including startup), peak child RSS 62,784KiB. Linux, Python 3.12, single
measurement, 180s timeout / 768MiB RLIMIT_AS. Reproduce with
`python -m unittest -q` under the resource wrapper documented above.

Fresh schema-3 search command (180s total, 30s per split, 768MiB per worker):

```bash
python resume_search.py --max-abs-exponent 1000 --seconds 180 --per-split-seconds 30 --memory-mib 768 --checkpoint checkpoint_10958.json
```

Fresh result: all eight partitions completed with not_found_bounded at
cap 1000. Sum of worker wall times: 62.662792s; peak child RSS: 171,492KiB.
Single observation, no simultaneous full-suite run. All attempts=1. A mocked
subprocess launch guard confirmed subsequent resume skips all eight partitions;
the checkpoint stayed byte-identical. This is bounded absence only, not proof
for unrestricted integer exponents. Total nine-digit allocation was 180s, below
the 600s run limit; no paid compute used.


## 2026-10-31 — independent production witness verification

Starting commit: 641e1c3f40a893b0c1a8bda85054aebe05fabfaf. PR #1 is still
open; main remains c036d134e49d582619fe08761165f3f9b550d828.

Added verify_expression.py: a direct parser for digit literals and fully
parenthesized binary operations, with exact Fraction evaluation. It shares
no search/root/DP routines and uses neither eval nor floating-point arithmetic.
It checks digit order/count, syntax, each exponent's integer/cap constraints,
division/zero-power exclusions, the requested root split and final target.

Every newly found expression is verified inside the existing bounded worker;
verification errors are worker_error, not not_found_bounded. Verification-only
CLI mode reuses the same timeout and RLIMIT_AS enforcement. Saved found results
are re-evaluated using that mode before resume returns success. Failed resume
verification preserves the saved file. The source fingerprint now also covers
the verifier module, so previous source versions are explicitly incompatible.

New tests inject a wrong solver witness, alter a structurally valid saved
witness's value, check independent evaluation against small forward witness
sets, rational/negative bases, high exponent 2000, digit/syntax/cap violations,
undefined arithmetic, and a real verification timeout. Focused 19-test run
passed in 1.313s. Reproduce: python -m unittest -v test_verifier.

Remaining limits: negative checkpoint flags are structurally checked rather
than mathematically certified; Fraction is shared by both evaluators; unfinished
partitions still restart. No unrestricted-exponent impossibility claim is made.

Full verification: 34 tests passed in 93.932s (94.097123s including startup),
peak child RSS 61,208KiB. Linux/CPython 3.12, one run, 180s timeout and
768MiB RLIMIT_AS. Tests finished before the performance measurement.

The cap-1000 checkpoint was rejected for source mismatch and archived unchanged
as checkpoint_10958_cap1000_before_verifier.json. Expanded search uses a fresh
checkpoint at cap 2000; no completion flags or source hashes were reused.

```bash
python resume_search.py --max-abs-exponent 2000 --seconds 240 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_10958.json
```

Total nine-digit search allocation is 240s, within the 600s limit. Each child
has a 768MiB virtual-memory cap. No paid resources are used.

Cap-2000 result: **all 8/8 partitions completed, not_found_bounded**.
Sum of worker wall times 146.637999s; maximum child RSS 202,888KiB.
All partitions required one attempt. Split 2 was the slowest at 42.440850s,
close to the 45s per-partition allowance; split 1 took 38.486115s.
This is one measurement, not a controlled benchmark against the prior run.
Subsequent resume was checked with worker launching forbidden; all partitions
were skipped and checkpoint bytes remained unchanged. No expression was found
under integer exponents -2000..2000; unrestricted powers remain unresolved.

Next: profile split 2 and the single-digit exponent path at cap 2000 before
increasing the cap again. Avoid assuming that the same 45s partition budget
will suffice for a larger domain. Retain the new completed checkpoint unless
source changes invalidate it; never rewrite fingerprints to reuse old results.


## 2026-10-31: cap-2000 regression and split-2 profile

Extended all three LargeExponentTests to caps 200, 1000, and 2000, retaining the earlier caps. Run: python -m unittest -q test_large_limits. All 3 tests passed in 23.740 seconds; 6,381 independently enumerated trees and 3,838 reverse queries. Includes positive/negative exponent and rational-base boundaries and internal-node evaluator bounds. The full suite was not rerun for this test-only extension.

Profiled source c03a84b7b60ba690ba957ec78d9529367bdbb599 using cProfile, digits 123456789, target Fraction(10958), root_split=2, max_abs_exponent=2000, default lookup and edge inversion. Linux address-space limit 768 MiB and external timeout 180 seconds. Result None (bounded absence), 59.222 seconds including profiler overhead. Single measurement; regression tests ran concurrently during part of the profile, so this is not a standalone wall-time benchmark.

127,471,503 calls: Fraction.__pow__ 7,565,966 calls, 27.249 seconds own time / 33.592 cumulative; cached_can_make 5.008 own / 59.221 cumulative; Fraction.__eq__ 17,032,868 calls, 4.080 own; full_dp 20.582 cumulative. Cumulative times overlap and must not be added. Fraction power own time is about 46% of total profile time. This supports investigating repeated exponent evaluation first; it does not establish a speedup or prove all calls originate in the single-digit scan. No production solver change or checkpoint change was made.

Reproduction (repository root, Linux):

```bash
timeout 180 python - <<'PY'
import cProfile, pstats, resource
from fractions import Fraction
from search import make_solver
resource.setrlimit(resource.RLIMIT_AS, (805306368, 805306368))
p = cProfile.Profile()
p.enable()
f, r = make_solver('123456789', root_split=2, max_abs_exponent=2000)
result = r(0, 9, Fraction(10958))
p.disable()
print('result', result)
pstats.Stats(p).strip_dirs().sort_stats('tottime').print_stats(15)
PY
```


## 2026-10-31 — invert digit powers without a linear power scan

Started from c7522897817a0be8ccccf4c70d4037ac9d24eb2a. Incorporated the
new remote test_large_limits.py and PROGRESS.md before editing; all other
local tracked files matched the remote tree. The cap-2000 regression/profile
work above is retained, not overwritten.

A 10s isolated cProfile sample (768MiB) confirmed Fraction.__pow__ as the
largest own-time entry: 1,816,144 calls, 3.571s own / 5.201s cumulative.
The sample was deliberately interrupted and is not a complete search result.
The existing full profile above independently supports the same bottleneck.

For a digit base 2..9, positive integer powers are strictly increasing and
negative powers are their reciprocals. A positive rational target must therefore
be an integer or reciprocal integer. Repeated divmod by the base yields the
unique exponent or rejects a nonpower, stopping at the existing exponent cap.
No logarithms, approximate roots, new pruning bounds or excluded expressions
are introduced. Base 0 retains every positive exponent for target 0; base 1
retains the entire bounded exponent range for target 1.

Added exhaustive direct-power comparison for all ten digit bases, caps
0/1/2/7/20 and rational/nonpositive targets, plus exact powers and neighboring
nonpowers at exponents 100/1000/2000 with reciprocal and cap-boundary cases.
The existing independent oracle and both reverse implementations remain tested.

Before-change split-2 standalone measurement: 39.076633s, peak RSS 203028KiB,
not_found_bounded. Command: python run_search.py --split 2
--max-abs-exponent 2000 --seconds 60 --memory-mib 768.
One process per measurement, Linux/Python 3.12, no concurrent test/search load.

The old cap-2000 checkpoint was rejected by the changed source fingerprint and
archived unchanged as checkpoint_10958_cap2000_before_digit_inverse.json.
No completion flag or fingerprint was reused. Fresh full-domain search follows
tests, with cap 2000 / total 240s / per-split 45s / 768MiB.

Validation: all 36 tests passed in 37.364s (37.470502s including startup),
peak child RSS 62,896KiB; 180s timeout and 768MiB RLIMIT_AS.
The retained cap-2000 oracle checked 6,381 trees and 3,838 reverse queries.

Fresh cap-2000 search: all 8/8 partitions not_found_bounded, one attempt each.
Sum of worker wall times 42.278727s, peak child RSS 202,908KiB.
The earlier full search took 146.637999s; these are single-run observations,
not a repeated statistical benchmark. For split 2 in this session, standalone
before-change time was 39.076633s versus 20.940156s in the new partition run
(about 46% lower). Both use the same input/cap/768MiB and no profiler; timeout
allowances differ (60s before, 45s after) and neither expired. RSS stayed near
203,000KiB. The change targets CPU work, not DP-table memory.

Completed-checkpoint resume skipped all workers and retained identical bytes.
Search allocations: 10s profile + 60s baseline + 240s new full search = 310s,
below 600s; tests additionally used a 180s timeout. No paid resources.
Result remains bounded absence for integer exponents -2000..2000; there is no
claim for unrestricted exponents. Reproduce the full run using a fresh path:

```bash
python resume_search.py --max-abs-exponent 2000 --seconds 240 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_fresh.json
```

Next: profile the remaining split-2 forward-DP/power work, which still dominates
the full search, before choosing a further cap expansion. Preserve current
completed partitions unless the source fingerprint changes.


## 2026-10-31 — reusable isolated profiler and remaining DP bottleneck

Starting head d9d5f605e7136412611e3f7ece277f44c34434f2, PR #1 open,
main unchanged. Added profile_search.py, a separate parent/worker profiler
with wall-time timeout and RLIMIT_AS, canonical rational inputs and source
fingerprints. JSON reports contain all function counts/times, forward/reverse
cache statistics, platform/Python, elapsed time and peak RSS. No production
solver/runner/verifier file changed and no checkpoint was invalidated.

Reproduce:

```bash
python profile_search.py --split 2 --max-abs-exponent 2000 --seconds 60 --memory-mib 768 > profile_local.json
python -m unittest -v test_profile
```

Actual report is committed as profile_split2_cap2000.json. Linux, CPython
3.12.14, 60s timeout, 768MiB virtual-memory limit, no concurrent tests/search.
Status not_found_bounded for this partition, 28.693807s inside cProfile,
29.073107s parent wall time, maximum child RSS 206080KiB. 37,811,044 total
calls / 36,571,857 primitive calls. Function times are profiler-affected:

| Function | Calls | Own seconds | Cumulative seconds |
| --- | ---: | ---: | ---: |
| Fraction.__pow__ | 104101 | 13.594647 | 13.720424 |
| Fraction.__hash__ | 2287050 | 2.220866 | 5.969380 |
| full_dp | 31 | 0.738626 | 21.137289 |

Cumulative times overlap. Compared with the earlier profile's 7,565,966 power
calls, this confirms the digit inversion removed most calls, but remaining
forward DP powers still account for about 47% of profiled search own time.
Different timing conditions mean this is not a controlled speedup benchmark.
The forward table cache had 31 misses and 1,244,866 hits; reverse cache had
1866 misses and 455 hits, below its 50,000-entry limit. Raising that limit
is therefore not supported by this measurement.

Three new test methods passed in 0.541s: verified found expression, canonical
target/bounded absence, real timeout, and invalid budgets/splits/caps. There
are now 39 discoverable tests; the previous 36 were not rerun because their
code and production dependencies are unchanged. A mocked launch guard verified
all eight saved partitions are skipped on resume and checkpoint bytes remain
identical. Full-domain result remains bounded absence at -2000..2000, with no
new full-domain search or unrestricted impossibility claim.

Next: measure whether duplicate forward power inputs justify a small bounded
cache, including retained big-integer memory, before changing search.py. Keep
exact Fraction results and domain unchanged; reject any optimization that
regresses independent oracle tests or materially increases memory.

## 2026-10-31 — bounded power-cache experiment

Head fafd60c2e436806be1e48dba3f55565e1808c9c7 was unchanged. Added
measure_power_cache.py as an isolated experiment, not production integration.
It wraps Fraction.__pow__ with an LRU inside its process, restores it on exit,
and enforces 60s via SIGALRM and 768MiB RLIMIT_AS. Run each size in a fresh
Linux/Python 3.12 process, sequentially, without profiler or concurrent load:

```
python measure_power_cache.py --size 0
python measure_power_cache.py --size 128
python measure_power_cache.py --size 1024
```

Raw output: power_cache_measurements.jsonl. All use digits 123456789, target
10958, split 2, cap 2000; all completed not_found_bounded.

| Entries | Seconds | RSS KiB | Hits | Misses |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 21.890750 | 201456 | 0 | 104101 |
| 128 | 21.457452 | 201096 | 11 | 104090 |
| 1024 | 20.698751 | 201180 | 104 | 103997 |

Each is one observation. Hit rates are only 0.011% and 0.100%; timing differences
are not sufficient evidence of a reliable speedup. Do not adopt the cache on
this evidence. Size zero still uses a wrapper, so it is not a pristine baseline.
RSS includes solver tables and is not retained-cache size. No new correctness
claim is derived from these experiments; production files and the completed
checkpoint remain unchanged. The full suite was not rerun. Total measurement
allocation was 180 seconds and no paid compute was used.

Next: investigate the cost of individual large exact powers and Fraction hashing,
without adding numeric pruning or claiming unrestricted impossibility. A broader
cache is not justified by these low reuse rates.

## 2026-10-31 — power/hash cost by integer size

Starting head da11cb32744a117c76bb8ae107292385ef647a92 unchanged.
Added isolated measurement scripts measure_power_sizes.py and
measure_hash_sizes.py. Run each with Python from the repository root; each
has 60s SIGALRM and 768MiB RLIMIT_AS. They temporarily wrap Fraction methods,
restore them in finally, and group timings by the next power of two above
numerator.bit_length()+denominator.bit_length(). No solver edits or pruning.

Sequential fresh Linux/Python 3.12 processes, split 2, cap 2000, exact target
10958 and digits 123456789. Both returned not_found_bounded. Raw output is
power_size_measurement.json and hash_size_measurement.json.

Power run: 21.029363s wall, RSS 200528KiB; 104101 calls, measured method time
13.934224s. Only 12 calls producing more than 4,194,304 total bits consumed
8.700568s (62.4% of measured power time). Maximum output size was 9,903,557
bits. Thus the remaining power cost is concentrated in a few very large
results rather than widespread repeated small powers.

Hash run: 22.387748s wall, RSS 200528KiB; 2287050 calls, measured method time
3.454187s. The 12 hashes above the same threshold consumed only 0.006673s.
Hashing remains aggregate overhead, but huge-power generation is the first
priority. Instrumentation overhead and one observation per method prevent
statistical speedup claims. Full suite not rerun: production unchanged.

Next: identify the digit intervals and expression structures producing those
12 large powers, then investigate exact target-directed alternatives to their
forward enumeration. Do not truncate values by bit length: small final targets
can require large intermediate values. Existing full-domain cap-2000 checkpoint
remains valid; no full-domain re-execution or unrestricted impossibility claim.
Total measurement allocation 120s, no paid resources.

## 2026-10-31 — traced the twelve giant powers

Starting head 68370e90071121f599ed735b0f9dfe4a979f92ee was unchanged.
Added trace_large_powers.py, derived from the bounded power-size measurement.
It inspects the immediate caller only after a result exceeds 4194304 bits,
records interval/split and the solver's operand expressions, and discards the
frame reference immediately. No large integers are serialized. Run:

```
python trace_large_powers.py > large_power_trace.json
```

Actual sequential isolated run: 21.826111s, not_found_bounded for split 2,
cap 2000, 60s SIGALRM / 768MiB RLIMIT_AS. All 12 events occur in full_dp(2,9),
i.e. the right substring 3456789. All start from 3^(4^5), where 4^5=1024,
then form nested powers. Largest example: (((3^(4^5))^678)^9), with numerator
plus denominator bit length 9,903,557. Every individual exponent is within
cap 2000; flattening the powers and applying the cap to the combined exponent
would incorrectly change the allowed expression space.

The root split 12 | 3456789 currently builds the entire right DP table for
exponentiation, then filters it to bounded integer exponents. That creates
these giant values even though none can serve as an exponent within the cap.
Do not globally discard large intermediate values: cancellation can need them.

Next concrete experiment: replace only the outer exponent-operand enumeration
with target-directed queries for integers -cap..cap, keeping recursive operand
construction exact. Compare runtime/memory with the current table strategy;
small caps/short intervals may still favor DP. Validate both strategies against
independent oracle sets, zero/negative/rational boundary cases and all root
partitions before adopting. Current production code/checkpoint unchanged;
no new full-domain run or impossibility claim. Raw trace committed for review.

## 2026-10-31 — target-directed exponent operands adopted

Started from df417a480be5468e94f8c2e87143c58533ad8824; remote PR #1 was
open and unchanged. Local tracked blobs matched remote before editing.
For right operands longer than four digits, reverse search now checks bounded
integer exponents against the target's exact rational roots and the left DP
first, then recursively asks whether the right interval can make that exponent.
Short operands retain table enumeration. `exponent_lookup_digits=0` forces
queries in tests; 99 forces the old strategy. Zero exponents require any nonzero
left base; negative exponents invert nonzero targets; even powers check both
base signs. Each recursive operand is strictly shorter. No intermediate value
is discarded and nested powers retain the per-node exponent bound.

Validation: `python -m unittest -q` passed 40 tests in 40.129s (40.287801s
including startup), under a 180s subprocess deadline and 768MiB RLIMIT_AS.
New independent partition oracle covers all 27 three-digit strings over 012,
plus 1234/2200/2999, caps 0/3/10, every root split, both forced exponent
strategies, reachable values and sampled half-integer misses. Returned witnesses
are independently evaluated and digit-order checked. Existing high-cap oracle,
zero/negative/rational boundaries, runner and checkpoint tests also passed.
Only an explanatory source comment changed after the test run.

The old checkpoint was explicitly rejected with input/version mismatch, then
archived byte-for-byte as checkpoint_10958_cap2000_before_exponent_queries.json.
A fresh run used:

```
python resume_search.py --max-abs-exponent 2000 --seconds 240 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_10958.json
```

All eight partitions completed, attempts=1 each, not_found_bounded. Worker times
sum to 23.423295s versus previous 42.278727s; peak RSS 111756KiB versus
202908KiB. Split 2: 3.186169s / 20104KiB versus 20.940156s / 202908KiB.
These are single runs, not statistical benchmarks. Full per-partition results
and source fingerprint are in the new checkpoint. Total search allocation240s,
per-child virtual memory768MiB, no paid resources. A resume with subprocess.run
patched to fail if called completed with byte-identical checkpoint: no completed
partition was recomputed. No expression found for exponents within +/-2000;
this does not establish impossibility for unrestricted integer exponents.

Next: profile split 7 (now 6.506190s / 111756KiB) and improve its remaining
forward-table cost without magnitude pruning. Add high-cap forced-query
partition tests before widening the exponent domain further. Existing profiling
JSON remains historical and records its own old source hashes. No automation
was changed.

## 2026-11-01 — exact inversion of short right operands

Started at b3755ed7dc7f35104d815ef22859ab7729c6abc2; PR #1 open,
head unchanged, all existing local tracked blobs matched the remote tree.
Read README, prior progress and active checkpoint before changing production.

Split 7 before-change profile: 14.651911s including profiler overhead,
30,948,932 calls, RSS115068KiB. Fraction hashing had 1,918,316 calls;
full_dp cumulative time6.183327s. The large left operand table was built
before trying the short right operand. Added exact inversion for right operands
of at most two digits when shorter than the left. Arithmetic is inverted for
each right value; integer powers use exact roots, reciprocals for negative
exponents, both signs for even powers, and a nonzero concatenation for exponent
zero. Zero multiplication and undefined operations are handled explicitly.
No forward value pruning or altered exponent bound. Recursive intervals shrink.
`right_inversion_digits=0` disables this path for differential testing.

Validation: 42 tests passed in110.743s (110.848657s with startup), under
180s timeout and768MiB RLIMIT_AS. New independent root-partition oracle tests
12012/01212/12300/12323/00012 at split3, caps0/3/100/2000, both right-operand
strategies:6830 queries, all reachable values plus sampled rational misses.
Every witness is independently evaluated and digit-order checked. Additional
forced exponent-query/table comparisons check cap2000 reciprocal powers,
negative exponents and all-zero failure. Existing tests also passed.
An initial full-suite attempt exceeded its180s deadline and was killed: it
combined exhaustive five-digit testing with forced4001-exponent scans for each
query. Final tests retain exhaustive right-inversion comparisons with the short
exponent table; forced high-cap exponent scans use selected boundary cases.
No assertion failure was observed in that timed-out attempt; it was not counted
as a passing test run. Reproduce final suite with `python -m unittest -q`.

Before changing the active checkpoint, load rejected it for source/version
mismatch. Archived bytes unchanged in
checkpoint_10958_cap2000_before_right_inverse.json. Fresh search command:

```
python resume_search.py --max-abs-exponent 2000 --seconds 240 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_10958.json
```

All8 partitions completed not_found_bounded, each attempt1. Sum worker wall
times4.783089s (previous23.423295s); peak RSS24404KiB (previous111756KiB).
Split7:0.566826s/17368KiB versus previous6.506190s/111756KiB. Separate new
split7 run0.585611s is saved in split7_right_inverse.json. These are single-run
measurements, not statistical guarantees. Resume with subprocess.run patched
to raise on invocation succeeded with byte-identical checkpoint: no reruns.

Profiles, sequential and never overlapping tests/search:

```
python profile_search.py --split 7 --max-abs-exponent 2000 --seconds 45 --memory-mib 768
```

Saved before/after JSON includes source hashes. After profile2.000298s,
5,752,446 calls,RSS20812KiB. Compare profiler results to each other, not normal
worker times. Total allocated search/profiling budgets375s (45+45+240+45),
per-child virtual memory768MiB. Tests had separate180s deadlines per attempt.
No paid resources or automation changes. No expression for10958 found with
per-node integer exponents within +/-2000; unrestricted impossibility unproven.

Next: benchmark split1 and8, now the largest worker times, and compare a larger
short-right threshold only with independent oracle tests. Keep completed
checkpoints intact; widening the exponent bound requires a distinct identity
and fresh bounded validation. No need to rerun the completed current domain
unless production changes or a specific diagnostic requires it.

## 2026-11-01 — cap5000 validated and completed

Starting PR #1 head6b117ea1a14e80d993954001b5f71a15709da70f was open and
unchanged. Existing tracked local blobs matched remote; read README, progress
and checkpoint. Production solver/runner/verifier unchanged this session.

Sequential cap2000 diagnostics (30s /768MiB each):

```
python profile_search.py --split 1 --max-abs-exponent 2000 --seconds 30 --memory-mib 768 > profile_split1_cap2000.json
python profile_search.py --split 8 --max-abs-exponent 2000 --seconds 30 --memory-mib 768 > profile_split8_cap2000.json
```

Both not_found_bounded. Profile-inclusive wall times6.022981/5.903019s,
RSS23812/23056KiB. cached_can_make largest own time1.152/1.106s; hashing
0.477/0.411s. Profiles include overhead and are not ordinary worker benchmarks.
Raw function statistics and source fingerprints saved. No new cache adopted.

Expanded all three test_large_limits tests to cap5000: independent syntax-tree
oracle, positive/negative exponents and rational-base boundary N vs N-1, and
independent evaluator checks per-node limits. `python -m unittest -v
test_large_limits` passed3 tests in7.154s (8.362508s including startup),
120s deadline /768MiB RLIMIT_AS. Combined oracle covers8513 syntax trees and
5118 reverse queries across caps200/1000/2000/5000, four inputs and both edge
settings. Previous full42-test suite remains the last full-suite run; only the
modified test module was rerun because production code is unchanged.

New domain, separate checkpoint, no cap2000 partitions reexecuted as a search:

```
python resume_search.py --max-abs-exponent 5000 --seconds 240 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_10958_cap5000.json
```

All8 partitions completed not_found_bounded, attempts1 each. Worker times sum
12.004513s, peak RSS24504KiB. Split1=3.988367s and8=3.467448s. Every exponent
at every node is bounded by5000; exact Fraction/digit-order rules unchanged.
This is bounded absence, not an unrestricted impossibility proof. Original
cap2000 checkpoint retained byte-for-byte. Both checkpoints were resumed with
subprocess.run patched to reject execution: completed with identical bytes.

Total search/profiling allocation300s (30+30+240), each child virtual memory
768MiB. No paid resources or automation changes. Next: use the saved profiles
to reduce repeated exact root checks before increasing the cap again. Compare
root caching only with a strict memory bound and measured hit rate; avoid
repeating the earlier unsuccessful general power-cache experiment.

## 2026-11-01 — bounded rational-root cache rejected after measurement

Started at ff351df7cf40a15d00598440a5ee11ce5c288b24, PR #1 open and unchanged.
Compared local tracked files with remote blobs (matched), then read README,
previous progress and cap5000 checkpoint. No production source changed.

Added measure_root_cache.py: isolated baseline versus LRU sizes1024/16384.
Input admission requires combined numerator/denominator bit length<=256;
larger inputs bypass the cache, preventing a fixed entry count from retaining
arbitrarily large rationals. Exponents come from the cap5000 solver. Baseline
uses the original function directly; experimental wrappers are restored in a
finally block. Workers have30s SIGALRM /768MiB RLIMIT_AS; orchestration adds a
35s hard subprocess timeout. Found witnesses would be independently verified.
Results include cap, budgets, source hash, RSS and cache hit/miss counts.

New test_root_cache.py checks independently generated exact powers (including
negative/rational bases), irrational and negative-even misses, repeat hits,
eviction and large-input bypass. `python -m unittest -v test_root_cache`:
2 tests passed in0.074s. Production unchanged, previous full suite not rerun.

Reproduction: sequentially run `python measure_root_cache.py --split S --size N`
for S=1,8 and N=0,1024,16384, three times per combination. Actual order used
sizes0/1024/16384, then16384/1024/0, then0/1024/16384, each over splits1/8.
All18 JSON rows committed in root_cache_measurements.jsonl, allnot_found_bounded.
Median wall seconds (baseline /1024 /16384):
- split1:2.869067 /3.426224 /4.816251.
- split8:2.300254 /3.845431 /4.116472.
Peak RSS KiB for those settings: split1=19996/20172/25300;
split8=19760/19900/24424. Hit rates:1024 about1.61%/2.52%;
16384 about14.00%/19.51%. Cache bookkeeping did not produce a measured median
speedup on either split, so neither cache is adopted.

Timings varied substantially (including a19.72s observation). The first batch
also overlapped the short cache tests; later two batches ran without other
local test/search commands. Three samples are not a controlled statistical
performance guarantee. The decision is conservative: no evidence justifies
adding production memory and lookup overhead. No cached limited misses are
persisted as completed production search results.

Total allocation18*30=540s search time, below600s; observed runs all completed
before alarms. No paid resources or automation changes. The existing cap5000
checkpoint resumes byte-identically with subprocess invocation prohibited.
10958 remains not_found_bounded for +/-5000 from the earlier full search;
only diagnostic splits were repeated now, not the entire completed domain.

Next: bound candidate exponents using exact integer bit lengths before root
queries (except degenerate targets0,+1,-1), and independently prove/test that
bound for both positive and reciprocal rational targets. This is a proposed
optimization, not yet implemented. Do not magnitude-prune intermediate values.

## 2026-11-01 — exact exponent candidate bound

Started b72282e48809f14ff04d4f4e1ad6acff8f73eb2b, PR open and head unchanged.
Local tracked blobs matched remote. Read README, progress, active checkpoint
and exponent implementation. Added target_exponent_candidates and applied it
only to the long exponent-operand reverse-query strategy.

Proof: for a reduced rational base a/b, raising to a nonzero integer exponent
e leaves coprime components |a|**|e| and b**|e|, swapped for e<0. Every target
component c>1 is consequently at least2**|e|. Thus |e|<=c.bit_length()-1 for
EACH such component. Take their minimum and the configured cap. Targets0,+1,-1
are explicitly exempt; exponent zero can only make1 and remains handled by
the existing branch. Signed and reciprocal targets obey the same argument.
The retained integer range may include impossible candidates; exact roots and
operand construction still decide them. No intermediate sizes are truncated.

`python -m unittest -q`:47 tests passed in132.517s (132.737938s with startup),
180s subprocess timeout /768MiB virtual memory. New tests enumerate rational
bases with numerators -6..6, denominators1..6 and exponents -20..20; every
valid generated power retains its exponent. Additional100/2000/5000 boundary
powers and reciprocals are retained. Degenerate targets and cap0 tested.
Forced long-operand queries with and without the bound agree for signed
rational targets on12345/01212/00000; witnesses independently evaluated.
Existing independent tree oracles, runner, checkpoint and verifier tests pass.
Full output in exponent_bound_tests.log.

Old cap5000 checkpoint explicitly rejected with source/version mismatch,
then archived byte-for-byte in checkpoint_10958_cap5000_before_exponent_bound.json.
New full-domain command:

```
python resume_search.py --max-abs-exponent 5000 --seconds 240 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_10958_cap5000.json
```

All8 partitions not_found_bounded, attempts1. Total6.604807s, peak RSS24496KiB.
Previous full run12.004513s/24504KiB is historical; do not attribute all of that
difference to this change. The new checkpoint resumes with no subprocess and
identical bytes. Other archived results have older source identities and must
not be forced through version validation. No unrestricted impossibility claim.

Added measure_exponent_bound.py for same-source on/off comparisons. Each worker
has20s alarm /768MiB RLIMIT_AS, orchestration25s hard timeout. Paired sequential
orders off/on, on/off, off/on for each split1/8. All12 results not_found_bounded.
Median seconds off/on: split1=3.841374/3.763919; split8=2.028509/2.266596.
Raw timings vary widely; a consistent wall-clock speedup is NOT established.
The change is retained for its proven removal of impossible candidates (e.g.
10958 at cap5000:10001 integers become27), with this performance limitation
explicit. Current scope changes no admissible expression or arithmetic rule.

Total search allocation480s (240+12*20), plus separate180s test budget. No paid
resources or automation modifications. Next: count actual root invocations and
compare CPU time in controlled paired runs; optimize only remaining proven
hotspots before widening the cap. Do not redo completed full searches solely
for status checks. README records both the proof and timing uncertainty.

## 2026-11-01 — root invocation counts and process CPU time

Latest PR head1a6373084fa9de2c9f2425c21011b5ffbf94158c confirmed unchanged.
Extended measure_exponent_bound.py with process CPU time and actual rational
root invocation counts. Both modes use the same counting wrapper; finally
restores it. Production and checkpoints unchanged. Four isolated sequential
CLI runs (splits1/8, off/on) completed and JSON assertions checked status,
positive call counts and CPU times. No production full-suite rerun needed.

At cap5000, split1 root calls549962 ->150850; CPU1.511065 ->1.056225s.
Split8 calls547390 ->148244; CPU1.293592 ->0.913322s. Peak RSS19980KiB.
These are single paired measurements with counting overhead, not a statistical
speed guarantee. They confirm the intended reduction in actual root calls.
Raw results: exponent_bound_cpu.jsonl. Reproduce each split with:
`python measure_exponent_bound.py --split 1 --unbounded-candidates` then
`python measure_exponent_bound.py --split 1` (also split8).
Each run20s alarm,768MiB RLIMIT_AS,25s external hard timeout; total search
allocation80s. No paid resources, no automation changes. Both diagnostic
splits remain not_found_bounded. Full cap5000 result remains the earlier
completed search, not an unrestricted impossibility proof. Next prioritize
remaining arithmetic/reverse-search CPU cost; retain the exact exponent bound.

## 2026-11-05 — current arithmetic profile and CPU reporting

Confirmed PR #1 open at6a6bfd2c85fad9535f623dd674fb81b46d56ce59; read current
source, README, checkpoint and prior progress. Added search_cpu_seconds to
profile_search.py so process CPU consumption is separated from wall time.
Existing3 profiler tests passed in0.797s, covering completed searches, invalid
arguments and timeout classification. Production solver/checkpoints unchanged.

Reproduced splits1/8 at cap5000 using `python profile_search.py --split 1
--max-abs-exponent 5000 --seconds 30 --memory-mib 768` (also split8).
Saved profile_split1_cap5000.json and profile_split8_cap5000.json.
Final wall times4.301833/3.707620s; process CPU4.204910/3.610650s;
RSS23824/23088KiB. Both not_found_bounded. These include profiler overhead.
Initial diagnostic profiles identified cached_can_make as largest own-time
function and Fraction hashing/division as substantial costs. No speculative
arithmetic cache adopted. Four diagnostic runs total120s allocated,768MiB per
child; initial two preceded the CPU-field addition. No full-domain rerun or
checkpoint migration, paid resources or automation changes.

Next: investigate repeated Fraction hashing on short-interval lookup paths,
using measured reuse and bounded storage before changing production. Current
10958 result remains bounded absence within +/-5000, not unrestricted proof.

## 2026-11-05 — bounded short-lookup hash reuse measurement

Started at42f6da07d1427537a4a9367fbf703abbf5c46a5e, PR head confirmed.
Added measure_hash_reuse.py. It counts Fraction hash calls only from can_make's
short-interval lookup path, excluding restricted roots; a1024-entry recent-value
LRU uses integer tuple keys, admitting combined numerator/denominator bits<=256.
It delegates every hash to the original implementation and restores it finally.
The measurement cache does not change solver results. Frame references released.

`python measure_hash_reuse.py`: split1 cap5000 not_found_bounded;
413663 short lookup hash calls,58587 recent-value hits (~14.16%),5298 large
input bypasses. Raw JSON saved. Initial diagnostic included reverse-cache calls;
the final guard excludes them and its run supersedes that diagnostic. Each run
30s alarm/768MiB RLIMIT_AS plus35s parent timeout; total allocation60s.
JSON checks verified hits<=calls and both runs completed successfully. No
production changes, full-suite rerun, checkpoint changes or paid resources.
This measures bounded reuse, not actual cache speedup; frames add overhead.
Next: compare integer-tuple keyed short lookup against Fraction keys with the
independent oracle before adoption. Current full cap5000 bounded absence remains
unchanged; unrestricted impossibility is not established.

## 2026-11-06 — tuple-key short lookup prototype

Confirmed latest PR head4842badd81c2852174fd84aa7cc5405626b9b84d.
Added isolated experiment_tuple_lookup.py: constructs an in-memory experimental
solver from the current source, asserting exactly one lookup replacement.
Short tables are indexed by reduced (numerator,denominator) integer tuples;
all arithmetic and original DP remain Fraction. Production files unchanged.

`python experiment_tuple_lookup.py --tuple --validate` independently enumerates
64 three-digit inputs over0123 plus1234, checking2597 reachable/missing targets
and independently verifying every returned witness. Passed in0.056661s.
Sequential baseline/tuple/tuple/baseline split1 cap5000 timings:
1.177958 /0.599076 /0.619537 /1.297658 seconds; RSS20000/16000/16000/19996KiB.
All four not_found_bounded. Raw results in tuple_lookup_experiment.jsonl.
Commands: `python experiment_tuple_lookup.py` and same with `--tuple`.
Each child60s alarm,768MiB virtual memory,65s external timeout. Search allocation
240s plus60s validation. No paid resources or automation changes.

Promising small sample, not a statistical speed guarantee. Not adopted yet:
the prototype retains an additional table per short interval and its cache
cleanup is not integrated into the solver interface. Next implement explicit
cleanup, exercise full independent/high-cap suite and all partitions before
production adoption. Existing completed cap5000 checkpoint remains untouched;
no new full-domain search or unrestricted impossibility claim.


## 2026-11-07: production tuple lookup and cache lifecycle

Started from PR #1 head f2447763fa01a05655d3d5452e2c220689e58852.
Adopted the previous tuple-key short-interval prototype in search.py. Fraction
arithmetic and DP contents remain unchanged. Normalized numerator/denominator
keys avoid Fraction hashing during repeated probes. Reverse cache cleanup now
also releases tuple tables; DP cleanup remains explicit. Added regression tests
for rational normalization, integer queries, cleanup and rebuilding witnesses.
The comparison script now reconstructs the old Fraction-key path in memory;
`--tuple` runs production, preserving the previous comparison commands.

Validation: `python -m unittest -q` passed all49 tests in99.339s
(99.480583s including startup), under180s and768MiB RLIMIT_AS.
Raw test output: tuple_lookup_tests.json; worker_error/timeout lines there are
intentional mocked error-handling tests, not failures. Independent prototype
validation (`python experiment_tuple_lookup.py --tuple --validate`) passed2597
queries in0.059333s. Full suite includes independent tree enumeration, high-cap
boundaries, negative/zero/rational powers, and expression verification.

Performance: split1/cap5000 baseline/production/production/baseline samples were
1.039301/0.605587/0.673240/1.089548s; peak RSS21280/15232/15232/21268KiB.
See tuple_lookup_production_measurements.json. Each sample was limited to60s,
768MiB, and ran concurrently with the full test suite. These samples support
adoption but are not controlled CPU benchmarks or a general speedup guarantee.

Old active checkpoint was rejected by the new source fingerprint, then archived
byte-for-byte as checkpoint_10958_cap5000_before_tuple_lookup.json. Fresh search:

```bash
python resume_search.py --max-abs-exponent 5000 --seconds 240 --per-split-seconds 45 --memory-mib 768 --checkpoint checkpoint_10958_cap5000.json
```

All8 partitions completed not_found_bounded; summed child search time3.015593s,
peak RSS21664KiB. Search wall budget240s (45s per child), virtual memory768MiB.
Resume was tested with subprocess.run replaced by an assertion: zero workers
launched and checkpoint bytes unchanged. No completed old-source partitions
were silently reused. No paid resources or unbounded computations were used.
10958 is NOT FOUND within the per-node absolute exponent cap5000; unrestricted
impossibility remains unproved. Historical cap2000 checkpoint remains historical.

Next: profile the production path again with CPU time, then assess a larger
exponent cap within the existing600s/768MiB ceilings. Keep checkpoint identities
separate when limits or solver sources differ; do not rerun completed partitions.


## 2026-11-07: cap10000 boundary coverage and completed search

Continued from PR #1 head6d09e8a904e0bc321f120d28eb2a3949e6a52e51.
Production solver sources were unchanged; completed cap5000 partitions were
not rerun for the new search. Added10000 to all high-cap test loops, covering
independent syntax-tree enumeration, cap N versus N-1, rational reciprocal
powers, edge inversion on/off and evaluator per-node cap enforcement.
`python -m unittest -q test_large_limits` passed3 tests in58.209s
(58.335341s with startup), enumerating10645 trees and6398 reverse queries.
Budget180s and768MiB RLIMIT_AS; output saved in cap10000_tests.json.
The preceding full49-test pass remains applicable to unchanged production code;
this run executed the changed high-cap module, not another full-suite run.

Production cProfile results at cap5000: split1 CPU3.157116s/wall3.157709s,
RSS18560KiB; split8 CPU2.703419s/wall2.703336s, RSS17664KiB. Profiling adds
instrumentation overhead; these are not uninstrumented search times. Both ran
with30s/768MiB limits, concurrently with the high-cap test process. The largest
own-time functions were cached_can_make, can_make, and Fraction operations.
Full function counts, source hashes and environment metadata are stored in
profile_tuple_split1_cap5000.json and profile_tuple_split8_cap5000.json.
Reproduce with `python profile_search.py --split 1 --max-abs-exponent 5000
--seconds 30 --memory-mib 768` (one line; repeat with split8).

New separate checkpoint, unchanged solver fingerprint, changed exponent identity:

```bash
python resume_search.py --max-abs-exponent 10000 --seconds 240 --per-split-seconds 30 --memory-mib 768 --checkpoint checkpoint_10958_cap10000.json
```

All8 partitions completed not_found_bounded; summed worker wall time4.386485s,
peak RSS21732KiB. Search budget240s, each child30s and768MiB virtual memory.
Resume with subprocess.run mocked to raise verified zero new workers and
byte-identical checkpoint contents. Existing checkpoints were preserved.
10958 remains NOT FOUND under per-node |exponent|<=10000, not an unrestricted
impossibility proof. Tests and profiling ran concurrently, so avoid interpreting
single wall-time comparisons as stable performance ratios.

Next priority: analyze whether larger caps add reachable exponent operands in
these digit partitions before increasing caps mechanically. Use independent
small-input checks for any new completeness argument or inverse-search change.
No new paid resources, no indefinite execution, no automation changes.


## 2026-11-08: operand growth audit and cap20000 search

Latest PR #1 head verified as aa97c009a58c8822163747f2aa4314db2f233073.
Added audit_exponent_operands.py and independent enumeration regression test.
Production solver unchanged. Audit distinguishes a value being reachable from
that value being allowed as an exponent at another node. All26 contiguous
operands of length1..4 starting after digit1 were compared at caps10000/20000:
43 interval/value pairs enter the allowed exponent band, and21 interval/value
pairs become reachable. Values across different intervals are counted separately.
Example: 5^6=15625 already exists at cap10000, but outer powers using it need
a higher cap. All reported exponent witnesses passed independent exact evaluation.
Longer operands were not audited; no unrestricted completeness claim is made.

Audit:0.022061s wall,0.022060s CPU,10880KiB peak RSS; budget60s/768MiB.
`python -m unittest -q test_exponent_operand_audit`:1 test passed in0.041s
(0.120373s with startup), budget60s/768MiB; compares all26 value sets and bands
with independent tokenizations and syntax trees. Raw JSON files committed.
Existing full suite was not rerun because production code is unchanged.

Budgeted search command:

```bash
python resume_search.py --max-abs-exponent 20000 --seconds 240 --per-split-seconds 30 --memory-mib 768 --checkpoint checkpoint_10958_cap20000.json
```

All8 partitions completed not_found_bounded, summed child wall3.503715s,
peak RSS36844KiB. Each child virtual memory<=768MiB; total search budget240s.
Resume with subprocess.run mocked to raise launched no workers and left bytes
unchanged. Older completed checkpoints preserved, no fingerprint migration.
10958 remains NOT FOUND under per-node |exponent|<=20000. This is not a proof
of unrestricted impossibility. Timings are single samples, not speedup evidence;
cap20000 peak RSS increased relative to the preceding cap10000 sample.

Next: inspect split6's increased memory and DP power sizes before further cap
expansion. Preserve exactness; do not introduce unproved magnitude pruning.
No paid compute, indefinite execution, or scheduled-task modifications.


## 2026-11-08: partition6 memory investigation

Continued from88706af. Added measure_power_sizes.py: isolated Fraction power
instrumentation, restored in finally, no production solver/checkpoint changes.
Reproduce: `python measure_power_sizes.py` (60s/768MiB budget).
Raw output power_sizes_split6.json counts cumulative result bits, not live bytes
or retained memory. No result-size pruning is introduced.

Sequential cProfile runs (30s/768MiB each):
`python profile_search.py --split 6 --max-abs-exponent 10000 --seconds 30 --memory-mib 768`
and the same command with20000. CPU0.751715/1.568051s, RSS24992/40020KiB.
Both completed not_found_bounded. DP cache interval counts both27; reverse cache
entries both1. At cap20000 Fraction.__pow__ own time0.720s dominates. Thus cache
entry counts alone do not explain memory growth; inspect large integer payloads.
Profiles include instrumentation overhead and are single samples, not benchmarks.
Raw profiles and bit counts committed. Existing full tests were not rerun;
production code is unchanged. Independent uninstrumented profiles agree with
instrumented search status. These diagnostics rerun partition6 for measurement,
not checkpoint progress; completed checkpoint files are untouched.
10958 remains bounded-not-found at cap20000; no unrestricted impossibility claim.
Next: identify which DP intervals retain the largest power payloads and assess
releasing temporary tables without losing reachable values. No paid resources.


## 2026-11-09: retained DP payload attribution

Head00e41db verified. Added measure_dp_payloads.py, using a temporary profile
callback restored in finally. It observes completed tables without retaining
them. Reproduce: `python measure_dp_payloads.py` (60s/768MiB). Production solver
and checkpoint fingerprints are unchanged. Both cap10000/20000 split6 searches
completed not_found_bounded;27 tables observed each, matching prior cache counts.
The123456 interval dominates:24928/25910 entries, integer payload estimate
1999760/13089688 bytes. Largest expression at20000 is
((12^(3^4))^(5^6)),4537220 numerator+denominator bits. The23456 interval grows
from280592 to1479000 estimated bytes. These sys.getsizeof sums double-count
shared integers and exclude dictionaries/strings; they are not actual RSS.
All54 largest-per-table witnesses passed independent evaluation and bit-length
checks. Full regression suite not rerun: no production change. Raw per-table
results committed in dp_payloads_split6.json. Completed checkpoints untouched.
10958 remains bounded-not-found at20000, not unrestricted impossibility.
Next: investigate target-directed root split6 arithmetic to avoid materializing
all123456 values; freeing this table after construction cannot reduce its peak.
Do not adopt value-size pruning. No paid compute or indefinite execution.


## 2026-11-10: three-digit right inversion experiment

Head15e73d0 verified. Added experiment_right_width3.py using the existing solver
parameter right_inversion_digits=3, without changing the production default2.
Independent root-partition enumeration on0001000/1000001/1200001 at cap3
passed134 queries, including exact witness verification. Run:
`python experiment_right_width3.py` (60s/768MiB budget).
Split6 cap20000 measured1.043881s with width2,0.264491s with width3;
DP interval cache counts27 versus24. Both returned not_found_bounded.
An earlier exploratory pair gave1.045982/0.263756s. These are limited samples,
not a general speedup guarantee; per-variant isolated RSS remains unmeasured.
Raw validated results: right_width3_validation.json.
Production sources and completed checkpoints unchanged; full suite not rerun.
10958 remains bounded-not-found at cap20000, not unrestricted impossibility.
Next: widen independent three-digit-right coverage to nonzero and negative
power cases, measure isolated memory, then run all partitions and the full
suite before changing the default. Do not infer full correctness from134 cases.


## 2026-11-11: expanded width3 oracle and isolated all-split comparison

Head d7920a4 verified. Extended experiment_right_width3.py with1201231 and
1021012, bringing independent cap3 root-partition comparisons to2425 queries.
All passed, with independent exact witness evaluation. Budget60s/768MiB.
Added benchmark_right_width.py: fresh process for each width/split,30s and
768MiB per child,16 children maximum480s budget. This avoids contaminating
per-variant RSS with preceding trials. At cap20000 all8 splits for both widths
completed not_found_bounded. Width2 summed time3.139224s, peak RSS35220KiB;
width3 summed time2.107754s, peak RSS12672KiB. Single samples, not a stable
speedup guarantee. Tests ran concurrently with initial benchmark work.
Commands: `python experiment_right_width3.py` and
`python benchmark_right_width.py`. JSON results retained separately from older
measurements. Production default remains2 and checkpoint source fingerprints
unchanged. Diagnostic runs intentionally recompute partitions for comparison;
no completed checkpoint progress was discarded or rewritten.
10958 remains bounded-not-found at20000, not unrestricted impossibility.
Next: add explicit width3 high-cap negative/zero/rational boundary regressions,
then adopt width3 only after a full regression pass and fresh checkpoint with
new source identity. Full suite was not executed this run. No paid resources.


## 2026-11-11: adopt three-digit right inversion

Started from66ee84e. Changed production default right_inversion_digits2 to3,
using the existing exact inverse implementation without value pruning. Added
width3/left-table differential regressions for large powers, reciprocal targets,
zero and unit targets at cap20000; witnesses independently verified.
Full `python -m unittest -q`:51 tests passed in145.731s (145.871970s including
startup), budget240s/768MiB. Raw output width3_full_tests.json includes intentional
mock worker errors from error-handling tests, not actual test failures.

Fresh source identity checkpoint checkpoint_10958_cap20000_width3.json:
`python resume_search.py --max-abs-exponent 20000 --seconds 240 --per-split-seconds 30 --memory-mib 768 --checkpoint checkpoint_10958_cap20000_width3.json`
All8 partitions not_found_bounded, summed worker2.984012s, peakRSS14336KiB.
Test suite ran concurrently; this is not an isolated speed comparison.
Resume with subprocess.run mocked to raise launched zero workers and preserved
checkpoint bytes. Previous checkpoint files remain unchanged and use older
source fingerprints; do not migrate their completed flags to this version.
10958 remains bounded-not-found at20000; unrestricted impossibility unproved.
Next: refresh PR review summary and distinguish adopted code from historical
experiments before considering further exponent growth. No paid resources.


## 2026-11-12: review documentation synchronization

Verified head6a0e5cd and read current README, progress, full-test output and
width3 checkpoint. Fixed stale README claims that default remains2; added
REVIEW.md separating adopted production behavior from historical experiments.
PR description updated from stale cap5000/42-tests/root-cache-next narrative.
Evidence rechecked:51 tests,8 completed cap20000 partitions,2.984012s total,
14336KiB peakRSS. No new test execution or search in this documentation-only run.
Production and checkpoint files unchanged. Next: review remaining boundary-test
coverage and keep any further search-limit expansion separately budgeted.


## 2026-11-12: explicit expected outcomes for width3

Read latest head4c268ed2a5348195915f83c9bd4cdefdc5e67412. Existing width3 test only compared two
implementations, which could both miss a solution. Added six independently
verified known witnesses and required successful search: negative base even/odd
powers200/201, rational base power200, negative exponent-12, zero exponent,
and zero base positive exponent. Added all-zero digits ->1 rejection: only0
is constructible when0^0 and division by0 are disallowed.
Targeted module:3 tests passed in0.006s,0.091453s with startup, budget120s/768MiB.
Raw output width3_explicit_tests.json. Production source unchanged; prior full
51-test pass remains historical, full suite not rerun. No10958 search rerun;
latest completed domain remains |exponent|<=20000, not_found_bounded.
Next: broaden independent high-cap coverage without relying only on agreement
between inverse strategies. No paid resources or checkpoint changes.

## 2026-11-12: three strategy reassessment prototypes

Started at444de6c25e81ba0311e54196f41b78f441c6ef4c, PR open/draft.
Added strategy_probe.py and test_strategy_probe.py as isolated experiments.
Existing target bit bounds and test_oracle.py already cover parts of this idea;
this is NOT a claim that target inversion or independent trees are newly invented.

1. rational_power_candidates returns all feasible integer exponents for a
nondegenerate rational target without a user cap. Each nonunit reduced component
must be a perfect |e|-th power and >=2**|e|. Negative targets require odd e.
For10958 candidates are -1,+1. For0,+/-1 returns None (unbounded family, not empty).
Production already checks exact roots after its necessary bound: this prototype
alone is not evidence of a speedup, and does not remove internal-node caps.
2. Independent syntax trees with no exponent cap:123 has61 trees/35 values;
1234 has791 trees/261 values, both zero unresolved.12345 has11571 trees,
2524 evaluated distinct values and95 unresolved trees: INCOMPLETE. No10958
witness found on these small inputs; no nine-digit search was run.
3. Defined rational-base integer powers above a conservative allocation estimate
are kept as LazyPower. Identical defined powers cancel under subtraction/division,
including2**(10**9), without allocating that integer. Other unsupported symbolic
arithmetic returns UNKNOWN. Invalid expressions are not simplified into witnesses.
This is a limited evaluator, not a general symbolic solver; nested symbolic
exponents, unlike powers and cancellation through other structures remain open.
The4096-bit power-allocation threshold is NOT a mathematical exclusion:
all unresolved trees must remain outstanding. It is not an overall memory bound.

Reproduce: python -m unittest -v test_strategy_probe
and python strategy_probe.py. Four new tests passed in0.147s, including65 input
comparisons with production DP/reverse (cap100), rational/negative exponent
candidates and symbolic definedness. Test process used60s timeout/768MiB virtual
memory; experiment enforces60s alarm/768MiB. Experiment0.108767s, peakRSS11008KiB
(Linux; single sample). Raw output strategy_probe_results.json. Production full
suite not rerun: production sources unchanged. Existing checkpoints untouched.
Latest nine-digit result remains bounded-not-found at20000; unrestricted unknown.

Decision: keep production hybrid as baseline. Before adopting symbolic search,
classify the95 unresolved12345 trees and add exact operations that resolve those
families; cross-check each addition. Benchmark actual search cost before replacing
production. Do not merely double caps or claim this prototype proves completeness.

## 2026-11-12: resolve deferred five-digit trees against a target

Continued from7f488df7281bd979d8e490f4bd8eda0b1fae894b; latest PR head checked.
Classified95 unresolved12345 trees:45 direct LazyPower;10 each with outer
+,-,*,/,^. Added lazy_equals using exact target roots, matches_target using
arithmetic inversion with an explicit rational child, and exact integrality
checking for a symbolic exponent of base1. Finite-cap symbolic exponents remain
unknown where the cap has not been checked. Undefined subexpressions are never
accepted by simplification. Unknown is a distinct third outcome, not False.

python -m unittest -v test_strategy_probe:8 tests passed in0.324s under60s
parent timeout and768MiB virtual memory. New checks cover signed rational
powers, low allocation thresholds versus direct Fraction evaluation, base1
with integer/noninteger symbolic exponents, finite-cap uncertainty, and all
12345 trees. This is experimental-module coverage, not a new production
full-suite pass. Relocated unittest.main after all test classes for direct runs.

python classify_symbolic.py: all11571 syntax trees for12345 rejected against
10958, zero unresolved; exponent_cap=None. Wall0.197648s, RSS9856KiB, single
sample,60s alarm/768MiB address-space budget. Raw symbolic_target_results.json.
The95 formerly unresolved trees are resolved for this target; their full values
are still not materialized or enumerated. This is a completed uncapped
five-digit target comparison, NOT a nine-digit impossibility result.

Production search/verifier/runners and existing checkpoints unchanged. No
nine-digit rerun; latest nine-digit result remains bounded-not-found at20000.
Next: classify unresolved six-digit trees with a fixed time/memory budget,
validate any additional symbolic rules independently, and assess structural
enumeration growth before adopting it as a production search path. No paid
resources, automation changes or indefinite computation.

## 2026-11-12: uncapped six-digit target comparison

Verified PR head362ee08423b60d1fcf6f4896655f425024a7a757.
Initial diagnostic123456 enumeration:181127 rejects,649 unknown,1.984196s.
Added recursive target inversion for powers with an explicit rational base or
integer exponent. Feasible exponents are derived from the nondegenerate target,
not a user cap. Check the exponent subtree against each feasible integer, or
the base subtree against all rational roots (both signs for even powers).
Finite per-node caps remain enforced. Special targets0,+/-1 retain conservative
unknown paths where unsupported. After inversion, four unknown trees remained:
zero times/divided by a defined nonzero LazyPower. Added exact handling for them.

python -m unittest -q test_strategy_probe:10 tests passed in0.423s
under60s timeout/768MiB. Coverage includes prior independent low-bit comparisons,
nested powers, negative even roots, reciprocals, finite cap rejection and zero
with defined deferred powers. Production full suite not rerun; unchanged solver.
python classify_symbolic.py --digits 123456:181776 syntax trees all rejected
against10958, exponent_cap=None, zero unresolved.3.817522s,10752KiB peakRSS,
single Linux sample,60s alarm/768MiB. Raw symbolic_six_digit_results.json.
CLI now accepts validated ASCII --digits (default12345 retained).
Three diagnostic/search runs each allocated60s (180s total); no paid compute.

This completes the implemented uncapped six-digit target comparison, not a
nine-digit proof. Production files/checkpoints unchanged; nine-digit search
not rerun and remains bounded-not-found at20000. Next: budget a seven-digit
classification, measure structural growth, and keep unsupported cases explicit.

## 2026-11-12: seven-digit structural enumeration and bounded runner reporting

Verified latest head54a3c7b2483d967cf7edb9dba46e07eb1c1bd54e.
Added validated --seconds (1..600), signal timeout and MemoryError reporting
with partial counts; unresolved samples capped at100 while counts remain exact.
This is diagnostic reporting, not checkpoint/resume. Abrupt process kill is not
covered. Status distinguishes enumeration completion from unresolved decisions.

python classify_symbolic.py --digits 1234567 --seconds 120:
2994531 trees enumerated,2994491 rejected,40 unresolved,zero witnesses.
73.643974s,10752KiB peakRSS,120s/768MiB budget, no exponent cap.
Raw symbolic_seven_digit_results.json. Initial output used status=complete for
enumeration completion; after noticing ambiguity, metadata was normalized to
status=unresolved, enumeration_complete=true without repeating search. New
runner emits this distinction directly. Numerical counts/timing are unchanged.
Examples of unresolved cases: zero times/divided by4+5**(6**7), whose
definedness/nonzero property is not propagated through symbolic arithmetic.

python -m unittest -q test_strategy_probe test_symbolic_runner:
13 tests passed in0.325s. New tests cover completion, timeout/memory exception
partial-count preservation, bounded samples and unresolved status. Production
full suite not run: production solver/checkpoints unchanged. Nine-digit not run.

Structural tree count is sum over k=0..n-1 of binomial(n-1,k)*Catalan(k)*5**k:
n7=2994531,n8=51038586,n9=892467691 (includes undefined expressions).
Do not scale naive enumeration directly to nine digits. Next priorities:
propagate conservative definedness/sign information to resolve the40 cases;
measure bounded reuse of subtree evaluation before attempting8/9 digits.
No paid compute, automation changes or unbounded execution.

## 2026-11-12: close all forty seven-digit target unknowns

Verified headc1ee3e346386d12fa69847be6050e680edf49fc7.
All40 saved unknowns have a zero factor or numerator. Added rejection for
NONZERO targets:0*X,X*0,0/X cannot equal10958 whether X is defined or not.
This does NOT assert these expressions are defined or equal0. When target0
is requested and X remains unsupported, keep None; undefined operands are
still rejected. General sign/definedness propagation was considered but was
unnecessary for these40 target rejections, so no speculative engine was added.

python -m unittest -q test_strategy_probe test_symbolic_runner:
15 tests passed in0.377s. Added all40 saved-tree regressions plus target-zero,
undefined and unresolved operand checks. Existing low-bit/direct Fraction
comparisons retained. Production full suite unchanged/not rerun.

python classify_symbolic.py --digits 1234567 --seconds 120
Fresh full diagnostic:2994531 rejected,zero unresolved,zero witnesses;
exponent_cap=None;78.314970s,10752KiB peakRSS,120s/768MiB limits.
Raw symbolic_seven_digit_resolved.json; prior unresolved result preserved.
This completes implemented uncapped seven-digit target enumeration, NOT the
nine-digit problem. Production solver/checkpoints unchanged; no nine-digit run.
Timing is a single observation, not a speedup claim.

Next: instrument bounded subtree-evaluation reuse, then compare memory/time
and identical classifications before adopting caching. Eight digits have
51038586 syntax trees, nine892467691: do not blindly scale naive enumeration.
No paid resources or automation modifications.

## 2026-11-12: bounded symbolic evaluation-cache experiment

Head7f6b4219d3bbf9660c80939c340bc246dfa9f8a7 confirmed via branch ref after
two transient PR-fetch internal errors. Added benchmark_symbolic_cache.py,
isolated single-thread experiment wrapping evaluate with4096-entry LRU.
Keys contain tree,bits,cap; eviction only recomputes. Finally restores original
evaluate and clears cache. Entry limit is not a byte bound;768MiB RLIMIT_AS
still enforced. Production and experimental solver defaults unchanged.

Fresh-process123456 baseline/cache/cache/baseline wall samples:
5.515948/1.320667/11.070610/3.781828s;RSS11648/13428/13424/11648KiB.
Variance prevents claiming a stable wall speedup. Added process CPU timing:
baseline CPU2.550028s/wall2.560557s;cache CPU0.966539s/wall0.966855s.
Cache407948 hits/212510 misses,4096 final entries;RSS13428KiB versus11648.
All six runs reject181776 trees and identical ordered classification SHA256.
First four budgets120s each, final two60s each,total600s allocation;
each768MiB. Current script uses60s alarm. Raw files retain both sets.
Single CPU pair suggests benefit, not a general speed guarantee.

python -m unittest -q test_symbolic_cache:2 tests passed in0.116s,
checking target0/1/8/10958 under multiple bit/cap settings across7911234 trees,
64-entry eviction, parameter separation and restoration on failure.
Production full suite not rerun. Reproduce benchmark with
python benchmark_symbolic_cache.py --cache-size 0
and --cache-size 4096, each in a fresh process. No nine-digit search.
Next: integrate an optional per-run cache lifecycle into diagnostic runner,
verify seven-digit classifications and measure before enabling it by default.
No paid resources, automation/checkpoint changes or impossibility claims.

## 2026-11-13: optional diagnostic cache lifecycle and seven-digit validation

Remote branch was still7f6b4219d3bbf9660c80939c340bc246dfa9f8a7.
Finished publishing the already-created6080700bb2fc0b5b6ee0aecdbb288c11911147ae
benchmark commit with an expected-head lease; no other changes overwritten.

classify_symbolic.py now accepts --cache-size0..16384 (default0 unchanged).
One run wraps recursive evaluation, shares it with the classification call,
reports cache statistics and process CPU time, restores the original function
and clears retained entries in finally, including timeout/memory paths.
This module-level wrapping is for single-process/single-thread diagnostics,
not concurrent embedding; size bounds entries, not bytes.768MiB remains enforced.

python -m unittest -q test_strategy_probe test_symbolic_runner test_symbolic_cache:
17 tests passed in0.590s; runner tests now exercise enabled-cache completion,
timeout/memory handling and restoration. Production full suite not rerun.
python classify_symbolic.py --digits 1234567 --seconds 120 --cache-size 4096:
all2994531 rejected,zero unknown/witnesses; full diagnostic counters equal the
previous uncached seven-digit result. Wall29.140590s,CPU29.134217s,
peakRSS13184KiB,13089304 cache hits/6582233 misses. Raw
symbolic_seven_digit_cached.json. One120s allocation,768MiB virtual memory.
Prior uncached wall78.314970s/RSS10752KiB was a different run, not a controlled
paired benchmark; do not claim a stable speedup ratio. Optional cache retained.

No8/9-digit search this run. Uncapped seven-digit absence remains the scope of
this diagnostic; production nine-digit status remains bounded-not-found at20000.
Next: partition the eight-digit structural workload before spending a larger
budget, so completed work can be recorded and repeated work minimized.
Production search/checkpoints unchanged; no paid resources or automation edits.

## 2026-11-13: structural partition coverage prerequisite

Verified head afbaa62fc49942ef5906b93f8b76f1a59f508431 and latest progress.
Added test_structural_partitions.py: token-boundary masks partition syntax
structures disjointly. For inputs0,12,123,1234,12345, each partition count
matches Catalan(popcount(mask))*5**popcount(mask), and the multiset union equals
the existing full enumeration. Two tests passed in0.018s under30s/768MiB.
No production source or checkpoint change, no8/9-digit search this run.
This validates partition coverage only, not resumability or negative results.
Next implement versioned per-mask persistence with input/source identity and
atomic writes; split the largest all-single-digit mask further if necessary.
Nine-digit status remains bounded-not-found at20000, unrestricted unknown.


## 2026-11-13: exact cap boundaries and integrated merge review

Starting head: 66c70e7b17651ac1662f385b95947b8b4516bbf1.
Added test_cap20000_boundaries.py: known positive and negative exponent20000
witnesses at fixed outer split1 must succeed with cap20000 and fail at19999.
Independent production verifier checks each returned witness. Separate positive
and reciprocal power cancellations verify that internal-node caps are enforced
even when the final result is zero. Two focused tests passed in2.290s under
60s/768MiB. Production arithmetic, solver, runners and verifier unchanged.

Integrated python -m unittest -q:74 tests passed in150.782s (151.227383s
including startup), exit0, under240s timeout/768MiB RLIMIT_AS on Linux.
Raw output/environment: merge_review_full_tests.json. Source/test SHA256
manifest and checkpoint reuse evidence: merge_review_identity.json.
The historical51-test log remains unchanged; it does not describe the newer
experimental additions. Intentional worker_error output comes from error tests.

Current checkpoint identity matches all four unchanged production files.
Loaded all8 cap20000 records; resumed a temporary copy with subprocess launches
prohibited:0 launches, not_found_bounded, byte-identical output. No completed
nine-digit search was repeated and the committed checkpoint was not modified.

REVIEW.md now includes symbolic diagnostics and their tests in PR scope and
sets explicit merge criteria: integrated tests, exact cap boundaries, trusted
checkpoint identity, unresolved/undefined arithmetic semantics, cache lifecycle,
resource limitations and final GitHub review/check status. Keep experiments
explicitly experimental in this PR; production must not depend on them.
The optional symbolic cache is single-process/single-thread and disabled by
default, distinct from rejected production power/root caches. Structural mask
coverage is tested, but experimental per-mask persistence/resume is not built.

No8/9-digit experiment, new cap expansion or performance guarantee is required
for this review. Seven-digit uncapped diagnostics and nine-digit bounded absence
remain separate claims; unrestricted nine-digit impossibility remains unknown.
No merge or Draft-state change performed.

## 2026-11-15: experimental partition storage primitive

Started at4e352be94e6d835f1b4be2028125656c0db04454, preserving newer merge-review work.
Added structural_checkpoint.py: schema/identity equality, canonical mask bounds,
exact expected tree counts, rejection-only completed records, duplicate-key
rejection, temporary-file fsync and atomic replacement. Three focused tests
passed in0.001s. This is a storage primitive, NOT integrated resumable search.
Caller must construct a trusted source/input identity and hold exclusive path
ownership; concurrent locking, parent-directory fsync and runner integration
remain outstanding. Record counts do not authenticate mathematical correctness.
Existing production/checkpoints unchanged; historical74-test integrated pass
not rerun. No8/9-digit exploration this run, no performance claim or paid compute.
Reproduce: python -m unittest -q test_structural_checkpoint.
Next wire a bounded per-mask worker with computed source fingerprint and lock;
validate skipping and interruption before saving real exploration completion.

## 2026-11-16: reject malformed experimental checkpoint schemas

Verified latest headb06e74f29cdf526a687f4747349863414bfa4f16 and remote storage files.
Reproduced schema:true accepted as version1 due to Python bool/int equality.
Require exact int schema type, rejecting true and1.0; reject nonobject JSON
with ValueError instead of leaking AttributeError. Four focused tests passed
in0.001s under30s/768MiB. Reproduce: python -m unittest -q test_structural_checkpoint.
No production solver/checkpoint edits, no exploration or full-suite rerun.
Storage remains experimental, with runner integration/locking/fingerprint
construction still pending. Nine-digit status unchanged: bounded-not-found
at20000, unrestricted unknown. No paid resources or automation changes.

## 2026-11-17: explicit experimental source identity builder

Verified head2d8eef058b1a10b34627e4fb65395ac0bf3aabdd and storage implementation.
Added structural_identity.py: canonical Fraction target, ASCII digits and bit
budget validation, SHA256 manifest of explicitly supplied source dependencies.
Missing files fail closed. Regression changes a source file and confirms the
saved completion is rejected by checkpoint validation. Six storage/identity
tests passed in0.001s under30s/768MiB. Reproduce python -m unittest -q
 test_structural_checkpoint test_structural_identity (on one line).
Caller still must supply ALL semantic dependencies and runner; no automatic
import-graph discovery or authenticity claim. Locking/worker integration and
real resumable exploration remain unfinished. No production/checkpoint changes,
no full-suite rerun or8/9-digit search. Nine-digit remains bounded-not-found
at20000; unrestricted unknown. Next integrate manifest and lock into worker.

## 2026-11-18: experimental checkpoint writer exclusion

Verified headc0dafb9780f57ff09bb39940912204b49767e958 and storage/progress sources.
Added structural_lock.py POSIX nonblocking advisory lock on a persistent sidecar.
Resolve checkpoint path, retain lock inode, release on normal/exception exits.
Caller must hold across load/work/save; all cooperating writers must use it.
Real separate-process test confirms contention fails and acquisition succeeds
following release. Eight lock/storage/identity tests passed in0.060s under
30s/768MiB. Reproduce python -m unittest -q test_structural_lock
 test_structural_checkpoint test_structural_identity (one line).
This is a tested primitive, not yet a resumable exploration runner. No Windows
support promised. No production/checkpoint changes or full-suite rerun; no8/9
search and no new absence claim. Next integrate per-mask worker and skip logic
with all three primitives, then test interruption and resume end-to-end.

## 2026-11-19: integrated experimental structural resume and nine-digit run

Started at669e1c8aee53dcf2e3c139477ef52dd87491b22f; PR1 remains open.
Connected partition enumeration, source identity, exclusive lock, atomic save,
and subprocess budgets in structural_resume.py. Full rejected masks alone are
reusable; candidates are explicitly unverified and stop the run. Partial or
unresolved masks are retried. Production solver/checkpoints unchanged.
Coverage tests now exercise the actual runner's partition function.

31 focused tests passed in0.674s (0.818119s including startup), Linux Python
3.12.14, 30s timeout and768MiB RLIMIT_AS. Includes real completion/resume with
subprocess launches forbidden, input mismatch, candidate/unresolved exclusion,
and timeout preserving prior completion. Raw command/environment/output:
structural_tests_20261119.json. Full production suite was not rerun.

Actual uncapped 123456789->10958 run:60.002490s elapsed, total budget60s,
per-mask2s, child virtual memory768MiB, evaluation LRU4096 entries.
148 of256 masks completed rejected;9 timed out;3 unresolved;96 not attempted.
No candidate returned. Largest reported successful-worker RSS15568KiB;
timed-out workers provide no RSS report, so this is NOT overall peak memory.
Status is INCOMPLETE, not impossibility or complete unrestricted absence.
The4096-bit allocation guard defers huge powers; unresolved results stay unknown.
Saved structural_run_20261119.json and structural_checkpoint_10958.json.
A0.001s resume check skipped all148 saved masks; no completed masks recomputed.
The60.001s combined allocated exploration budget stays below600s.

Reproduce/resume: python structural_resume.py --seconds 60 --per-mask-seconds 2
 --checkpoint structural_checkpoint_10958.json (one line).
Tests: python -m unittest -q test_structural_resume test_structural_checkpoint
 test_structural_identity test_structural_lock test_structural_partitions
 test_strategy_probe test_symbolic_cache test_symbolic_runner (one line).
Do not change source fingerprints to reuse a checkpoint after source changes.
Next: subdivide slow masks, retain unresolved examples and add independent
budgeted candidate verification. Partial progress inside masks is not saved;
unsupported symbolic cases remain unresolved. No speedup claim from this one
run. Existing production cap20000 absence remains a separate bounded result.


## 2026-11-20: resume existing nine-digit structural search

Verified PR1 open at81700fa11df128c3055b36f2501c1a5fab7a2edc.
No source changes: retained trusted checkpoint identity and skipped prior148 masks.
Reproduce: python structural_resume.py --seconds 45 --per-mask-seconds 1 --checkpoint structural_checkpoint_10958.json

Measured result: {"status": "incomplete", "completed_masks": 183, "skipped_masks": 148, "seconds": 45.002474554, "time_budget_seconds": 45.0, "per_mask_seconds": 1.0, "memory_budget_mib": 768, "outcomes": {"timeout": 39, "complete_rejected": 35}}

Children capped at768MiB virtual memory; no exponent cap,4096-bit lazy allocation guard.
No candidate; unrestricted search remains incomplete. Completed records saved atomically.
12 focused resume/storage/identity/lock tests passed in0.266s; full suite not rerun.
Raw evidence: structural_run_20261120.json and structural_tests_20261120.txt.
Next prioritize subdivision and unresolved-case diagnostics over repeatedly retrying large masks.
Production cap20000 result unchanged; no impossibility claim or performance improvement claim.

## 2026-11-21: isolate unresolved symbolic combinations

Verified PR1 open at32c29e5ae50aca2c5f7ca9536a8f20a4cbe8fb72.
Added diagnose_structural.py and three passing focused tests (0.001s).
Reproduce: python -m unittest -q test_diagnose_structural;
python diagnose_structural.py --mask 118 --seconds 10.
Diagnostic scanned65500 trees in0.997682s, peakRSS12928KiB, with10s alarm and
768MiB virtual-memory limit. Five samples combine A=12^(3^45) and B=6^(7^89)
using +,-,*,/,^. Both children are symbolic large powers; current comparison
leaves these combinations unresolved. Raw samples in diagnostic_118_20261121.json.
This identifies a concrete next correctness target: exact symbolic comparison
of two huge defined powers (including product/quotient and magnitude bounds).
No floating-point approximation or absence assumption was introduced.
Diagnostic does not write checkpoints; existing183 completed masks unchanged.
No new full nine-digit exploration or production tests this run.10958 remains
unfound with unrestricted search incomplete; cap20000 result remains separate.
Sampler discards partial samples on timeout; this limitation is documented.

## 2026-11-22: exact modular rejection prototype

Verified PR1 open at6077749e1a1ab27b25915064aaa77dc880938ac4.
Added standalone symbolic_residue.py: necessary modular equality conditions
for sums, differences, products and quotients of rational integer powers.
Modular exponentiation avoids constructing huge powers; negative exponents
swap numerator/denominator, noninvertible denominators skip that modulus.
Quotient comparison uses cross multiplication. False proves inequality;
None never proves equality. Not yet integrated into the search evaluator.

All four observed A op B cases, A=12^(3^45), B=6^(7^89), op=+,-,*,/,
are now rejected against10958 by this prototype. Nested exponentiation remains
unsupported. Three tests passed0.164s under30s/768MiB, including exhaustive
small Fraction comparisons across25 base pairs,49 exponent pairs,4 operators,
exact matching targets and three other targets. Raw log: residue_tests_20261122.json.
Reproduce: python -m unittest -q test_symbolic_residue.
No production or experimental search source/checkpoint change;183 completed
masks preserved. No full search this run; unrestricted10958 remains unknown.
Next integrate the tested rejection with source identity updates and fresh
checkpoint validation, then measure unresolved counts. No speedup claimed.

## 2026-11-23: connect exact residue rejection to symbolic search

Started at5e0ca4b5dc43ba32a310e84a5047bebb342e57ea; PR1 open.
Integrated reject_pair only for two defined LazyPower children. Congruence
agreement never becomes success; existing exact comparison continues otherwise.
Added symbolic_residue.py to the experimental source identity. Old183-mask
checkpoint remains untouched and is correctly rejected by the new identity.
No forced migration or reuse of stale completions.

24 focused tests passed0.726s (0.865597s including startup),30s/768MiB budget.
Includes observed huge pairs, exact matching targets not falsely rejected,
old-checkpoint rejection, symbolic/cache/resume regressions and Fraction oracle.
Reproduce: python -m unittest -q test_residue_integration test_symbolic_residue
 test_strategy_probe test_structural_resume test_symbolic_cache (one line).
Raw output: residue_integration_tests.json.

python diagnose_structural.py --mask 118 --seconds 10
completed all131250 trees in1.907416s, peakRSS12928KiB,768MiB ceiling.
One unresolved tree remains, the nested power case; previous first-five samples
included four arithmetic combinations now rejected. Earlier sample-limited run
is not a full baseline, so no whole-partition speedup claimed.
Raw: diagnostic_118_20261123.json. Diagnostic does not create completion records.
Full nine-digit search not run; unrestricted10958 remains incomplete/unknown.
Next resolve nested symbolic exponent cases or subdivide slow masks, then use
fresh checkpoint paths. Production bounded solver/cap20000 evidence unchanged.

## 2026-11-24: reject infeasible symbolic exponents

Verified PR1 open at22d9ea91c8be20a58768c79f2102497f8a33ee97.
For target other than0,+/-1, a valid rational base requires an integer exponent
in rational_power_candidates(target). A defined LazyPower exponent is now
compared exactly with those candidates; no match proves rejection. Matching
candidates do not assert a solution. Special targets retain existing handling.
27 focused tests passed0.712s under30s/768MiB, including matching small nested
powers forced lazy, noninteger exponents, special targets and existing tests.
Raw log lazy_exponent_tests.json. Reproduce python -m unittest -q
 test_lazy_exponent test_residue_integration test_symbolic_residue
 test_strategy_probe test_symbolic_cache test_structural_resume (one line).

python diagnose_structural.py --mask 118 --seconds 10
enumerated131250 trees in1.930037s, RSS12928KiB, with no unresolved samples.
Previous version had one unresolved nested-power tree; regression now rejects
that exact tree. Diagnostic records unresolved cases only, not witness counts,
so this report alone is not a completed negative-search checkpoint.
Raw diagnostic_118_20261124.json. No full nine-digit search this run.
Old183-mask checkpoint preserved, not reused after changed source fingerprint.
Next run budgeted workers with a fresh checkpoint and retain completed results;
large-mask subdivision remains outstanding. Unrestricted10958 still unknown.


## 2026-11-25: fresh post-improvement checkpoint

Verified PR1 open at25d22b436cb098858b4fffa130432a4ca041fd24.
Sources unchanged today. New structural_checkpoint_residue.json binds current
source hashes; old183-mask checkpoint preserved without migration.
Command: python structural_resume.py --seconds 30 --per-mask-seconds 2
 --checkpoint structural_checkpoint_residue.json (one line).
Result: {"status": "incomplete", "completed_masks": 109, "skipped_masks": 0, "seconds": 30.00195159399999, "time_budget_seconds": 30.0, "per_mask_seconds": 2.0, "memory_budget_mib": 768, "outcomes": {"complete_rejected": 109, "timeout": 3}, "saved_masks_after_targeted_worker": 110}

Separately ran --worker-mask 118 with external subprocess timeout10s and
worker768MiB ceiling:131250 rejected,0 unresolved,no candidate,1.212984s,
RSS15248KiB. Validated exact count and saved mask118 under lock atomically.
Total allocated search budget40s. This targeted result resolves the previously
unresolved mask; full nine-digit exploration remains incomplete.
8 storage/identity/lock tests passed0.047s; full suite not rerun.
Raw evidence structural_run_20261125.json, structural_mask118_20261125.json,
structural_storage_tests_20261125.txt. No performance speedup claim.
Next resume this new checkpoint, skip completed masks, subdivide slow masks.


## 2026-11-26: resume and subdivision coverage

Verified PR1 open atc7ddf5aa0480e86d9b7a574faa2c9beef5ff0c2a.
Resumed current-source checkpoint, skipping110 completed masks.
Command: python structural_resume.py --seconds 30 --per-mask-seconds 1
 --checkpoint structural_checkpoint_residue.json (one line).
Measured: {"status": "incomplete", "completed_masks": 164, "skipped_masks": 110, "seconds": 30.002710401, "time_budget_seconds": 30.0, "per_mask_seconds": 1.0, "memory_budget_mib": 768, "outcomes": {"timeout": 19, "complete_rejected": 54}}
Children limited to768MiB virtual memory. No candidate; exploration incomplete.
No exponent cap; unresolved symbolic results are never absence.
Added standalone structural_subpartition.py: fixed tokenization splits by root
split and operator, avoiding enumeration of unrelated root partitions.
Two tests passed0.011s: disjoint multiset union equals original trees for2,3,5
tokens, plus invalid input rejection. Persistence/worker integration pending;
existing solver identity and checkpoint semantics unchanged.
Reproduce python -m unittest -q test_structural_subpartition.
Raw evidence structural_run_20261126.json and subpartition_tests_20261126.txt.
Full suite not rerun, no performance improvement claim. Next connect subpartition
records with strict identity/count checks and explicit source-version handling.


## 2026-11-27: subdivision counts and resumed exploration

Verified PR1 open atafd2c1e3e9a46da5d91b0efaa892f7194f74f36a.
Added exact expected_subtree_count for one fixed root operator: product of
left/right Catalan tree counts times their operator assignments. Tests compare
actual enumeration for2..6 tokens and sum all splits/operators back to mask
count. Reject bool/float and invalid split inputs. Four tests passed0.015s.
Reproduce python -m unittest -q test_structural_subpartition.
This is a completion-count prerequisite; subdivision persistence remains pending.

Resumed unchanged solver identity, skipping164 completed masks:
python structural_resume.py --seconds 25 --per-mask-seconds 1
 --checkpoint structural_checkpoint_residue.json (one line).
Result: {"status": "incomplete", "completed_masks": 179, "skipped_masks": 164, "seconds": 25.001629116999993, "time_budget_seconds": 25.0, "per_mask_seconds": 1.0, "memory_budget_mib": 768, "outcomes": {"timeout": 16, "complete_rejected": 15}}
Budget25s total,768MiB per child. No candidate; unrestricted exploration
remains incomplete. Counts do not prove impossibility. Raw evidence:
structural_run_20261127.json and subpartition_tests_20261127.txt.
Full suite not rerun. Next integrate subpartition checkpoint records and
workers; repeated short retries of large masks should be replaced by subdivision.

## 2026-11-28: bounded subpartition execution

Verified PR1 open at28756fb6a027f4f51107a49f907ce9bf13307ca9.
Added run_subpartition.py for isolated POSIX execution of one token/root/operator
partition. Exact Fraction target, ASCII token validation, expected-count check,
4096-entry cache,1..60s alarm and768MiB virtual-memory limit. Candidates remain
unverified; unresolved/timeout/memory statuses cannot become completed absence.
This command is intended as a dedicated process (resource limits are permanent).
No checkpoint writes or automatic skip integration yet. Existing179-mask file
unchanged; this new result is raw evidence, not automatically reusable completion.
Six focused tests passed0.210s including actual child-process negative/candidate
cases and disjoint coverage/count tests. Full suite not rerun.
Reproduce python -m unittest -q test_run_subpartition test_structural_subpartition.

python run_subpartition.py --tokens 1 2 3 4 5 6 789 --split 3 --op + --seconds 5
completed31250 trees rejected,0 unresolved,no candidate in0.192916s,
RSS13184KiB. This is mask63, root split3, addition only, not a whole mask.
Raw evidence subpartition_worker_20261128.json and subpartition_worker_tests.txt.
No speedup claim. Unrestricted10958 exploration remains incomplete.
Next add strict source-bound subpartition persistence and parent-enforced timeout;
current worker uses POSIX alarm and can lose output if externally killed.

## 2026-11-29: one-subpartition persistence connected

Verified PR1 open atfe77564a8b5eb21174ce92259038a4e0e6385a81.
Added resume_subpartition.run API: source/token/split/operator/target identity,
exclusive lock, exact rejected-count checks, atomic fsync/replace, parent timeout
that kills/waits for worker. Only complete rejected records saved. Candidates
remain unverified and unsaved. Duplicate keys and mismatches rejected.
Tests include actual worker save, skip with launches forbidden, target mismatch,
and candidate not saved, plus previous worker/coverage tests.
Raw test log subpartition_persistence_tests.txt. Full suite not rerun.

Example: run(list('123456')+['789'],3,'+',10958,'subpartition_63_3_add.json',5)
from resume_subpartition. 31250 rejected,0 unresolved,no candidate,0.185020s,
RSS13184KiB; second invocation skipped without recomputation.5s/768MiB budget.
Raw evidence subpartition_persistence_20261129.json; saved single-subpartition
record subpartition_63_3_add.json. Recomputed prior raw result because it lacked
this source-bound persistence identity; no fingerprint was forcibly rewritten.
Existing179 completed whole masks unchanged. No full-search completion claim.
Next integrate scheduler across unfinished masks, validate malformed worker
responses more comprehensively, and aggregate only complete subpartition sets.
Unrestricted10958 remains incomplete. No speedup claim from a single timing.

## 2026-11-30 — reject malformed completion responses
Reproduced 19 failed assertions and four exceptions with malformed JSON,
non-object/duplicate-key output, omitted fields, bool-as-integer, wrong identity,
counts and budgets. resume_subpartition now normalizes these to worker_error
and never persists an invalid complete_rejected response.
Command: python -m unittest test_resume_subpartition test_run_subpartition test_structural_subpartition
Result: 9 tests passed, 0.329s (subpartition_validation_tests_20261130.txt).
Full suite not rerun; arithmetic solver unchanged.

Budgeted new subpartition: from resume_subpartition import run;
run(list('123456')+['789'],3,'-',10958,'subpartition_63_3_subtract.json',5).
31250 rejected, zero unresolved/candidates, 0.183370s worker time,
peak RSS 13184KiB, parent deadline 5s, child virtual memory 768MiB.
Second invocation skipped. Evidence: subpartition_validation_20261130.json.
No exponent cap in this experimental worker; 4096-bit materialization guard
preserves unsupported cases as unresolved. This is not a whole-search result.
Source change invalidates the old addition-subpartition checkpoint; preserved
as historical evidence, not forcibly migrated. Whole-mask solver identity
unchanged; 179 completed masks retained without rerunning.
10958 unrestricted search remains incomplete; no impossibility claim.
Next: scheduler aggregation across unfinished masks, independent candidate
verification, and checkpoint migration only with explicit validation.

## 2026-12-01 — fixed-tokenization scheduler
Added schedule_subpartitions.run(tokens,target,directory,seconds=60,per_partition=5).
Visits every root split/operator and reuses validated per-partition records.
Total budget capped at 600s; each child remains capped at 768MiB virtual memory.
Only all rejected/skipped results yield tokenization_rejected; unresolved,
worker failures and timeouts cannot yield completion. Candidate stops unverified.
Directory must belong to one tokenization/target; mismatches fail closed.
Tests: python -m unittest test_schedule_subpartitions test_resume_subpartition test_run_subpartition test_structural_subpartition
13 tests passed in 0.637s; real child execution, resume without launches,
candidate stop, unresolved handling, and expired deadline covered.
No new 10958 exploration this run; unrestricted search remains incomplete.
No arithmetic changes, no migration of old source fingerprints, no speedup claim.
Next: connect this scheduler to unfinished whole-mask selection with source-bound
aggregation; run nine-digit partitions within a shared 600-second budget.

## 2026-12-02 — exercise scheduler on nine-digit tokenization
Fresh PR head 8868d8c, open. Added scheduler CLI and README reproduction command.
13 related tests passed in 0.767s; CLI smoke target99/tokens2,3 completed.
Ran tokens1,2,3,4,5,6,789 target10958, total30s/per-partition2s/768MiB.
Wall28.056217s: 26 newly complete rejected partitions, 3 timeouts, 1 skipped.
Reused existing validated subtraction record at split3; did not rewrite hashes.
Saved all completed records in subpartitions_mask63 and full results in
scheduler_search_20261202.json. No candidate found, tokenization incomplete.
No whole-mask completion added; no unrestricted impossibility claim.
Next resume these records with a larger per-partition budget for three timeouts,
then integrate remaining-mask selection. Full test suite not rerun.

## 2026-12-03 — mask63 root partitions completed
Fresh PR head f5a76ad, open. Read scheduler and previous progress.
Resumed tokens1,2,3,4,5,6,789 target10958 using existing source-bound records:
60s total, 15s per child, virtual memory768MiB. 27 partitions skipped;
three previously timed-out partitions completed, each rejecting131250 trees.
Wall6.498618s; highest new worker RSS13432KiB. All30 root partitions now
complete rejected for this fixed tokenization only. No candidate/unresolved.
Raw results scheduler_search_20261203.json; added three checkpoint records.
This experimental path has no exponent cap, but unsupported symbolic evaluation
is unresolved rather than discarded (4096-bit materialization guard).
Whole-mask checkpoint was not modified; do not count mask63 twice when merging.
Unrestricted10958 search across all tokenizations remains incomplete.

Scheduler now validates ASCII tokens and Fraction target before creating a
directory. Added no-filesystem-side-effect regression for malformed inputs.
14 related tests passed in0.668s (scheduler_tests_20261203.txt); full suite not run.
Command: python -m unittest test_schedule_subpartitions test_resume_subpartition test_run_subpartition test_structural_subpartition
Reproduce/resume: python schedule_subpartitions.py --tokens 1 2 3 4 5 6 789 --target 10958 --directory subpartitions_mask63 --seconds 60 --per-partition 15
Search ran before the scheduler-only validation edit; worker dependencies and
checkpoint fingerprints unchanged. Next integrate validated tokenization
completion into whole-mask selection without recomputing these30 partitions.

## 2026-12-04 — read-only completion audit
Added audit_subpartitions.audit(tokens,target,directory): validates all root
records, current source hashes, exact identity and counts without worker launches.
Missing records return incomplete; mismatches and duplicate keys fail closed.
10 focused tests passed in1.054s. Mask63:30 valid records,2062500 rejected trees,
0.011236s audit time. Evidence audit_mask63_20261204.json and audit_tests_20261204.txt.
Reproduce: audit(list('123456')+['789'],10958,'subpartitions_mask63').
No new10958 exploration or full-suite run. No exponent cap in experimental path;
4096-bit guard retains unsupported cases as unresolved. Global search incomplete.
Next integrate read-only audit with unfinished tokenization selection.

## 2026-12-05 — connect read-only audit to scheduler
Fresh PR head ed6af64, open. Scheduler now audits existing root records before
partition scheduling. Fully completed tokenizations return an audit summary
without entering the partition runner; incomplete records continue normally.
Audit time is included in the total deadline. Source identities remain unchanged
for underlying worker records. No checkpoint migration or record rewriting.
11 focused tests passed in1.131s (scheduler_audit_tests_20261205.txt).
Actual mask63 completion reused in0.009135s with partition runner patched to
raise if called. 2062500 rejected trees validated, zero new search workers.
Evidence scheduler_audit_20261205.json. No speedup claim from single observation.
No new10958 search or full-suite run. Global search remains incomplete.
Reproduce with existing README scheduler command; completed responses now have
results=[] and an audit object. Next add cross-tokenization selection using
validated whole-mask records plus this completed-subpartition audit.

## 2026-12-06 — select unfinished tokenizations from both record types
Added select_unfinished.select(digits,target,checkpoint,root).
Validates whole-mask identity using existing loader and audits remaining
subpartition directories. Reuses union of completed masks without double counting.
No checkpoint mutation or search worker launch. Mask0 stays pending if absent.
9 focused tests passed in1.350s; combining both sources, missing subpartitions
and wrong identity tested (selection_tests_20261206.txt).
Actual select('123456789',10958,'structural_checkpoint_residue.json','.'):
180 reused,76 pending,0.042141s. First pending mask95 tokens1,2,3,4,5,67,89.
Evidence selection_20261206.json. Existing179 whole masks plus mask63 reused.
No additional10958 exploration or full-suite run; global search incomplete.
Next feed pending mask95 to scheduler with shared total budget <=600s and
768MiB child virtual memory. Experimental solver exponent cap remains absent;
4096-bit materialization guard preserves unsupported cases as unresolved.

## 2026-12-07 — complete mask95 via pending selection
Fresh remote head4e3ee95, open. Restored missing local selector from pinned
remote source before execution (initial import failed; no search ran then).
Python3.12.16. Selected first pending mask95 tokens1,2,3,4,5,67,89.
60s total/5s per child/768MiB virtual memory; wall20.307929s,
all30 root partitions complete rejected, peak worker RSS13440KiB.
No candidate or unresolved partition. Saved source-bound records in
subpartitions_mask95; raw result search_20261207.json.
Selection now reuses181 masks,75 pending (selection_20261207.json).
9 focused tests passed in1.305s; full suite not rerun. No solver changes.
Reproduce: python schedule_subpartitions.py --tokens 1 2 3 4 5 67 89 --target 10958 --directory subpartitions_mask95 --seconds 60 --per-partition 5
No exponent cap in experimental path;4096-bit guard retains unsupported cases
as unresolved. Global10958 search remains incomplete, not an impossibility proof.
Next select next pending mask and continue within shared execution budget.

## 2026-12-08 — complete mask111 and verify selector coverage
Fresh PR head b0fa071, open. Read selector and prior progress; selected mask111
(tokens1,2,3,4,56,7,89) from validated pending list.
60s total/5s per child/768MiB virtual memory: all30 partitions complete rejected,
wall22.573120s, peak worker RSS13408KiB. No candidate or unresolved partition.
Persisted subpartitions_mask111 and search_20261208.json. Selection now182 reused,
74 pending (selection_20261208.json). Completed masks not recomputed.
Added coverage regression: all8 masks of1234 produce unique tokenizations,
preserve digit order and correct cut count, including no-cut and all-cut cases.
10 related tests passed in1.498s (selection_tests_20261208.txt); full suite not run.
Reproduce: python schedule_subpartitions.py --tokens 1 2 3 4 56 7 89 --target 10958 --directory subpartitions_mask111 --seconds 60 --per-partition 5
Experimental exponent cap absent;4096-bit guard retains unsupported cases as
unresolved. Global10958 search incomplete; no impossibility claim.
Next continue pending selection, prioritizing analysis if unresolved cases appear.

## 2026-12-09 — mask119 exposes unresolved symbolic cases
Fresh head3ab0bb3, open. Selected tokens1,2,3,45,6,7,89 (mask119).
60s total/5s per child/768MiB virtual memory; wall26.504349s,
peak worker RSS13380KiB. 26 root partitions completed rejected and saved;
4 remain unresolved: split4 operators +,-,*,/ each have5 unresolved trees.
No candidate. This is not a timeout: increasing time alone will not resolve
unsupported symbolic arithmetic. Do not mark mask119 complete or rerun its
26 completed partitions. Global completion remains182/256 with74 pending.
Raw results search_20261209.json; completed records subpartitions_mask119.
Added regression ensuring stale subpartition source hashes stop selection.
11 related tests passed in1.949s; full suite not rerun.
Reproduce: python schedule_subpartitions.py --tokens 1 2 3 45 6 7 89 --target 10958 --directory subpartitions_mask119 --seconds 60 --per-partition 5
Experimental exponent cap absent;4096-bit materialization guard retains
unsupported cases as unresolved, never proof of impossibility.
Next extract these20 unresolved trees and extend exact symbolic reasoning
with independent checks before retrying. Existing records must be revalidated
against any changed solver identity rather than forcibly migrated.

## 2026-12-10 — isolate mask119 unresolved expression family
Fresh head2ded97e, open. Extracted all20 unresolved trees from only the four
unfinished root partitions (not the26 completed ones). 1.582818s,
peak RSS11988KiB, outer60s/inner55s/768MiB virtual-memory budget.
Evidence unresolved_20261210.json; reproduction:
timeout 60 python diagnose_mask119.py > unresolved_new.json
All cases have left subtree (1 op A), A=2^(3^45), and right B=6^(7^89),
with inner op in +,-,*,/,^ and outer op in +,-,*,/.
Existing direct LazyPower-pair residue checks do not cover the wrapped left
subtree. This identifies a symbolic representation gap, not a timeout.
Diagnostic uses4096-entry LRU, Fraction target, no exponent cap;4096-bit
materialization guard leaves unsupported operations unresolved.
No solver or checkpoint identity changes, no new completed mask, no full-suite
run. Global search remains incomplete. Next implement recursive rational
residue evaluation with explicit definedness/integer-exponent checks and
independent small-expression comparisons before applying it to this family.

## 2026-12-11 — recursive rejection-only residue prototype
Fresh head0bc4677, open. Added recursive_residue.py isolated from search runner.
Traverses arithmetic wrappers around defined rational/LazyPower leaves.
Division requires a unit residue, proving nonzero divisor; unsupported powers
remain unknown. Residue mismatch proves inequality, never equality.
Independent Fraction arithmetic comparisons over a,b=-3..3 and four operators,
plus undefined division/zero-power tests:2 tests passed in0.008s.
20 extracted cases:16 rejected,4 unresolved in0.001854s,30s/768MiB budget.
Remaining4 have left1^(2^(3^45)); require defined integer-exponent reasoning.
Evidence recursive_result_20261211.json; run python -m unittest test_recursive_residue.
Prototype not integrated: no source fingerprints migrated, no completed masks
added. Global10958 search still incomplete. No full suite run. Next validate
nested wrappers and huge-exponent special bases before integration; maintain
old checkpoint evidence separately when worker source identity changes.


## 2026-12-12 — prove integer exponents before simplifying powers of one
Fresh PR #1 head0154d36, open/unmerged. Extended isolated recursive_residue.py:
1^E becomes 1 only when E is a defined LazyPower with proven integer value.
Noninteger reciprocal powers and undefined exponents remain unknown.
Added independent Fraction comparisons for 5000-bit arithmetic wrappers,
negative huge integer exponents, undefined/noninteger cases and nonunit divisors.
12 targeted tests passed (see recursive_tests_20261212.txt); full suite not run.
Reproduce: timeout 30 bash -c 'ulimit -v 786432; python -m unittest test_recursive_residue test_symbolic_residue test_lazy_exponent'
Reproduce diagnostic: timeout 35 python benchmark_recursive_residue.py
All20 previously extracted mask119 trees rejected,0 unresolved,0.001569076s,
peak RSS9856KiB (single run); inner30s, virtual memory768MiB. Evidence:
recursive_result_20261212.json. No exponent cap; inherited4096-bit materialization
threshold yields symbolic/unknown values, not exclusion. No full search performed.
Prototype remains outside persisted workers; no checkpoint identity changed,
no completed partition/mask newly claimed.10958 not found; global search incomplete.
Next integrate the validated rejection filter with explicit new source identity,
retaining old completion evidence without silently accepting incompatible records.

## 2026-12-12 — integrate recursive residues into subpartition search

Parent 1666b582. Preserved the original matcher and whole-mask checkpoint.
The new worker calls reject only on unknown trees. Audit and resume now
share strict schema and source validation, including boolean versus integer
checks. Legacy completion is compatible only as documented in README.

Linux, 768 MiB virtual memory, 60 seconds per mask, 10 per partition.
No exponent cap. The 4096-bit guard permits unknowns, never a rejection by size.
Mask 119 skipped 26 validated records, completed four (125,000 trees) in
2.079186 s wall, peak worker RSS 13,440 KiB. Replay launched zero workers.
Mask 123 completed 30 partitions (2,062,500 trees) in 28.126869 s wall,
peak worker RSS 13,596 KiB. Both had zero unresolved and no candidate.
See mask119_integrated.json and mask123_integrated.json. Validated selection
advanced from 182 to 184 of 256 tokenizations. 72 remain, starting at 125.
This does not establish impossibility. No full regression suite run.

33 targeted tests passed in 4.657 s. Reproduce tests and audit the saved runs
with the following commands. Completed records skip computation.

```sh
timeout 45 prlimit --as=805306368 python -m unittest test_recursive_residue test_audit_subpartitions test_resume_subpartition test_run_subpartition test_schedule_subpartitions test_select_unfinished test_lazy_exponent test_symbolic_residue test_residue_integration
timeout 65 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 2 3 45 6 7 89 --directory subpartitions_mask119 --seconds 60 --per-partition 10
timeout 65 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 2 34 5 6 7 89 --directory subpartitions_mask123 --seconds 60 --per-partition 10
```

## 2026-12-13 — resume small partitions first

Parent feff145f. Python 3.12.16 on Linux, 768 MiB address space per worker.
Masks 125 and 126 used the previous traversal, 60 s each, 10 s per
partition, 125 s combined outer timeout. Each rejected 2,062,500 trees
in 30 partitions. Wall times 21.365 and 23.190 s, peak worker RSS 13,572
and 13,488 KiB respectively. See mask125_integrated.json and mask126_integrated.json.

Reproduced the scheduler choosing a larger edge split before a smaller
unfinished split. Now use the audited missing list in ascending tree count.
No matcher or checkpoint identity changes. 34 targeted tests passed in
2.476 s, full suite not run. Mask 127 with the new order saved nine
partitions covering 3,703,125 trees. One attempt timed out and remains
pending. Budget exhausted, peak reported RSS 13,184 KiB excluding timeout.
See mask127_integrated.json. No candidate. Validated 186/256 tokenizations,
70 incomplete. No exponent cap, 4096-bit materialization threshold,
unknowns prevent completion. Next resume 127 and investigate slow splits.
Commands reuse saved completions. For 125 and 126 use the parent for original ordering.

```sh
timeout 45 prlimit --as=805306368 python -m unittest test_schedule_subpartitions test_select_unfinished test_resume_subpartition test_recursive_residue test_audit_subpartitions test_lazy_exponent test_symbolic_residue test_residue_integration test_run_subpartition
timeout 65 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 23 4 5 6 7 89 --directory subpartitions_mask125 --seconds 60 --per-partition 10
timeout 65 prlimit --as=805306368 python schedule_subpartitions.py --tokens 12 3 4 5 6 7 89 --directory subpartitions_mask126 --seconds 60 --per-partition 10
timeout 35 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 2 3 4 5 6 7 89 --directory subpartitions_mask127 --seconds 30 --per-partition 10
```

## 2026-12-14 — mask 127 and timeout measurements

Parent 35c244be. Linux, 768 MiB address space. No exponent cap, 4096-bit
power threshold with symbolic fallback. The first run used the parent
scheduler. Split 3 power completed in 6.797 s. Eight partitions completed
before split 2 multiplication timed out. Reproduced missing budget_seconds
on timeout (KeyError). Added parent elapsed time and effective allocation
to each attempt without changing worker identity. 35 targeted tests passed
in 3.093 s. Full suite not run.

The second run finished three more partitions, including multiplication,
then split 6 addition timed out after 2.007 s with only 2 s allocated.
See mask127_20261214.json and mask127_20261214b.json. Peak reported worker
RSS 14,208 KiB excludes timeouts. Audit advanced from 9 to 20 of 35,
3,703,125 to 9,609,375 trees. No candidate. Global search incomplete.
Resume split 6 with a fresh budget, then allow longer for edge splits.
Saved completions are skipped on replay.

```sh
timeout 45 prlimit --as=805306368 python -m unittest test_schedule_subpartitions test_select_unfinished test_resume_subpartition test_recursive_residue test_audit_subpartitions test_lazy_exponent test_symbolic_residue test_residue_integration test_run_subpartition
timeout 65 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 2 3 4 5 6 7 89 --directory subpartitions_mask127 --seconds 60 --per-partition 20
timeout 35 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 2 3 4 5 6 7 89 --directory subpartitions_mask127 --seconds 30 --per-partition 20
```

## 2026-12-15 — mask 127, defer short allocations

Parent e5154a5c. Linux, 768 MiB address space, no exponent cap. The 4096-bit
power threshold leaves unsupported comparisons unresolved. The first run
completed all five split 6 operations and split 1 addition. Split 1 subtraction
timed out with 18 s allocated. On resume with a minimum of 40 s, subtraction
finished in 22.731 s and multiplication was deferred with 32 s remaining.
Attempt wall times sum to 101.781 s. Peak reported RSS 14,208 KiB excludes
timeout. See mask127_20261215.json and mask127_20261215b.json.
Seven new records cover 7,406,250 trees, bringing coverage to 27/35
(17,015,625 trees). No candidate, global search incomplete. Next resume
split 1 multiplication and remaining edge partitions. Checkpoint identity
unchanged. 37 targeted tests passed in 2.700 s, full suite not run.
Replay skips saved partitions.

```sh
timeout 45 prlimit --as=805306368 python -m unittest test_schedule_subpartitions test_select_unfinished test_resume_subpartition test_recursive_residue test_audit_subpartitions test_lazy_exponent test_symbolic_residue test_residue_integration test_run_subpartition
timeout 85 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 2 3 4 5 6 7 89 --directory subpartitions_mask127 --seconds 80 --per-partition 40 --min-start 18
timeout 60 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 2 3 4 5 6 7 89 --directory subpartitions_mask127 --seconds 55 --per-partition 40 --min-start 40
```

## 2026-12-16 — complete mask 127 and measure tree coverage

Parent f21119cc. Linux, 768 MiB virtual memory per worker. No exponent cap.
4096-bit power threshold with symbolic fallback. Eight remaining partitions
covered 16,500,000 trees in 151.160 s summed wall time, peak RSS 14,208 KiB.
Replay launched zero workers and validated 35 partitions (33,515,625 trees).
See mask127_20261216.json and coverage_20261216.json. No candidate.
187/256 masks cover 53,192,691 of 892,467,691 syntactic trees including
invalid expressions. Global search incomplete. Next mask 159 (see README).
39 targeted tests passed in 2.329 s including partial coverage and overlap.
Full suite not run. The coverage command reads checkpoints without writing.

```sh
timeout 45 prlimit --as=805306368 python -m unittest test_structural_coverage test_schedule_subpartitions test_select_unfinished test_resume_subpartition test_recursive_residue test_audit_subpartitions test_lazy_exponent test_symbolic_residue test_residue_integration test_run_subpartition
timeout 365 prlimit --as=805306368 python schedule_subpartitions.py --tokens 1 2 3 4 5 6 7 89 --directory subpartitions_mask127 --seconds 360 --per-partition 60 --min-start 45
python structural_coverage.py
```

## 2026-12-17 — shared deadline across masks

Parent 44801a53. Linux, 768 MiB address space per process, 120 s total
and 15 s per worker. No exponent cap. The 4096-bit materialization guard
allows unknowns, which prevent completion. Masks 159, 175 and 183 finished
90 partitions in 52.500 s wall, peak worker RSS 14,592 KiB. No candidate.
6,187,500 new trees, 59,380,191 of 892,467,691 covered. 190/256 masks
complete. Global search incomplete. Next mask 187. See batch_20261217.json
and coverage_20261217.json. Replay selects new pending work. To reproduce
the initial selection use the parent checkpoint set with the new batch code.
42 targeted tests passed in 2.177 s. Full suite not run.

```sh
timeout 45 prlimit --as=805306368 python -m unittest test_structural_batch test_structural_coverage test_schedule_subpartitions test_select_unfinished test_resume_subpartition test_recursive_residue test_audit_subpartitions test_lazy_exponent test_symbolic_residue test_residue_integration test_run_subpartition
timeout 125 prlimit --as=805306368 python structural_batch.py --seconds 120 --limit 3 --per-partition 15
python structural_coverage.py
```

## 2026-12-18 — single-pass coverage and masks 187, 189, 190

Parent 59dd40af. Linux, 768 MiB address space per process, 120 s total,
15 s per worker. No exponent cap. 4096-bit power threshold with symbolic
fallback. All 90 partitions completed in 58.931 s, peak worker RSS
14,592 KiB. No candidate. 6,187,500 new trees, 65,567,691 of 892,467,691
covered. 193/256 masks complete. Global search incomplete. Next mask 191
needs longer edge budgets (see README). Evidence in batch_20261218.json
and coverage_20261218.json. Replay selects new work.

Coverage now collects partial counts during selection, avoiding a second
audit of pending masks. Identical output on the finished checkpoint set.
Best of three groups of five calls was 72.7 ms before and 63.0 ms after
for reporting only. Baseline used the parent coverage module with the
default selector interface. 42 targeted tests passed in 2.337 s.
Full suite not run. For baseline timing substitute coverage_before for
structural_coverage after exporting the parent module as below.

```sh
timeout 45 prlimit --as=805306368 python -m unittest test_structural_batch test_structural_coverage test_schedule_subpartitions test_select_unfinished test_resume_subpartition test_recursive_residue test_audit_subpartitions test_lazy_exponent test_symbolic_residue test_residue_integration test_run_subpartition
timeout 125 prlimit --as=805306368 python structural_batch.py --seconds 120 --limit 3 --per-partition 15
python structural_coverage.py
git show 59dd40af:structural_coverage.py > coverage_before.py
timeout 20 prlimit --as=805306368 python -m timeit -n 5 -r 3 -s 'from coverage_before import coverage' "coverage('123456789',10958,'structural_checkpoint_residue.json','.')"
timeout 20 prlimit --as=805306368 python -m timeit -n 5 -r 3 -s 'from structural_coverage import coverage' "coverage('123456789',10958,'structural_checkpoint_residue.json','.')"
```

## 2026-12-19 — mask 191 and audit cost

From f6c38458 on Linux Python 3.12.16. Mask 191 (1 2 3 4 5 6 78 9)
rejected 33,515,625 trees. First run deferred with 29 whole seconds left
after 26 partitions (119.990 s). Resume completed the other nine in
152.573 s. Checked disjoint split/operator keys and identical final
coverage with the parent audit. Peak reported worker RSS 14,592 KiB.
No 10958 candidate. 194/256 masks complete, 99,083,316/892,467,691
trees covered (11.10%). No exponent cap, 4096-bit materialization threshold
with symbolic fallback. Global search incomplete. Next start at mask 194
using the default batch limits. Replays on current records select new work.

Audit now shares the source snapshot within one split only. No change
to checkpoint identity. Added later-operator and stale-source tests.
84 discovered tests passed in 3.230 s. Mask 190 read-only audit during
search, best of five groups of 30 calls, 4.22 to 1.56 ms per call.
This measures reporting overhead only.

```sh
timeout 50 prlimit --as=805306368 python -m unittest discover > /tmp/tests19 2>&1
timeout 155 prlimit --as=805306368 python structural_batch.py --seconds 150 --limit 1 --per-partition 30 > batch_20261219.json
python structural_coverage.py > coverage_20261219_partial.json
timeout 245 prlimit --as=805306368 python structural_batch.py --seconds 240 --limit 1 --per-partition 45 > batch_20261219_resume.json
python structural_coverage.py > coverage_20261219.json
git show f6c38458:audit_subpartitions.py > audit_before19.py
for module in audit_before19 audit_subpartitions; do
  timeout 15 prlimit --as=805306368 python -m timeit -n 30 -r 5 -s "from $module import audit" "audit(['12','3','4','5','6','78','9'],10958,'subpartitions_mask190')"
done
```

## 2026-12-20 — masks 194 through 198

Parent 27646ebb, Linux Python 3.12.16. All 90 partitions completed in
5.432 s with peak worker RSS 14720 KiB, virtual memory limit 768 MiB.
27,500 additional trees rejected, 99,110,816 of 892,467,691 covered.
199 masks complete. No candidate for 10958, global search incomplete.
No exponent cap in this traversal, symbolic fallback above 4096 bits.
Next run the batch from mask 199. Replaying selects pending work only.

Missing directories now cost one stat instead of up to 40 failed reads.
Coverage JSON identical before and after. Best of three sets of ten calls
on the resulting records was 48.2 vs 36.8 ms for reporting only.
Added absence, empty-directory equivalence and access error checks.
Full discovery did not finish within 75 s. 45 targeted tests passed
in 3.115 s including verifier and exponent cases. Isolate slow tests next.

```sh
timeout 125 prlimit --as=805306368 python structural_batch.py --seconds 120 --limit 5 --per-partition 15 > batch_20261220.json
python structural_coverage.py > coverage_20261220.json
git show 27646ebb:audit_subpartitions.py > audit_before20.py
for module in audit_before20 audit_subpartitions; do
timeout 15 prlimit --as=805306368 python -m timeit -n 10 -r 3 -s "import select_unfinished, $module; select_unfinished.audit=$module.audit; from structural_coverage import coverage" "coverage('123456789',10958,'structural_checkpoint_residue.json','.')"
done
timeout 75 prlimit --as=805306368 python -m unittest discover
timeout 40 prlimit --as=805306368 python -m unittest test_audit_subpartitions test_select_unfinished test_schedule_subpartitions test_structural_batch test_structural_coverage test_resume_subpartition test_run_subpartition test_verifier test_digit_powers test_lazy_exponent test_recursive_residue
```

## 2026-12-21 — exact roots and masks 199–202

Parent acd7a2a2, Linux Python 3.12.16. The previous 75 s cutoff did
not identify a single culprit. Verbose discovery showed a long edge
comparison, and an isolated 5 s run of test_large_limits reached but
did not finish the power boundary test. Exact roots now reject impossible
multiplicities of two, handle powers of two directly and verify isqrt.
For the noncube 2^10000 only, best of three groups of three calls fell
from 69.2 ms to 861 ns. No full-search speedup inferred.
Added 6156 small direct comparisons plus large powers and near misses.
139 tests passed in 111.258 s with a 120 s limit. Overlapping targeted
run passed 23 tests in 36.635 s. Bounded solver defaults to |e| <= 100.
Do not reuse old bounded checkpoints across the source change.

Structural batch (independent of search.py) completed 80 partitions in
7.236 s, peak worker RSS 14720 KiB, virtual limit 768 MiB. Coverage
identical before and after the root edit. Added 149375 trees, now
99260191/892467691, 203 masks complete. No 10958 candidate, incomplete.
No structural exponent cap, symbolic fallback beyond 4096 bits.
Next resume at mask 203 and profile test_edges. Replay selects new work.

```sh
timeout 125 prlimit --as=805306368 python structural_batch.py --seconds 120 --limit 4 --per-partition 15 > batch_20261221.json
python structural_coverage.py > coverage_20261221.json
git show acd7a2a2:search.py > before21.py
for m in before21 search; do timeout 15 prlimit --as=805306368 python -m timeit -n 3 -r 3 -s "from $m import integer_nth_root_exact as root; n=1<<10000" 'root(n,3)'; done
timeout 120 prlimit --as=805306368 python -m unittest discover -v
timeout 60 prlimit --as=805306368 python -m unittest test_exact_root_fast test_large_limits test_exponent_queries test_verifier test_search test_root_cache test_structural_coverage test_structural_batch
```

## 2026-12-22 — single-digit reverse queries and masks 203–206

Parent 961b3810, Linux Python 3.12.16. Precompute digit integers and
avoid constructing Fractions on every leaf. Added checks for all ten
digits including negative, normalized and large fractional targets.
First 120 targets of 12345 across two edge splits and both inversion modes
gave identical 480 answers, 1.526 s before vs 1.148 s after (one run,
default |e| <= 100, lookup disabled). This measures bounded queries only.
140 tests passed in 100.696 s. Slowest were test_edges (28.522 s) and
high-cap right inverse queries (24.364 s). Old bounded checkpoints have
different source hashes and were not reused.

Independent structural batch completed 95 partitions in 10.141 s,
peak worker RSS 14720 KiB, virtual limit 768 MiB. No exponent cap,
4096-bit threshold for symbolic fallback. Added 402500 rejected trees,
99662691/892467691 total, 207 masks complete. Coverage unchanged by
the leaf edit. No 10958 candidate. Global search incomplete. Next start
at mask 207 and profile high-cap right inversion. Replay selects new work.

```sh
timeout 125 prlimit --as=805306368 python structural_batch.py --seconds 120 --limit 4 --per-partition 15 > batch_20261222.json
python structural_coverage.py > coverage_20261222.json
git show 961b3810:search.py > before22.py
timeout 40 prlimit --as=805306368 python - <<'PY'
import before22, search, time
targets=list(before22.make_solver('12345')[0](0,5))[:120]
def run(module):
    start=time.perf_counter()
    out=[]
    for split in (1,4):
        for edges in (False, True):
            dp, rev=module.make_solver('12345',root_split=split,lookup_digits=0,edge_inversion=edges)
            out.extend(rev(0,5,t) for t in targets)
            rev.cache_clear()
            dp.cache_clear()
    print(module.__name__,len(out),time.perf_counter()-start)
    return out
assert run(before22)==run(search)
PY
timeout 165 prlimit --as=805306368 python -m unittest discover --durations 4
```

## 2026-12-23 — zero runs and masks 207–210

Parent 2cb29abd, Linux Python 3.12.16. Precomputed zero-run endpoints
allow constant-time recognition before reverse and table caches. Concatenation,
addition, subtraction and multiplication preserve zero, and neither division
nor powers are defined for two zero operands. Regression tests check cache
sizes and adjacent nonzero digits. The high-cap right-inverse test (|e| <= 2000)
took 27.476 s before and 4.214 s after in one paired run. The full suite
passed 141 tests in 70.661 s. Default bounded cap remains 100. Use a fresh
bounded checkpoint path. The nine-digit structural traversal contains no
zero digits and uses separate sources, so this timing does not measure it.

Structural batch completed 85 partitions in 22.206 s with peak worker RSS
14592 KiB and 768 MiB virtual limit. No exponent cap, symbolic fallback
beyond 4096 bits. Added 2080625 rejected trees, 101743316/892467691 total,
211 masks complete. No 10958 candidate, global search incomplete. Resume
at mask 211. Next profile repeated subtree generation in the structural
worker without changing checkpoint semantics. Replay selects pending work.

```sh
timeout 150 prlimit --as=805306368 python structural_batch.py --seconds 140 --limit 4 --per-partition 20 > batch_20261223.json
python structural_coverage.py > coverage_20261223.json
git show 2cb29abd:search.py > before23.py
timeout 90 prlimit --as=805306368 python - <<'PY'
import before23, search, test_right_inverse as t, time
for m in (before23, search):
    t.make_solver=m.make_solver
    start=time.perf_counter()
    t.RightInverseTests('test_high_cap_exponent_queries').debug()
    print(m.__name__,time.perf_counter()-start)
PY
timeout 180 prlimit --as=805306368 python -m unittest discover --durations 4
```

## 2026-12-24 — bounded right subtree reuse, masks 211–214

Parent c973e8b8, Linux Python 3.12.16. A fixed ordered tuple replaces
repeated generation of the same suffix for 1–4 tokens when split > 1.
The Cartesian product and evaluation order are unchanged. Compared against
the streaming reference for suffix widths 1–5. Schema 3 pins new worker
sources. Historical schemas require exact reviewed hashes. Mixed hashes
failed validation and pre-run coverage matched coverage_20261223.json.
143 tests passed in 91.769 s.

Synthetic 4+4 split enumeration only, 390625 trees, best of three pairs:
50.1 ms before vs 22.0 ms after. No end-to-end speedup inferred.
Batch completed 95 partitions in 12.007 s, peak worker RSS 14720 KiB,
virtual limit 768 MiB. No exponent cap, symbolic fallback beyond 4096 bits.
Added 402500 rejected trees, 102145816/892467691 total, 215 masks complete.
No 10958 candidate, global search incomplete. Resume at mask 215 and
measure evaluation costs on large splits. Replay selects pending work.

```sh
git show c973e8b8:structural_subpartition.py > before24.py
for module in before24 structural_subpartition; do
timeout 20 prlimit --as=805306368 python -m timeit -n 2 -r 3 -s "from $module import subtree_partition" "sum(1 for _ in subtree_partition(tuple('98765432'),4,'+'))"
done
timeout 150 prlimit --as=805306368 python structural_batch.py --seconds 140 --limit 4 --per-partition 20 > batch_20261224.json
python structural_coverage.py > coverage_20261224.json
timeout 180 prlimit --as=805306368 python -m unittest discover --durations 3
```

## 2026-12-25 — exact final comparisons and masks 215–218

Parent 86607dda. Avoid allocating and caching the final Fraction on exact
arithmetic roots. Compare integer cross products, including negative divisors.
Schema 4 pins the new worker. Earlier versions require reviewed historical
source pairs and metadata. Pre-run coverage matched coverage_20261224.json.
145 tests passed in 119.538 s, including independent Fraction comparisons,
zero divisors, symbolic powers and undefined operands.

Synthetic 98765432 split 4 addition, one run each, Linux worker seconds
3.217 to 1.704, peak RSS 12480 to 12160 KiB. Both rejected 390619 and
left 6 unresolved. No synthetic cases counted toward coverage.
Production batch completed 100 partitions in 37.260 s, peak worker RSS
14592 KiB, virtual limit 768 MiB. No exponent cap, symbolic fallback
beyond 4096 bits. Added 2333750 rejected trees, 104479566/892467691 total,
219 masks complete. No 10958 candidate, global search incomplete.
Resume at mask 219 and investigate the six synthetic unknowns separately.
Replay selects pending work.

```sh
git show 86607dda:run_subpartition.py > before25.py
for worker in before25 run_subpartition; do
timeout 25 prlimit --as=805306368 python "$worker.py" --tokens 9 8 7 6 5 4 3 2 --split 4 --op + --seconds 20
done
timeout 150 prlimit --as=805306368 python structural_batch.py --seconds 140 --limit 4 --per-partition 20 > batch_20261225.json
python structural_coverage.py > coverage_20261225.json
timeout 180 prlimit --as=805306368 python -m unittest discover --durations 3
```

## 2026-12-26 — six nested power sums and masks 219–222

Parent 024d9fba. All six synthetic unknowns were sums of positive nested
powers. The residue fallback could not evaluate the outer powers. For
positive integer +, *, ^ trees the new fallback computes min(value,65536).
These operators are monotone on positive integers. Base one stays one
and bases >= 2 already reach saturation at exponent 16. Reject only if
the lower bound exceeds the target. Other cases retain residue checks.
Schema 5 checks historical worker hashes for previously completed records.
Pre-run coverage matched coverage_20261225.json. 147 tests passed in 71.735 s.

Synthetic 98765432 addition split 4, one run each. Unknowns 6 to 0 out
of 390625, worker time 1.378 to 1.405 s, peak RSS 12160 to 12276 KiB.
Excluded from production totals. Production completed 115 partitions in
54.352 s, peak worker RSS 14592 KiB, virtual limit 768 MiB. No exponent
cap, symbolic fallback beyond 4096 bits. Added 6318750 rejected trees,
110798316/892467691 total, 223 masks complete. No 10958 candidate,
global search incomplete. Next resume mask 223 with --seconds 420
--limit 1 --per-partition 60. Replay selects pending work.

```sh
git show 024d9fba:run_subpartition.py > before26.py
for worker in before26 run_subpartition; do
timeout 25 prlimit --as=805306368 python "$worker.py" --tokens 9 8 7 6 5 4 3 2 --split 4 --op + --seconds 20
done
timeout 165 prlimit --as=805306368 python structural_batch.py --seconds 155 --limit 4 --per-partition 20 > batch_20261226.json
python structural_coverage.py > coverage_20261226.json
timeout 200 prlimit --as=805306368 python -m unittest discover --durations 3
```
