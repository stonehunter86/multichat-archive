On first launch, MultiChat Archive asks you to pick a folder to use as your archive. Create a new empty folder for it.

If the app does not start (an error about a runtime component): go back to the downloaded .zip -> right-click -> Properties -> if an "Unblock" checkbox is shown, tick it -> OK -> unpack again. The app also tries to fix this itself and will ask you to reopen it; use these steps if that did not help.

Double-click MultiChatArchive.exe to start.

Keep the exe inside this folder — it depends on the files next to it (moving it out fails with "Failed to load Python DLL"). For a desktop shortcut: right-click the exe -> Send to -> Desktop (create shortcut).

Unpack this folder somewhere you can write to (Desktop or Documents are fine, C:\Program Files is not) — the app saves its settings next to the exe.

Requires the Microsoft Edge WebView2 Runtime (Windows 10/11 normally have it): https://developer.microsoft.com/en-us/microsoft-edge/webview2/

Full documentation: https://github.com/stonehunter86/multichat-archive

Development checkout: Claude manifests with missing ZIPs show a completion dialog.
Manual download is the default. Optional automatic download starts only when you
click its start button, downloads serially, and pauses on the first failure without
retrying. Existing complete backups and old conversation JSON import directly.

Development export layout: each export creates a fresh dated batch, grouped by
platform/month. Open that batch in Obsidian and sort files by name ascending;
each conversation is followed by its numbered attachment notes. Original files
live under _files; filename-only references clearly state that originals are missing.
File names omit fixed hashes; short collision numbers are added only when needed.
Internal attachments: library/attachments. Changed-only archive backups: library/backups.
Old library/md output and .bak files are retained. See README.md for restore steps.

Development accounts/projects/memory: select a local account before importing.
Memory appears above projects. Read project documents and memory, search their text,
and batch-organize conversation membership locally. Reimport using the same account.
Existing unmarked records are not automatically reassigned. Content remains read-only.
Account/material imports use archive schema v2; do not write that library with an old
executable. Restore the complete pre-upgrade backup before reverting. See ARCHIVE-V2.md.


T11 / 1.5.0 test build (2026-10-29): current import engine and data-only offline rules share diagnostics with actual imports. Settings > Import compatibility shows effective rule versions, signed package previews/restores and session-only anonymous reports. Optional names require local review and explicit confirmation before a separate appendix is saved. No automatic uploads or rule changes. Production signing is not ready; this edition uses built-in rules until owner-managed public keys are released. Existing archives keep schema 2. Historical 1.4.2 and standalone diagnostics are retained.

1.5.1 test build (2026-11-01): Settings > Diagnostics retains every completed report in the current vault, newest first. Failed imports automatically collect read-only structural evidence. Review and export one self-contained Markdown file to a chosen folder; no automatic uploads. Homepage progress and saved notices preserve the import error. Advanced maintenance is removed from this page; production rule signing remains unavailable. Schema 2 and historical packages are retained.

1.5.1 test build revision 1 (2026-11-02): An unreadable diagnostic history no longer blocks viewing and exporting a valid unsaved report. History and retention warnings remain visible; exporting a copy does not claim automatic retention succeeded.
