# HealthChain - Claude Code Context

> Guides AI assistants and developers working on HealthChain. It sets coding standards, constraints and workflows that keep architecture and domain judgment in human hands.

## 0. Project Overview

HealthChain is an open-source Python library for live FHIR connectivity and validated FHIR tooling. It connects Python pipelines and applications to FHIR APIs, helps them produce coded, validated FHIR, and delivers results through REST, CDS Hooks, CDA, MCP and LangChain.

**Key problem**: Healthcare data applications are often tied to one site's schemas and connection logic, and structural and coding errors may surface only after FHIR reaches a downstream system. HealthChain provides a consistent FHIR boundary around user-owned logic.

**Target users**, in priority order:
- Research software and healthcare data teams building reusable tools, studies and data services
- Healthcare integration engineers across research organizations, hospitals, payers and health technology companies
- AI, agent and general Python developers building healthcare and personal health applications

Background: README.md and docs/index.md.

---

## 1. Golden Rules

| # | AI may | AI must not |
|---|--------|-------------|
| G-0 | Ask the developer when unsure about requirements or a project-specific decision. | Make changes or use tools without that context. |
| G-1 | Write code inside `healthchain/` or files the developer names. | Create or modify tests without explicit approval. |
| G-2 | For changes over 200 LOC or 3 files, propose a plan and wait for confirmation. | Refactor large modules without human guidance. |
| G-3 | Format and lint with `ruff` (configured in `pyproject.toml`). | Reformat code to any other style. |
| G-4 | Stay within the current task. Suggest a fresh session for unrelated work. | Carry work over from a prior prompt after "new task". |

---

## 2. Testing Discipline

Tests encode business requirements and human intent. AI may run tests, analyse failures, suggest fixes and suggest scenarios or coverage gaps. Writing new tests or changing test expectations needs explicit approval. Don't write test code during design.

---

## 3. Coding Standards

- **Python**: 3.10-3.13. Prefer sync for legacy EHR compatibility; use async (`AsyncFHIRGateway`) only when explicitly needed.
- **Environment**: Use `uv` for all development tasks: `uv run <command>`.
- **Extras**: Optional features ship as extras: `cda`, `mcp`, `langchain`, `sandbox`, `examples`. NumPy must stay <2.0.0 in `examples` (spaCy compatibility).
- **Dependency security**: Vulnerability fixes arrive via Dependabot security PRs; CI runs `pip-audit` advisory-only on PRs. Run `uv run pip-audit` locally for a full check.
- **Typing**: Explicit type hints everywhere, even for obvious types. Pydantic v2 models for external data.
- **Naming**: `snake_case` functions and variables, `PascalCase` classes, `SCREAMING_SNAKE` constants. File names have no underscores: `fhiradapter.py`, not `fhir_adapter.py`.
- **Errors**: Prefer specific exceptions over generic ones.
- **Docstrings**: Public APIs only.
- **Healthcare standards**: Follow HL7 FHIR and CDS Hooks specifications.
- **FHIR versions**: HealthChain uses R4B because `fhir.resources` does, and R4B is equivalent to R4 for HealthChain's purposes. Don't flag R4 vs R4B, including R4 spec links for R4B fixtures. The real exceptions change to the CodeableReference pattern and fail validation when an R4 server response is parsed with R4B models: `CarePlan`, `CareTeam`, `ServiceRequest`, `AllergyIntolerance` (handled in `elementhelpers.py`), `MedicationRequest`, `MedicationDispense` and `MedicationAdministration`. Fix one only when someone needs it from an R4 server. `fhir.resources` has no R4 package, so the options are a conversion layer or an upstream lenient-parsing mode.
- **Dependency upgrades**: deliberate, not automatic. Security patches immediately; bug fixes when a user hits the bug or CI fails; minor upgrades when a feature is needed; majors as their own task, never during feature work. A fresh install must never break, so prefer current versions over caps on old ones. Validation changes come from `fhir_core`, not `fhir.resources`: when upgrading it, run `tests/sandbox/test_mimic_loader.py` and `tests/sandbox/test_synthea_loader.py`.
- **Tests**: Separate test files matching source file patterns. Flat functions, not classes.

---

## 4. Core Modules

| Module | Purpose |
|--------|---------|
| `gateway/` | `HealthChainAPI` app; `FHIRGateway` and `AsyncFHIRGateway` for live FHIR APIs; CDS Hooks and SOAP/CDA (NoteReader) services; events |
| `fhir/` | R4B resource and bundle helpers, readers (`get_coded_entries`), validation (`validate_resource`, `load_bundle`) |
| `pipeline/` | `Pipeline` with `add_node` to compose steps over a `Document` |
| `io/` | `Document` container; `CdsFhirAdapter` and `CdaAdapter` |
| `interop/` | CDA ↔ FHIR conversion with Liquid templates and YAML configs (`cda` extra) |
| `tools/` | `FHIRToolkit`: FHIR tools for agents via `.as_mcp()` or `.as_langchain()` |
| `terminology/` | `TerminologyLookup` protocol and `LocalCodeLookup` demo catalog (RxNorm, LOINC, ICD-10-CM) |
| `models/` | CDS Hooks and CDA request and response models |
| `sandbox/` | `SandboxClient` for testing CDS Hooks and SOAP/CDA services; MIMIC-IV on FHIR and Synthea loaders; FHIR server seeding |
| `cli.py` | `healthchain` CLI: `new`, `serve`, `mcp`, `sandbox run`, `seed medplum`, `status`, `eject-templates` |

0.16.0 removed the prebuilt pipelines, model routing, `DataContainer` and the ML feature layer (mappers, `Dataset`, dataframe conversion). Their names raise an `ImportError` that points to the replacement.

---

## 5. Common Workflows

### AI Assistant Workflow

1. **Consult**: Read this file and the relevant code in `healthchain/`. Look things up rather than guess.
2. **Clarify**: Ask targeted questions about anything unclear. Don't assume business logic or domain requirements.
3. **Plan**: Start trivial tasks immediately. For non-trivial tasks (over 200 LOC or 3 files), present a plan and wait for confirmation.
   - **Before proposing new APIs or abstractions**, check what comparable Python and healthcare libraries do. HealthChain complements existing stacks (FastAPI, LangChain, HuggingFace, spaCy) rather than replacing them, so familiar idioms (context managers, decorators, method chaining) are the default. Bespoke APIs are justified only where the healthcare domain has no prior art, such as FHIR-specific concepts. Name the prior art in the proposal, e.g. "FastAPI does X, LangServe does Y, I'm proposing Z because...".
4. **Execute**: Make small, focused diffs that prefer existing abstractions. Run `uv run ruff check . --fix && uv run ruff format .`. If stuck, re-plan.
5. **Review**: Summarise files changed, design decisions and follow-ups. Check whether tests, docs, docstrings or cookbooks need updating.
6. **Session boundaries**: If a request is unrelated to the current context, suggest starting fresh.

### Committing Changes

When the developer is ready to commit:
1. Run the review checklist from step 5 and flag anything outstanding.
2. Check `git status` and `git diff`.
3. Group changes into logical commits, e.g. don't mix a feature with a test infra change. Suggest which files to stage for each.
4. Propose a [Conventional Commits](https://www.conventionalcommits.org/) message.
5. Let the developer review and run `git commit` themselves. AI never runs `git commit` or `git push`.

### Prioritising Issues

Rank bugs on FHIR paths (gateway, `load_bundle`, CDS prefetch, FHIR helpers) above CDA/interop bugs (CDA↔FHIR templates, `interop/filters.py`, `CdaAdapter`). CDA is much less common in practice. Still file CDA bugs.

### Release Notes

Two hand-written sections, `## Highlights` (a few lines) and `## Behaviour changes` (what users must act on after upgrading), plus an optional bold closing note such as Python support. Then GitHub's generated list. No Fixes, Dependencies or Security sections. Draft from the merged PRs' release-note lines. For a future removal, say "an upcoming release", never a dated version.

### Writing Cookbook Examples

Follow [CONTRIBUTING.md — Writing cookbooks](CONTRIBUTING.md#-writing-cookbooks). Reduce time-to-running above all else: pre-bake demo data, collapse advanced setup, and lead with the problem the cookbook solves.

### Adding FHIR Resource Utilities

Check `healthchain/fhir/` first. If nothing fits, ask "Create utility function for [ResourceType]?" before writing one. Build the minimum viable resource, take all variable data as parameters, and prefer generic utilities over specific ones.

---

**Last updated**: 2026-12-03
