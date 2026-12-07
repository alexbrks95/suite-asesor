# ADR 0003 — Audit log: keep the evidence, not the answers

- **Status**: accepted
- **Date**: 2026-12-07
- **Affected modules**: suitability (`asesor_core/suitability/audit.py`)

## Context

Two obligations pull in opposite directions:

- **MiFID II requires records.** Directive 2014/65/EU, art. 16(6), requires investment firms to keep records of all services, activities and transactions. The assessment of suitability is in the minimum list of records of Delegated Regulation (EU) 2017/565, Annex I. Article 72(1) of that Regulation requires them to be kept so that corrections and the content before them can be ascertained (b) and so that they cannot otherwise be manipulated or altered (c).
- **The GDPR limits what is kept.** Data minimisation and storage limitation apply, and data subjects have a right to erasure (Regulation (EU) 2016/679, art. 17). Erasure does not apply where processing is necessary to comply with a legal obligation (art. 17(3)(b)), but that exception only covers what the obligation actually requires.

The tool also has to show that a recorded assessment has not been altered afterwards, which a plain log file cannot prove.

## Decision

1. **The log stores the result, not the answers.** Each entry holds the timestamp, the questionnaire version, the client's pseudonym (UUID), the resulting risk profile, the status and the ids of any inconsistencies. The answers are replaced by an **HMAC-SHA256** over `{client_id, questionnaire_version, choices}`. With the key, a set of answers kept elsewhere can be proved to be exactly the one assessed (`verify_answers`). Without it, the log reveals nothing more about them.
2. **The chain is keyed.** Each entry's `hash` is an HMAC-SHA256 of the canonical JSON of the entry without `hash`, and `prev_hash` links it to the previous entry. Someone who edits the file without the key cannot recompute valid hashes. The key comes from `AUDIT_HMAC_KEY` (`.env` or deployment secrets, never the repository). Two subkeys are derived from it, one for the answers and one for the chain, so a value computed for one purpose is never valid for the other.
3. **Canonical JSON** (sorted keys, fixed separators, UTF-8, no NaN) is used for everything that is hashed. Verification hashes each line exactly as written, so later changes to the models cannot break the verification of old entries.
4. **An anchor** (a separate file with the number and hash of the last entry) is updated on every write. Without it, deleting the last lines would leave a shorter chain that is still valid. Writing is refused if the log and the anchor disagree.
5. `verify_chain` reports every problem with the entry number and line: modified, missing, out of order, duplicated, broken link, truncated, missing or mismatched anchor.

## Why an unkeyed hash would not pseudonymise

The answers come from a closed questionnaire. The current version allows about 4.9 × 10¹⁰ combinations, and the profile stored next to the hash narrows them down a great deal. Hardware can compute billions of SHA-256 hashes per second, so trying them all takes minutes: a plain hash of the answers is effectively the answers in clear. An HMAC with a secret key cannot be reversed this way unless the key leaks.

Even so, the log is still **pseudonymised personal data**, not anonymous data: with the additional information (the key, the client register) it can be attributed to a person (art. 4(5) and recital 26 GDPR). It must be protected as personal data.

## Alternatives considered

- **Storing the answers in the log**: simplest, but it keeps more personal data than needed, and erasing them later would break the chain.
- **Plain SHA-256 chain without a key**: it detects accidental damage, but anyone with write access can edit an entry and recompute every hash after it, including the anchor.
- **Digital signatures (Ed25519) or external timestamping (RFC 3161)**: stronger, because whoever verifies does not need the secret. They add key management and an external dependency that the demo does not need. They are the natural next step for production.
- **A database with append-only permissions**: depends on the database administrator. A keyed chain also detects changes made by someone with full access to the file.

## Consequences and evolution

- **Losing or rotating the key** makes the old entries unverifiable. A production design would version the key (a `key_id` in each entry) and keep retired keys in a vault.
- **The anchor only helps if it is stored elsewhere.** Someone who can rewrite both the log and the anchor, and who holds the key, can rewrite history. In production the anchor would be published to write-once storage (WORM) or timestamped by a third party.
- **Erasure requests.** The answers would live in a separate store, each client's record encrypted with its own key. Erasing that key (*crypto-shredding*) makes the answers unrecoverable while the chain and the result required by MiFID II stay intact and verifiable. To erase the result itself once the retention period ends, the chain would have to cover a hash of the result instead of the result, so that it could be deleted without breaking verification.
- **Retention period in Spain.** Records of all services, activities and transactions are kept for **five years from the moment they are generated**, and for up to seven years when the CNMV requests it (Ley 6/2023, art. 177(3); Real Decreto 813/2023, art. 90(8), which states the starting point). The records of the client agreement follow a different rule: at least for the duration of the relationship with the client (Delegated Regulation (EU) 2017/565, art. 73). A production design would therefore compute the end of retention per entry from its `timestamp`, not from the end of the relationship. Anti-money-laundering rules have their own retention periods, counted from the end of the business relationship; they are out of scope for this log.
- **One writer at a time.** The demo does not lock the file; concurrent writers would need a lock or a database sequence.
