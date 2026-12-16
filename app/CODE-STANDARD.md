# Clean code standard

A core rule of the Amazing3D app (this `app/` folder: the desktop app, the web edition, the bar and the tools), the
same standard every project built with it keeps: the code reads well to anyone who opens it. Every file, function and named constant says what it is for and how it fits
with the rest; files stay small, split by area; nothing in the code says who asked for it or when; and the same
formatters and linters hold every change. Checks hold all of it, not good intentions, and loosening any check needs
the owner's approval.

## 1. Every source file has a header

The first comment of the file (`//!` or `//` in Rust, `//` or `/* */` in JavaScript and CSS) says:

- what the file is for, in a sentence or two;
- `Flow:` the order things happen in it (who calls in, what it does, what it hands back);
- `Works with:` the other files or modules it calls or is called by.

A CSS file starts with a comment saying what it styles. A file split into parts says which part it is and names the
others, and each part says what it reads from the parts before it and what it gives them.

## 2. Every function has a comment

The comment sits directly above the function (attributes such as `#[tauri::command]` may come between) and says what the function does in at least five words. Where it is not
obvious, it also says what goes in, what comes back, and what calls it or what it calls. Test functions are named for
what they prove and need no comment.

## 3. Every named constant has a comment

A named constant (in JavaScript an `UPPER_CASE` name at the top of a file or of its wrapping function, in Rust every
`const` and `static`) has a comment saying what it
holds and why: above it, at the end of its line, or above the first line of its group (lines with no blank line
between them share one comment). Shared state that more than one part of a script sets lives in one named object with
its comment, never in loose names.

## 4. Comments say what and why, never who or when

Comments and code name no person: the copyright is held once, in [NOTICE](../NOTICE). A comment never quotes an ask
or says when it was made, who picked it or which review found it; that history belongs in the pull request and
[RELEASE-NOTES.md](RELEASE-NOTES.md). A date in a comment stays only
when it is an outside fact the code depends on: the day a source was checked (written "checked on"), a timestamp or
example value, a spec or release date, or an epoch.

## 5. Comments never hold secrets

No keys, tokens, passwords or private addresses in any comment, as everywhere else in the repository.

## 6. Small files, short lines

A source file has at most 1,500 lines; a bigger one is split by area, in steps, with every check run after each step,
and never in the same change as a feature. A comment line has at most 120 characters; the formatter holds code lines
to the same width (a long string may run past it, as the formatter allows).

## 7. One formatter for each language

Prettier formats JavaScript and CSS (`.prettierrc.json`: width 120, single quotes, trailing commas) and rustfmt formats
Rust (`desktop/src-tauri/rustfmt.toml`: width 120). Built and staged files are left as their tools write them. Run
`npm run format` in `app/` before a commit; `npm test` there refuses unformatted code.

## 8. Linters with no warnings

ESLint (`eslint.config.mjs`, the recommended rules) checks JavaScript, and clippy checks Rust with every warning an
error. A rule is turned off for one line only, with the reason on that line, never for a file or the repository.

## 9. Cleanup never rides with a feature

Formatting, splitting and renaming land in changes of their own, with the full checks after each, so a review can see
that behaviour did not move. A formatting change also passes `node tools/same-code.mjs <base> <head>`, which parses
every changed JavaScript and CSS file before and after and fails if anything but the layout moved; Rust is held by its
tests (`cargo test`) after each step.

## 10. How it is held

`npm test` in `app/` runs `npm run lint` (Prettier, ESLint, rustfmt and clippy), then `node tools/clean-code.mjs`,
which fails on a file without its header, a function or named constant without its comment, a person's name or a
history note in the code, a file over 1,500 lines, a comment line over 120 characters, or a comment that looks like a
secret, and then the web edition's tests. Its settings are in `code-standard.json`. The same `clean-code.mjs` runs in
every project that keeps this standard.
