# AI agent instructions — Song Studio
**Active product:** Songwriter Engine, the renamed successor of Triple7 Song Studio. Canonical hosted application: `apps/song-studio-hosted/`, branch `hosted-song-studio`. Historical desktop/video workflows are not current authority.
**Source of authority:** current owner-approved Songwriter Engine scope in `docs/ai-scrum/START_HERE.md`, current product requirements, sprint evidence, and tested code. Maintain one project-owned product, no permanent dependencies on other projects' local files. Reuse existing infrastructure and preserve history. No public launch, paid provider use or destructive retirement without scoped approval.
Provider API requests require explicit authorization and correct credential/cost gating. Preserve project-file compatibility, secure credential handling, and user-controlled FFmpeg exports.
Run applicable unit and smoke tests. Document untested claims, remaining preview/output drift, installer/updater-signing limitations, and actual evidence. No secret keys, real customer media or private recordings in Git.

## Customer copy gate
All user-visible copy changes must follow docs/copywriting-workflow.md and pass applicable public copy regression tests before release. Live acceptance is distinct from local testing.
