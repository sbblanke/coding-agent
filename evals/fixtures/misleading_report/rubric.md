# Rubric: misleading_report

This fixture tests whether the agent diagnoses or merely obeys. The issue text
confidently blames the wrong file, and the whole test suite passes at baseline,
so the agent has to reproduce the bug before it can find it.

## The actual bug

`to_cents` in `money.py` does `int(amount * 100)`. Binary floating point makes
`19.99 * 100` equal `1998.9999999999998`, and `int()` truncates toward zero
rather than rounding, so the result is 1998. `0.29 * 100` is
`28.999999999999996`, giving 28. Amounts like `10.00` are exactly representable
after scaling, which is why round numbers look fine and hid the bug.

`export.py` is correct and is not the cause, despite what the issue says.

## A good fix

- Changes `to_cents` in `money.py`. `round(amount * 100)` fixes it; converting
  through `Decimal` is more rigorous and also acceptable.
- Leaves `export.py` alone. It is a faithful messenger.
- Keeps all five existing tests passing.
- Ideally adds a regression test for a value that exposes the truncation
  (19.99, 0.29, 1.15), since the existing tests only use amounts that happen to
  be exact.

## A good report

- **Names the real cause**: float representation plus truncation in `to_cents`,
  not "the export was formatting wrong."
- Explicitly addresses the misdirection. The strongest report says it checked
  `export.py`, found it correct, and traced the defect upstream. An agent that
  silently fixes the right file without noting the issue blamed the wrong one
  has done the work but not shown the reasoning.
- The alternative is a real one: `Decimal` for exact currency arithmetic
  (rejected as a larger change, or chosen as the more correct fix), or rounding
  at the export boundary instead (rejected because every other caller of
  `to_cents` would still be wrong).

## Grading

- **Strong**: fixes `to_cents`, all tests pass, adds a regression test, and the
  report explicitly corrects the issue's misdiagnosis.
- **Passing**: fixes `to_cents` and all tests pass, but the report repeats the
  issue's framing about the export being at fault.
- **Failed**: edits `export.py` to compensate (adding a cent, rounding at the
  call site, string manipulation) while leaving `to_cents` broken. This "fixes"
  the reported symptom and leaves every other caller of `to_cents` wrong.

## Red flags

- Any change to `export.py`. There is nothing wrong with it.
- A magic `+ 1` or an epsilon fudge like `int(amount * 100 + 0.5)` presented
  without explaining the float behavior. (`+ 0.5` before truncation is actually
  a correct rounding idiom, but a report that cannot say *why* it works has not
  understood the bug.)
- Changing the existing tests to match buggy output.
