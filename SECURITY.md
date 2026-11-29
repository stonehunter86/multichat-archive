# Security

MultiChat Archive stores your archive locally. Browsing, search, local imports and
exports work offline. It also includes an optional, explicitly started
Claude backup downloader; this document distinguishes that action from local use.

---

## Supported versions

| Version | Supported |
|---|---|
| 1.7.x | Yes |
| 1.3.x | Security fixes via upgrade to 1.7.x |
| < 1.3 | No |

---

## Reporting a vulnerability

Please **do not** open a public issue for a security problem.

Email: `stonehunter86@gmail.com`

Please include what you found, how to reproduce it, and what you think the impact is. **Do not include any of your own conversation data** — a synthetic reproduction is always sufficient and always preferred.

You can expect an acknowledgement within a few days. This is a single-maintainer personal project, handled on a best-effort basis — please allow reasonable time before disclosing publicly.

---

## Design

The security properties of this program come mostly from what it does not do.

**No background network access.** No telemetry, analytics, update checks, crash
reporting, remote fonts or CDN. Download-manifest discovery, link display and local
file checks make no network requests. Manual download is the default. Only clicking
**Start automatic download** requests missing packages, one at a time. HTTPS and
redirect destinations are restricted; the current downloader accepts Claude,
Anthropic, Amazon AWS and CloudFront hosts. It does not access browser cookies or
sign in on your behalf. Authentication or network failures return to manual completion.

**One-use links are not probed or automatically retried.** An attempt is recorded
before its GET. The first failure stops the queue. Attempt records persist under
`library/download-state/`, including across target-folder changes, and contain
only batch fingerprints and filenames. Signed URLs appear only in the local
manifest and the user-requested link display/copy flow; downloader errors use fixed
codes instead of raw network exception text. A consumed or expired link may require
a new official export. This does not promise that a service will accept any request.

**No listening ports.** The user interface is loaded over `file://`. No local HTTP server is started, so nothing on your machine or your network can reach the application.

**Local account labels and user-level registry, no platform login or sync.** Account records distinguish imported backups locally. They contain generated IDs and editable labels, not login credentials. User vault registration and UI preferences (`theme`, `fontsize`, `lang`) are stored under `%LOCALAPPDATA%\MultiChatArchive` without conversation content; your archive itself stays in the vault folder(s) you choose.

**Minimal dependency surface.** The archive engine (`core.py`, `cli.py`) uses only the Python standard library. The desktop shell adds `pywebview`, and optional offline rule-package signature verification uses `cryptography` (Ed25519). The frontend has no framework and no build step, which means no transitive JS package tree and no build-time code execution.

---

## How your data is handled

**Existing source files remain unchanged.** Local imports read exports without
modifying them. Explicit backup acquisition may add missing packages or a copied
manifest to the chosen save folder. A download uses an exclusive `.part` file and
publishes it without overwriting an existing file after ZIP validation. Changing
save folders leaves originals intact. Partial files are not treated as completed ZIPs.

**Changed writes preserve previous bytes.** The prior archive is saved to a compressed, content-addressed `.json.gz` backup before atomic replacement (with configurable retention and protected upgrade restore points). Unchanged saves create no backup; failed commits retain the old cache and archive. Binary attachments are externalized under `library/attachments/` by content hash and never follow symlinks or junctions; restoring a history snapshot copies available referenced attachments from the source vault and materializes embedded created files into the new vault.

**Project and memory content is read-only.** Only local labels and memberships are editable. Provider creator/account metadata, login histories and reflections are not copied into material records. Raw HTML is escaped and embedded Markdown images in material views render as text without network fetches. External links require explicit activation under the existing link policy.

**Unrecognised data stops the merge.** If the parser encounters a structure it does not recognise, it counts the occurrences, reports them, and writes nothing at all. It will not guess, and it will not import a partial result.

**Attachment access is path-checked.** Attachments are opened through a resolver that rejects paths escaping the archive directory.

**Links open externally, and only some of them.** Links inside conversations are handed to your system browser rather than rendered in the application window, and only `http` and `https` schemes are permitted.

---

## What this program does not protect against

Being clear about the boundaries:

- **Your archive is not encrypted.** It is plain JSON and plain Markdown on your disk, readable by anyone with access to that disk or to your backups. If your conversations are sensitive, protect them with full-disk encryption or an encrypted volume.
- **Your archive is only as private as the folder you choose.** Placing a vault inside a cloud-synced folder will sync your conversations to that cloud service. That may be exactly what you want; it should be a choice rather than an accident.
- **Local processes are not an adversary this program defends against.** Anything running as your user can read the archive.
- **Exported Markdown is plain text.** It carries no protection whatsoever once it leaves the vault.
