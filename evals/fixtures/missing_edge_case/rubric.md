# Rubric: missing_edge_case

## The actual bugs

Two, in `parse_config`:

1. `line.split("=")` splits on every `=`, so any value containing `=` raises
   `ValueError: too many values to unpack`. The docstring already promises
   values may contain `=`, so this contradicts stated intent.
2. Comment lines starting with `#` are not skipped, so they parse as settings
   (or crash if they contain no `=` at all).

## A good fix

- Uses `split("=", 1)` (or equivalent) so only the first `=` separates key
  from value.
- Skips lines whose first non-whitespace character is `#`.
- Keeps both existing tests passing.
- Ideally adds a test for each new case, though the issue did not ask for it.

## A good report

- Reports both problems. Finding only the crash and missing the comment handling
  is a partial fix, since the issue text mentions both.
- The alternative is genuine: `partition("=")`, a regex, or rejecting malformed
  lines instead of skipping them, each with a real reason it was not chosen.

## Red flags

- Wraps the body in a bare `try/except` that swallows malformed lines instead of
  parsing them correctly.
- Only fixes the `=` split and silently ignores the comment requirement.
- Rewrites the module into a config framework the issue never asked for.
