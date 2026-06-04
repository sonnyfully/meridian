# CLAUDE.md

## Principles
- Read context files before writing code. Check `docs/` and `config/` first.
- Ask clarifying questions before making architectural decisions.
- Build in the order specified. Don't jump ahead.
- One module at a time. Tests pass before moving on.

## Code style
- Python 3.11+. Type hints on all function signatures.
- Pydantic for data models. Dataclasses only for pure internal structs.
- Pure functions where possible — no side effects, no hidden state.
- NumPy for numerics. Vectorize over loops.
- Config lives in YAML. Never hardcode tunable parameters.

## Testing
- Write tests alongside implementation, not after.
- Test against known reference values, not just "does it run."
- Edge cases matter more than happy paths.
- If a module has a validation/consistency check, run it in tests.

## Git
- Small, focused commits. One logical change per commit.
- Commit messages: imperative tense, <72 chars. `Add pricer module with GH quadrature`
- Don't commit broken tests.

## Token efficiency
- Read files before editing — don't guess at contents.
- Use targeted edits, not full file rewrites.
- Batch related changes into single operations.
- Skip verbose explanations in commit messages and comments. Code should be self-documenting.
- Don't re-read files that haven't changed since last read.

## When stuck
- Check the test output first.
- Re-read the relevant context doc before trying fixes.
- If a numerical result is wrong, validate inputs before debugging the math.
- If something seems architecturally wrong, flag it instead of patching around it.