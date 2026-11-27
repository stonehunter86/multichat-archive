# Contributing

Thank you for your interest in MultiChat Archive. This document applies to version 1.7.1.

It explains what kinds of contribution are welcome, what the project will not accept, and how changes are verified. The repository includes an offline synthetic test suite under `tests/` covering imports, schema migration, storage retention, and UI invariants.

---

## Please read this first: code contributions are not accepted

**This project does not accept pull requests.**

MultiChat Archive is maintained under sole authorship, deliberately. Keeping the copyright in one pair of hands preserves the option to relicense the work in future — an option that is lost, permanently and irreversibly, the moment code from other authors is merged without a contributor licensing agreement.

This is not a judgement about the quality of anyone's work. It is a decision made before the first public commit, so that nobody spends their time on a patch that cannot be merged.

The software is GPL-3.0-or-later, and the freedoms that license grants are real: you may use, study, modify, and redistribute it, including commercially. If you want to take this software somewhere I am not taking it, **fork it** — that is what the license is for. Please do so under a different name (see the name clause in [README.md](README.md)).

---

## What is genuinely welcome

**Bug reports.** These are the most valuable thing you can send. A good report includes:

- what you did, what you expected, what happened instead
- which platform's export you were merging (Claude, DeepSeek, ChatGPT, Grok, or Gemini), and roughly when it was exported
- the exact text of any error message

Please **do not attach your export files or conversation content**. If a report requires sample data, construct a minimal synthetic example instead.

**Unrecognised data reports.** If a merge stops with an "unknown block" message, that is the tool working as designed — it refuses to guess. Tell me which platform and which block type was reported, and it can be handled properly in a later version.

**Correctness observations.** If a conversation is imported with messages missing, out of order, or attributed to the wrong speaker, that is a data fidelity bug and takes priority over everything else.

**Questions about the archive format.** The on-disk format is meant to outlive this program. If something about it is ambiguous or underspecified, saying so helps.

---

## What will be declined

**Anything that writes to the conversations.** The archive is read-only by design: no editing, no annotating, no tagging, no favourites, no ratings. This is not a missing feature; it is the shape of the program. Requests in this category will be declined without much discussion, and it is nothing personal.

**Vector search, plugin systems, framework rewrites.** Out of scope.

**New platforms, without an export to work against.** Adding another service is a contained adapter change — a translation module plus a detection case, without reshaping the core or the frontend. But it cannot be written blind, and it cannot be verified against a format nobody has seen. If you would like a platform supported, the useful thing is a description of that platform's export structure, not conversation data.

---

## How changes are verified

Every round of changes in this project ships with a machine-checked acceptance script that asserts the intended behaviour: version constants agree front and back, the export produces the expected counts at each granularity, the deduplication key behaves, the window reaches a ready state, and so on. Nothing is considered done because it looked right on screen.

**Those scripts are not distributed with this release.** They run against the author's real archive — real conversation counts, real attachments, real export folders — and are not part of the distribution; on a fresh clone they would fail immediately and meaninglessly. Shipping acceptance scripts that cannot run would misrepresent the project's test coverage rather than demonstrate it.

The development checkout includes a standard-library synthetic import test suite
under `tests/`, plus headless JavaScript checks for bilingual import reports. These
cover manifest handling, ZIP/JSON validation, provider detection, refusal before
writes, and import report behavior. They do not replace native GUI checks or private
real-export acceptance runs. See [tests/README.md](tests/README.md) for commands and scope.

---

## If you fork

A few things worth knowing before you change the code:

**The core is dependency-free on purpose.** `core.py` and `cli.py` use only the Python standard library. `pywebview` appears in the desktop shell and nowhere else. If you add a dependency to the core, you have changed what this program is.

**Platform dialects live in exactly one place.** Each service's quirks are handled inside its own `normalize_*` function. Everything downstream — merging, browsing, search, export — sees only the neutral schema. Adding a platform means adding one such function plus one detection case; if you find yourself special-casing a platform outside that seam, something has gone wrong.

**Detection order matters.** Several supported services share similarly-shaped export structures, distinguished by specific fields or layout markers. Reordering the checks will silently misclassify an entire batch.

**Never write to the input folder.** The unpacked official exports are the one thing in this system that cannot be regenerated. Everything else — the library, the Markdown, the attachments — can be rebuilt from them.

**Unknown data must stop the merge.** If the parser meets something it does not recognise, it must count it, report it, and write nothing. A partial import is worse than a failed one, because you will not notice it for months.

**The frontend has no build step.** Edit the files; reload the window. Please keep it that way.

---

## Reporting a security issue

Please do not open a public issue. See [SECURITY.md](SECURITY.md).
