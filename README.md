# MultiChat Archive

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21754119.svg)](https://doi.org/10.5281/zenodo.21754119)

**Every conversation worth keeping**

A local, offline archive for your AI conversations.

MultiChat Archive takes the official export files from Claude, DeepSeek, and ChatGPT and merges them into a single, provider-neutral archive that lives on your own disk. You can browse, search, and export everything from one place — with no account, no server, and no network connection of any kind.

---

## Why

Your conversations with AI assistants are scattered across vendors, each with its own export format. Once exported, the files are hard to read, hard to search, and easy to lose.

This tool gives you one archive that you own: offline, provider-neutral, and yours to keep across platforms and across vendors.

---

## What it does

- **Merges** official exports from Claude, DeepSeek, and ChatGPT into one archive
- **Deduplicates** across repeated exports, so you can drop in every backup you have ever taken
- **Browses and searches** the whole archive from a single window
- **Exports** to Markdown — the entire archive, or a single platform, year, or month
- **Keeps attachments** extracted from the original exports, stored under `library/md/attachments/` and linked from the exported Markdown

And, just as importantly, what it does *not* do — see [Design principles](#design-principles).

---

## Requirements

- Windows 10 or 11 with the WebView2 runtime (preinstalled on Windows 11)
- Python 3.10 or newer, plus [`pywebview`](https://pywebview.flowrl.com/)

The archive engine itself (`v2/core.py`, `v2/cli.py`) uses only the Python standard library. `pywebview` is required for the desktop window; the frontend has no framework and no build step.

---

## Getting started

There is no prebuilt installer. An unsigned Windows executable triggers SmartScreen and antivirus warnings, which is the wrong first impression for a tool that asks you to hand it your entire conversation history — so this release ships as source. A PyInstaller spec is included under `v2/` if you would rather build your own.

```
git clone https://github.com/stonehunter86/multichat-archive
cd multichat-archive
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python v2\app.py
```

When run from source, the repository folder itself serves as the vault; the data folders described below are created next to the code and are covered by `.gitignore`, so your archive never ends up in a commit.

Then:

1. Request an official data export from Claude, DeepSeek, or ChatGPT, and unpack it into a subfolder of `sources/` inside your vault.
2. Click **Import Files**. The tool detects which platform each folder came from and merges it in.
3. Browse, search, and use **Export Files** when you want Markdown.

Repeat as often as you like — re-merging the same export changes nothing, and merging a newer export only adds what is new.

---

## Data layout

A **vault** is an ordinary folder:

```
MultiChatVault/
├── sources/          your unpacked official exports (read-only to this tool)
├── library/
│   ├── data.json     the archive itself
│   └── md/           exported Markdown and attachments (regenerated on demand)
└── CHANGELOG.md      merge history
```

`library/data.json` is the single source of truth. Everything under `library/md/` is a derived artifact: it is regenerated from `data.json` on every export, so edits made there will be silently overwritten.

Your `sources/` folder is never written to.

---

## How it works

**Platform detection.** Each export folder is identified by the shape of its data rather than by its filename, so renamed or reorganised folders still work.

**The Munitas schema.** Every platform's dialect is translated once, at the edge, into a single provider-neutral structure: the **Munitas schema** (from Latin *munire* — to fortify, safeguard, protect). Everything downstream — merging, browsing, search, export — sees only that structure. The format is specified independently of this program in [SPEC.md](SPEC.md); the outline below is informative, the specification is normative. A conversation looks like this:

```json
{
  "uuid": "...",
  "name": "...",
  "summary": "...",
  "created_at": "2026-01-01T00:00:00Z",
  "updated_at": "2026-01-01T00:00:00Z",
  "source": "claude",
  "messages": [
    {
      "sender": "human",
      "created_at": "2026-01-01T00:00:00Z",
      "blocks": [ { "t": "text", "text": "..." } ],
      "atts": ["filename.pdf"]
    }
  ]
}
```

**Time handling.** Timestamps are stored as UTC (ISO 8601, `Z`-suffixed). Dates on screen follow your system time zone; anything written to disk — Markdown file names, export folder names, year/month grouping — stays in UTC, so a conversation created near midnight can appear under the neighbouring day or month in an export folder. That is a deliberate trade-off: what you see adapts to where you are, what lands on disk is stable everywhere. Dates are always shown as `YYYY-MM-DD`, never in locale formats.

**Deduplication.** Conversations are keyed on the pair `(source, uuid)`. The same conversation exported twice merges into one entry; when the two copies differ, the one with the newer `updated_at` wins. Identity is scoped per platform, so two vendors can never collide.

**Unknown data stops the merge.** If the tool encounters a block type it does not recognise, it counts them, reports them, and writes nothing at all. A partial or guessed import would quietly corrupt the archive, and a corrupted archive is worse than no archive.

**Backups.** The library file is rotated before every write, keeping the last three versions.

---

## Design principles

**The archive is read-only.** This tool never modifies the content of a conversation. There is no editing, no annotating, no tagging, no rating, no starring. Data flows in one direction: official export → normalise → read and export. Everything else is a different kind of program.

**No network, ever.** No telemetry, no update checks, no CDN, no remote fonts, no open ports. The UI is loaded over `file://` with no local HTTP server. Icons are inline SVG rather than an icon library. See [SECURITY.md](SECURITY.md).

**Minimal dependencies.** The engine is standard library only. The frontend has no framework and no build step. The one bundled third-party file is `marked.js`, vendored locally for Markdown rendering.

**Your data outlives this program.** The archive is plain JSON in a documented, provider-neutral format — the Munitas schema, specified in [SPEC.md](SPEC.md) — and exports to plain Markdown. If this program disappears tomorrow, your archive is still readable by anything, and the format is documented well enough to be reimplemented from scratch.

---

## Known limitations

- **Windows only.** The engine is portable, but the desktop shell is built on WebView2.
- **Projects are not reconstructed.** The official exports contain project descriptions but do not record which conversation belongs to which project, so that relationship cannot be recovered from the export alone. Conversations that were organised into Claude Projects appear in the archive alongside everything else.
- **Only the current version of each message is kept.** Provider exports often contain earlier versions of messages that were edited or regenerated. The archive keeps the single conversation thread that was current at export time; the discarded branches are not recoverable from the archive afterwards.
- **Only three platforms.** Claude, DeepSeek, and ChatGPT. Adding a fourth is a contained change — one translation function — but it needs a real export to work against.
- **No test suite ships with this release.** See [CONTRIBUTING.md](CONTRIBUTING.md) for why, and for how changes are verified.

---

## Development

`cli.py` is a legacy developer entry point; the GUI is the supported interface. The frontend has no build step: edit the files under `v2/web/`, reload the window.

---

## License

The software is licensed **GPL-3.0-or-later**. See [LICENSE](LICENSE) for the full text.

The **Munitas specification** ([SPEC.md](SPEC.md)) is licensed **CC BY 4.0**, separately from the software. You are free to implement the schema in any language, for any purpose, with no obligation to this codebase.

Third-party components and their licenses are listed in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

### Names

The names **MultiChat Archive** and **Munitas** are **not** licensed under either the GPL or CC BY 4.0. Those licenses grant rights to the software and to the text of the specification; neither grants rights to a name.

You are free to use, modify, and redistribute this software under the terms of the GPL, including for commercial purposes; please do so under a different name.

You are equally free to implement the Munitas schema independently — the specification exists precisely to make that possible. The name is reserved so that "Munitas" continues to identify the specification published here, and so that a claim of Munitas compatibility remains a claim about a fixed, citable document.

This follows the same convention used by Pandoc and CommonMark, and exists so that the names continue to identify one specific thing.

---

## Citation

If you use this software in academic work, please cite it. Machine-readable metadata is in [CITATION.cff](CITATION.cff).

> Han, H. (2026). *MultiChat Archive*. Zenodo. https://doi.org/10.5281/zenodo.21754119

That is the concept DOI: it always resolves to the latest version. To cite release 1.1.0 specifically, use https://doi.org/10.5281/zenodo.21754120.

The Munitas specification is archived separately and is independently citable:

> Han, H. (2026). *The Munitas Schema* (Version 1). Zenodo. https://doi.org/10.5281/zenodo.21755721

---

## Status

Version 1.2.0. The feature set is closed; future releases are corrections and refinements.
