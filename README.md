# MultiChat Archive

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21754119.svg)](https://doi.org/10.5281/zenodo.21754119)

**Every conversation worth keeping**

A local archive for your AI conversations, with optional Claude export downloads.

MultiChat Archive takes the official export files from **Claude, DeepSeek, ChatGPT, Grok, and Gemini** and merges them into a single, provider-neutral archive that lives on your own disk. Browsing, searching, and local imports/exports work offline, without an app account or server. Only explicitly starting the optional Claude backup downloader makes outbound requests.

---

## Why

Your conversations with AI assistants are scattered across vendors, each with its own export format. Once exported, the files are hard to read, hard to search, and easy to lose.

This tool gives you one archive that you own: offline, provider-neutral, and yours to keep across platforms and across vendors.

---

## What it does

- **Merges** official exports from **Claude, DeepSeek, ChatGPT, Grok, and Gemini** into one archive, with local multi-account isolation and multi-vault switching
- **Deduplicates** across repeated exports, so you can drop in every backup you have ever taken
- **Browses and searches** the whole archive from a single window, with sidebar match counts and instant per-platform filter pills
- **Locates search matches** with bold highlights, a match counter and previous/next navigation in the selected conversation
- **Copies or exports single conversations** directly from the reader (**Copy Markdown** / **Export Markdown**), or exports the entire archive, a platform, year, or month
- **Search & Export** opens a cross-vault search dialog: rank by time or match count, select conversations across providers and accounts, open matches with keyword navigation, and export the selection together into one new folder
- **Externalizes and deduplicates attachments** under `library/attachments/` by content hash (zero inline base64 bloat in `library/data.json`); portable exports contain their own copies and clearly mark filename-only references whose originals are unavailable
- **Manages storage & history snapshots** inside Settings (compressed `.json.gz` archive history with configurable retention and protected upgrade restore points)

And, just as importantly, what it does *not* do — see [Design principles](#design-principles).

---

## Requirements

- Windows 10 or 11 with the WebView2 runtime (preinstalled on Windows 11)
- Python 3.10 or newer, plus [`pywebview`](https://pywebview.flowrl.com/) and `cryptography` (see [requirements.txt](requirements.txt))

When run from source, the archive engine itself (`v2/core.py`, `v2/cli.py`) uses only the Python standard library. `pywebview` powers the desktop window and `cryptography` verifies optional offline signed rule packages; the frontend has no framework and no build step. The prebuilt Windows binary additionally bundles the packaged runtime components listed in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

---

## Downloads

Prebuilt Windows packages are published on the [Releases page](https://github.com/stonehunter86/multichat-archive/releases).

**Before unpacking**: right-click the downloaded `.zip` → **Properties** → if an **Unblock** checkbox is shown, tick it → OK. Windows marks files downloaded from the internet; on some Windows versions that mark is copied to the extracted files and can prevent the app from starting. If the app does fail to start because of that mark, it removes the mark from the files in its own folder and asks you to start it again — only after a failed start, and only when the mark is actually present.

- Download `MultiChat-Archive-<version>-Win64.zip`, unpack it anywhere you can write to, and double-click `MultiChatArchive.exe`. No installer and no admin rights are required. User vault registration and UI preferences (`theme`, `fontsize`, `lang`) are stored under `%LOCALAPPDATA%\MultiChatArchive`; all conversation archives, attachments, and exports stay strictly inside the vault folder(s) you choose.
- Windows x64 only.
- Requires the Microsoft Edge WebView2 Runtime, which Windows 10 and 11 normally already have (it ships and updates with Edge). If your system lacks it, install it from [Microsoft's official page](https://developer.microsoft.com/en-us/microsoft-edge/webview2/).
- The executable depends on the files next to it. Moving `MultiChatArchive.exe` out of its folder fails with `Failed to load Python DLL`. To launch it from the desktop, create a shortcut instead (right-click the exe → Send to → Desktop).

---

## Verifying downloads

Each release zip is accompanied by a detached GPG signature (`.asc`) and a SHA-256 checksum file (`.DIGEST`).

Import the signing key (also stored in this repository as [public.key](public.key)):

```
curl -O https://raw.githubusercontent.com/stonehunter86/multichat-archive/main/public.key
gpg --import public.key
```

Verify the signature:

```
gpg --verify MultiChat-Archive-<version>-Win64.zip.asc MultiChat-Archive-<version>-Win64.zip
```

Check the SHA-256:

```
certutil -hashfile MultiChat-Archive-<version>-Win64.zip SHA256
```

Compare the output with the value in the `.DIGEST` file (or run `sha256sum -c` where available).

The key fingerprint is `43E462028A1972B9ED63D878C5CD4711AA76DAEB`. The same key signs the commits and tags of this repository, so you can cross-check the fingerprint against any commit shown as **Verified** on GitHub.

---

## SmartScreen and antivirus

Windows may show a SmartScreen warning the first time you run the app ("Windows protected your PC"). That is normal for a newly published executable with no download history. Click **More info** → **Run anyway**.

Antivirus tools sometimes flag PyInstaller-packaged Python applications through generic heuristics; this is a well-known false-positive pattern rather than something specific to this project. If you want to check what you downloaded, verify the GPG signature and the SHA-256 checksum as described above — that confirms the file is exactly what was published here.

---

## Getting started

There is no prebuilt installer. Unsigned executables are treated with suspicion — rightly so, for a tool that asks you to hand it your entire conversation history — which is why each release is published as a portable zip with a GPG detached signature and checksum you can verify yourself: see [Downloads](#downloads) and [Verifying downloads](#verifying-downloads). A PyInstaller spec is included under `v2/packaging/` if you would rather build your own.

```
git clone https://github.com/stonehunter86/multichat-archive
cd multichat-archive
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python v2\app.py
```

When run from source, the repository folder itself serves as the vault; the data folders described below are created next to the code and are covered by `.gitignore`, so your archive never ends up in a commit.

Then:

1. Request an official data export from each platform and place the unzipped folder inside or outside your vault (e.g. under `sources/<Platform>/<account>/`):
   - **ChatGPT**: On ChatGPT for web, open your profile menu → **Settings → Data controls → Export data → Export** → **Confirm export** (download link emailed, valid for 24 hours; Business/Enterprise workspaces cannot self-export).
   - **Claude**: On web or desktop (mobile apps cannot export), click your initials in the lower-left → **Settings → Privacy → Export data**; choose **All** for your first export (download link emailed, valid for 24 hours).
   - **DeepSeek**: On DeepSeek for web, open **System Settings → Data Management** and export all chat history; when ready, click **Download** directly (no email sent, link expires after 7 days).
   - **Gemini**: Open **Google Takeout** (`takeout.google.com`) → **Deselect all** → select **My Activity** → under **All activity data included**, keep only **Gemini Apps** → under **Multiple formats**, set Activity records to **JSON** → **Next step → Create export**; unzip the archive before importing.
   - **Grok**: On `grok.com`, open **Settings → Data Controls → Export Account Data** (redirects to your xAI account page) → under **Data**, download your account data (download link emailed).
2. Click **Import Files** (supports selecting multiple folders at once) or the `＋` button next to a platform in the sidebar. The tool detects the platform, lets you choose or create a local account, and merges it in.
3. Browse, search, copy/export single conversations from the reader, or use **Export Files** / **Search & Export** for batch Markdown output.

Repeat as often as you like — re-merging the same export changes nothing, and merging a newer export only adds what is new.

### Claude exports with a manifest and ZIP files

Keep the downloaded manifest JSON and all ZIPs listed in it together in one folder,
with their original filenames. Choose that folder with **Import Files**. No extraction
or manual JSON cleaning is required. Old conversation JSON and complete local
backups import directly. If a new Claude manifest is missing packages, a dialog
lets you select one manifest and a save folder. Manual download is selected by
default: copy the links into your browser, save the ZIPs using their original
filenames, then click **Refresh status**. Once every file is ready, click **Start import**. Links are shown as text, never opened
or tested automatically.

You can explicitly select **Automatic download** and click **Start automatic
download**. Packages download one at a time; valid existing ZIPs are reused. The
first failure pauses the queue without retrying. Completed files and partial
`.part` files are retained, and the dialog returns to manual completion. One-use
links may no longer work after an interrupted request; in that case request a new
official export. The app does not reuse browser cookies or log in for you.

The default save folder is the manifest's folder. Changing it copies the manifest
and any valid existing packages, leaving originals unchanged. A layout such as
`sources/Claude/<batch>/` is suggested, not required. A complete automatic download
is checked and waits for **Start import**; the separate refresh action never writes
to the archive. The top-right close button preserves files for a later import.
Download attempt records under `library/download-state/` prevent the app from
automatically retrying attempted files after restarting or changing save folders.
These records contain fingerprints and filenames, not download URLs.

The importer recognizes the `data_files` manifest layout and checks that every
declared package is present before reading all declared conversation shards in
memory. Non-conversation packages (such as projects, memories, feedback, and account
metadata) stay in your backup folder and are not imported as conversations. The
report lists the folder, conversation files, skipped entries, and manifest status.
It also counts discarded `injected_prompt_block` metadata separately; other unknown
content types still stop the entire merge before any archive writes.

Without a manifest, one conversation layout is allowed per folder: a single
`conversations.json`, numbered JSON shards, or numbered ZIP shards. Mixed layouts
are rejected rather than guessed. A present but malformed/unsupported manifest,
missing declared file, corrupt ZIP, or invalid conversation structure
stops the archive merge. The desktop dialog can help complete supported new Claude
manifests first; the legacy CLI only imports local files. If the selected folder itself contains a backup, it takes
priority over subfolders such as `cleaned/`.

---

## Data layout

**Vault compatibility.** Once version 1.5 or later has written to a vault, do not open that vault in 1.3.x. Saving it in 1.3.x can overwrite the archive in the older format and remove the account and project catalog.

A **vault** is an ordinary folder:

```
MultiChatVault/
├── sources/          your official exports (existing source files stay unchanged)
├── library/
│   ├── data.json     the archive itself
│   ├── attachments/ stable internal generated attachments
│   ├── backups/     previous archive contents, created only on changes
│   └── download-state/  optional downloader attempt records (no URLs)
├── exports/
│   └── 2026-10-17-001/   independent export snapshot
│       ├── README.md
│       └── Claude/2026-10/
│           ├── 2026-10-16-title-00-对话.md
│           ├── 2026-10-16-title-01-附件-report.py.md
│           └── _files/附件-2026-10-16-title-01-report.py
└── CHANGELOG.md      merge history
```

`library/data.json` is the single source of truth. All export scopes use the same platform/month layout, grouped by the conversation's creation date in UTC. Missing or invalid creation dates use `unknown`. Each export creates a new batch under the selected folder (selecting the vault root uses its `exports/` folder); existing snapshots and your edits are kept.

Open a batch as an Obsidian vault, or copy it into an existing vault. Choose **file name, ascending** in the file explorer: the conversation's `00` note is followed by its numbered attachment notes. Every attachment note links back to the conversation; actual attachment files start with `附件-` under the month's `_files/`. Standard relative Markdown links survive moving the whole batch. Script and other unsupported formats still have readable attachment notes. Filename-only uploaded attachments explicitly state that the original is missing; the program does not manufacture empty originals.

File names normally contain the date and conversation title, without a fixed hash. If names collide within a platform/month folder, a short `重名01`, `重名02` suffix distinguishes them. This also handles case differences, forbidden-character removal and title truncation. Numbering is deterministic for the selected conversation set; full conversation identities remain in the archive and note metadata. Every linked file in a conversation uses the same chosen prefix.

Exporting does not change `data.json`, internal attachment mappings, or source files. Known ChatGPT citation/writing wrappers are cleaned conservatively in exported text, while code fences, inline code, unknown wrappers and archived text remain intact. Legacy `library/md/` is retained, and the app can still read its `attachments/` directory. No old Markdown, unknown folders, or legacy `.bak` files are automatically moved or deleted.

`library/data.json` is stored as compact schema 2 JSON (with zero embedded `data_b64` binary blobs). Binary attachments from Grok, Claude, and Gemini are stored once under `library/attachments/` by content hash so identical files deduplicate across conversations. Legacy v0/v1 vaults and 1.6.x schema 3 vaults open read-only without disk writes, and migrate losslessly to compact schema 2 on the next save after preserving a protected pre-upgrade `.json.gz` backup.

Archive writes replace `library/data.json` atomically after flushing the new file. Changed saves first store the previous bytes as a compressed content-addressed snapshot under `library/backups/data-<SHA256>.json.gz` (new vaults retain the 5 most recent ordinary snapshots plus protected upgrade points; pure account-label renames skip redundant full-archive snapshots). Identical previous contents share one backup; unchanged imports create none. You can inspect, pin, prune, or restore snapshots into a brand-new vault from **Settings → Storage**. Preserve `library/attachments/` alongside `library/data.json`.

Existing source files are never modified or deleted. Explicit backup acquisition
may add a copied manifest and missing packages to the save folder you choose.

---

## How it works

Search filters the conversation list. Open a result to highlight its matching title or text and scroll to the first occurrence. Use the Previous/Next buttons, or Enter/Shift+Enter while the search box is focused. The counter reports logical occurrences in the selected conversation, including text split by Markdown emphasis or links. Matching thinking sections open automatically; a summary is shown if it is the only readable match. Clearing the query removes highlights and restores sections opened by search. If only the original Markdown syntax matches, the UI explains why there is no visible occurrence. Highlighting changes only the displayed DOM, never archived text or exported Markdown.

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

**Deduplication.** Legacy unmarked conversations use `(source, uuid)`; conversations assigned to a local account use `(source, account_id, uuid)`. Reimports must select the same account. The newer `updated_at` wins; changing an account label does not change identity.

**Unknown data stops the merge.** If the tool encounters a block type it does not recognise, it counts them, reports them, and writes nothing at all. A partial or guessed import would quietly corrupt the archive, and a corrupted archive is worse than no archive.

**Backups.** Changed saves preserve the exact previous bytes in content-addressed backups before atomic replacement. Unchanged imports create no backup. Backups remain until explicitly removed.

---

## Design principles

**Archived content is read-only.** Conversation, project-document and memory text cannot be edited. Local account labels and conversation-to-project memberships can be organized without changing provider exports or online accounts.

**Offline by default.** No telemetry, update checks, CDN, remote fonts, or listening ports. The UI loads over `file://`. Only an explicit **Start automatic download** action requests Claude export packages, serially and without automatic retries. Manual download remains the default. See [SECURITY.md](SECURITY.md).

**Minimal dependencies.** When run from source, the engine is standard library only, the frontend has no framework and no build step, and the one bundled third-party file is `marked.js`, vendored locally for Markdown rendering. The prebuilt Windows binary necessarily carries more — PyInstaller packs the Python runtime and `pywebview`'s dependencies into the release zip; the full inventory is in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

**Your data outlives this program.** The archive is plain JSON in a documented, provider-neutral format — the Munitas schema, specified in [SPEC.md](SPEC.md) — and exports to plain Markdown. If this program disappears tomorrow, your archive is still readable by anything, and the format is documented well enough to be reimplemented from scratch.

---

## Known limitations

- **Windows only.** The engine is portable, but the desktop shell is built on WebView2.
- **Project membership is not guessed.** Project descriptions, instructions, knowledge-document text and project memories can be read. The supplied Claude backup has no explicit conversation-to-project relationship; use the local batch assignment controls. Global memory is shown only when explicitly supplied, and reflections are not treated as global memory.
- **Only the current version of each message is kept.** Provider exports often contain earlier versions of messages that were edited or regenerated. The archive keeps the single conversation thread that was current at export time; the discarded branches are not recoverable from the archive afterwards.
- **Five platforms supported.** Claude, DeepSeek, ChatGPT, Grok, and Gemini (Google Takeout Activity JSON). Adding another platform is a contained adapter change, provided a real export structure is available to verify against.
- **Synthetic import tests are available in the development checkout.** They cover local imports and validation, not native desktop operation or every provider export variant. See [tests/README.md](tests/README.md).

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

**Version 1.7.4**.

Key additions since the published 1.3.1 release:
- **Five-platform support**: Claude (including manifest + ZIP shards, optional serial downloader, newer `Write` document attachments with re-import enrichment, and `SendUserFile`/`present_files` delivery filenames), DeepSeek, ChatGPT (including `export_manifest.json` shards), Grok (with recovered media links & search citations), and Gemini (Google Takeout Activity HTML→Markdown conversion, safe attachment matching, and multi-ID pending associations).
- **Compact schema 2 & externalized attachments (1.7.0–1.7.4)**: All binary attachments live under `library/attachments/` by content hash (deduplicated across conversations, zero inline `data_b64` in `library/data.json`); incremental imports skip re-reading existing externalized attachments and degrade gracefully if an individual attachment is missing or corrupted; Gemini merges directly into clean schema 2 without `provider_data` raw HTML bloat; legacy 1.6.x schema 3 vaults migrate losslessly on save with a protected pre-upgrade `.json.gz` snapshot.
- **Multi-vault launcher & storage management**: Register, switch, rename, and move vaults from the bottom-left vault switcher; inspect disk usage, manage compressed `.json.gz` history retention (default 5 ordinary + protected upgrade points), and restore snapshots into independent new vaults (copying available referenced attachments and materializing embedded created files).
- **Refined reading, search, security, diagnostics & settings UX (1.7.0–1.7.4)**: Sidebar search hit counts and per-platform filter pills; **Search & Export** cross-vault dialog; single-conversation **Copy Markdown** and **Export Markdown** in the reader; consolidated **General** settings (5 tabs total); streamlined About and vault-picker screens; non-disruptive sidebar account tab switching; empty new vaults with clean blank sidebar; cross-platform newly-saved attachment counts in import reports; Markdown link protocol allowlist, executable attachment launch guard, and 256 MB ZIP/JSON read limit; monthly read-only operation logs and compact, privacy-audited offline import diagnostic reports (with native tool schema clues, MCP tool anonymization, safe file extensions, and full backward compatibility with earlier report formats).

See [ARCHIVE-V2.md](ARCHIVE-V2.md) for catalog and export scope details, and [tests/README.md](tests/README.md) for the offline synthetic test suite.
