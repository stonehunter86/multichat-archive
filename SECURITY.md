# Security

MultiChat Archive is a fully local, offline desktop application. This document describes what that means concretely, and how to report a problem.

---

## Supported versions

| Version | Supported |
|---|---|
| 1.1.x | Yes |
| < 1.1 | No |

---

## Reporting a vulnerability

Please **do not** open a public issue for a security problem.

Email: `stonehunter86@gmail.com`

Please include what you found, how to reproduce it, and what you think the impact is. **Do not include any of your own conversation data** — a synthetic reproduction is always sufficient and always preferred.

You can expect an acknowledgement within a few days. This is a single-maintainer personal project, handled on a best-effort basis — please allow reasonable time before disclosing publicly.

---

## Design

The security properties of this program come mostly from what it does not do.

**No network access.** The application makes no outbound connections of any kind: no telemetry, no analytics, no update checks, no crash reporting, no remote fonts, no CDN. The Markdown renderer is vendored locally rather than loaded from a CDN, and all icons are inline SVG rather than an icon library.

**No listening ports.** The user interface is loaded over `file://`. No local HTTP server is started, so nothing on your machine or your network can reach the application.

**No accounts, no cloud, no sync.** There is nothing to sign in to and nowhere for your data to go. Your archive is a folder on your disk.

**Minimal dependency surface.** The archive engine uses only the Python standard library. The desktop shell adds `pywebview`. The frontend has no framework and no build step, which means no transitive package tree and no build-time code execution.

---

## How your data is handled

**The input folder is never written to.** Your unpacked official exports are treated as read-only. The tool reads them and never modifies, moves, or deletes anything inside.

**The library is rotated before every write.** The previous three versions of the archive file are retained, so an interrupted or faulty write does not destroy your data.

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
