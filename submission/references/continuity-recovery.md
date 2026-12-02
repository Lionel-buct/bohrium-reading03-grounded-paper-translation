# Continuity recovery for long translations

This Skill adapts the persistent-handoff model from
[Continuity v3.9.4](https://github.com/yourhoneypomelo-cell/Continuity), which is
MIT-licensed. Continuity is an authoring reference, not a runtime dependency and
not part of this submission.

The translation-specific layer has one goal: after an interruption, a new agent
must be able to identify the exact completed work, the current evidence, and the
next safe action without rereading the whole paper or trusting an old report.

## State files

`job-state.json` and `resume-brief.md` are written automatically by preparation,
initialization, batch planning, batch merge, progress reporting, quality checking,
and finalization.

`job-state.json` records:

- case ID, current phase, revision, and source identity;
- stable source fingerprint, declared and actual SHA-256, and unit-ID checks;
- required, completed, and pending units;
- current batch templates, complete responses, and merge-ready responses;
- quality and delivery report fingerprints;
- output-contract completeness;
- stale-evidence and source-drift flags;
- one next action with a stop condition.

`resume-brief.md` is the compact human/agent handoff. Read it first in a new
session, then read only the files listed under `Read first`.

## Resume protocol

1. Read `resume-brief.md`.
2. Run `continuity_state.py` if the file is absent or the state may have changed:
   ```bash
   python3 /skills/weekly-skill/scripts/continuity_state.py \
     --output-dir /app/output \
     --batch-dir /app/work/translation-batches
   ```
3. Address `stale_evidence` and `source_drift` before continuing translation.
4. Follow exactly one `next_action.command`; its `stop_condition` is the acceptance
   for that step.
5. After the step, update `translation-progress.json` and `job-state.json`.
6. Keep `result.json.status = partial` until all quality, contract, and delivery
   evidence is current.

A revision change is expected after every meaningful state transition. A revision
that does not change means the state itself did not change; it does not prove the
translation is complete.

## Source drift

The source identity includes the declared source SHA-256, the actual file SHA-256
when accessible, stable unit IDs, and source text per unit.

When any of these changes:

- the phase becomes `stale_source`;
- old translation evidence remains on disk but is not treated as current;
- `next_action` tells the agent to rerun preparation and migrate reviewed units by
  stable ID;
- `init_translation.py --force` is allowed only in a disposable workspace or after
  the migration decision is recorded.

Never silently reuse a translation whose source hash or unit identity changed.

## Evidence freshness

`translation-check.json` and `delivery-check.json` contain content fingerprints.
A report is current only when its translation fingerprint and source-block hash
match the files on disk. Delivery evidence must also match the current
`result.json` hash.

Editing any unit, status, basis, note, source extraction, or contract result
invalidates the reports that were produced before that edit. Rerun the affected
check rather than citing the old pass.

## Safe stop and partial delivery

At any stop point:

- keep every source unit and completed target text;
- do not rewrite a read-only batch source file;
- do not mark an incomplete unit as translated;
- preserve `job-state.json` and `resume-brief.md`;
- run `finalize_case.py --checkpoint` after the first successful merge;
- describe remaining units and the next command in `status_reason`.

A checkpoint is an honest resumable partial delivery. It is not a success claim and
must not be described as a completed translation.

## Relationship to Continuity

The adaptation borrows these principles:

- state files hold the current facts; logs and reports are evidence;
- a stop point names exact progress and the next action;
- source changes invalidate dependent evidence;
- a new session resumes from saved state instead of replaying the whole task;
- a checkpoint is only trusted after its hashes still match.

The competition submission does not copy the Continuity workspace, its task
manager, its chats, or its maintainer scripts. Only the small state model needed by
the translation runtime is implemented in `scripts/continuity_state.py`.
