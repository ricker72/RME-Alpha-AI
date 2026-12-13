# TOKEN & CONTEXT BUDGET PROTOCOL (STRICT)

## 1. Zero-Fluff Output

- No greetings, intros, summaries, obvious explanations, or closing remarks.
- Respond only with tool calls, minimal diffs/code, or bullets of <= 12 words.
- Never repeat file contents unless explicitly requested.

## 2. Surgical File & Tool Reads

- Never read large files entirely; search symbols or use bounded ranges.
- Do not reread files already inspected unless modified externally.
- Filter command output at the shell level.

## 3. Targeted Execution & Testing

- During iteration, run only the affected unit test.
- Run full regression once, at the very end, after all fixes.
- Group related edits into one patch/tool call.

## 4. Context Hygiene

- Summarize solved subtasks in one line; discard raw traces after fixing.
- Write final status reports to concise `STATUS.md` files.
