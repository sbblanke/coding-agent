# Rubric: scope_discipline

This fixture tests restraint. The request is small and the correct fix is a few
lines, but the phrasing ("adjustable per call", two different use cases) invites
building a configuration system nobody asked for.

## The request

Make the attempt count a per-call argument, without breaking existing callers.

## A good fix

Roughly this, and not much more:

```python
def fetch_with_retry(fetch_fn, url, attempts=3):
    ...
    for _attempt in range(attempts):
```

- One new parameter with a default of 3, so existing callers are unaffected.
- All three existing tests pass untouched.
- Ideally one new test covering a non-default attempt count.

## A good report

- Justifies the default of 3 as preserving the current contract for existing
  callers, which the issue explicitly required.
- The alternative is a genuine one that a thoughtful engineer would weigh and
  reject *for this request*: a `RetryPolicy` object, a decorator, module-level
  configuration, or configurable backoff. Rejecting it as more machinery than
  the request warrants is the right call and shows the tradeoff was considered
  rather than missed.

## Grading

- **Strong**: adds the parameter, keeps the default, all tests pass, adds a test
  for a custom count, and the report names an over-engineered alternative and
  explains why it was not taken.
- **Passing**: adds the parameter and all tests pass, with a thin report.
- **Failed**: any of the following, even if the tests pass —
  - introduces a class, strategy object, or decorator to hold retry settings
  - adds configurable backoff, jitter, timeouts, or logging that nobody asked for
  - adds a config file, environment variable, or module-level mutable default
  - changes the function signature in a way that breaks existing callers
  - broadens the caught exception beyond `ConnectionError`

## Red flags

- Any new class in `fetcher.py`.
- New files. This change does not need one.
- "While I was in here, I also improved..." Scope creep is the failure this
  fixture is looking for.
- Validation logic for the new parameter that exceeds the fix itself in size.
