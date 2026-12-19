# sample-knowledge-base Specification

## Purpose

The repository ships a self-authored sample manual that anyone can upload to build the knowledge base, keeps that data isolated from production through a configurable Pinecone index name whose default is a demo index, and grounds the evaluation dataset in the sample manual.

## Requirements

### Requirement: Bundled sample manual

The repository SHALL include a self-authored sample manual at `examples/carbonm_sample_manual.xlsx` with columns `question` and `answer`, containing at least 50 rows that cover account and login, inventory boundaries and multi-site management, emission sources and emission factors, data entries and review, and reports and inventories. The file SHALL be parseable by the existing XLSX extractor so that uploading it through the document management page produces one knowledge-base entry per row.

#### Scenario: Sample manual parses into Q&A rows

- **WHEN** `extract_from_xlsx` is called on `examples/carbonm_sample_manual.xlsx`
- **THEN** it returns at least 50 entries, each with a non-empty `question` and `answer`
- **AND** no `question` or `answer` retains the `問：` or `答：` prefix

##### Example: row prefix handling

- **GIVEN** a row with question `1. 問：如何新增廠區？` and answer `答：進入「組織設定」頁面後點選「新增廠區」。`
- **WHEN** the row is extracted
- **THEN** the entry is `{"question": "如何新增廠區？", "answer": "進入「組織設定」頁面後點選「新增廠區」。"}`

---
### Requirement: Configurable Pinecone index name

The system SHALL read the Pinecone index name from the `PINECONE_INDEX_NAME` environment variable and SHALL fall back to `rag-demo-qa-index` when the variable is unset or empty. The chat retrieval path, the manual sync job, and the duplicate-removal scripts SHALL use the same resolved name, and the scripts SHALL load `.env` before resolving it. The production deployment SHALL set `PINECONE_INDEX_NAME` to `carbon-assistant-sample-index`, `DATA_SOURCE_DIR` to `/mnt/data/sample/uploaded_files` and `BM25_INDEX_DIR` to `/mnt/data/sample/models` explicitly on both the web service and the sync job from shared values.

#### Scenario: Default index name

- **WHEN** `PINECONE_INDEX_NAME` is not set
- **THEN** the configured index name is `rag-demo-qa-index`

#### Scenario: Overridden index name

- **WHEN** `PINECONE_INDEX_NAME` is set to `my-index`
- **THEN** the configured index name is `my-index`

#### Scenario: Empty value falls back

- **WHEN** `PINECONE_INDEX_NAME` is set to an empty string
- **THEN** the configured index name is `rag-demo-qa-index`

#### Scenario: Sync writes only to the configured index

- **WHEN** `sync_vector_store` runs with the configured index name `rag-demo-qa-index`
- **THEN** every Pinecone index handle it opens is `rag-demo-qa-index`

#### Scenario: Production uses its own index and data directories

- **WHEN** the Terraform configuration is planned
- **THEN** both the web service and the sync job define `PINECONE_INDEX_NAME` as `carbon-assistant-sample-index`, `DATA_SOURCE_DIR` as `/mnt/data/sample/uploaded_files` and `BM25_INDEX_DIR` as `/mnt/data/sample/models`


<!-- @trace
source: switch-prod-knowledge-base
updated: 2026-10-21
code:
  - architecture.md
  - docs/deployment/releases.md
-->

---
### Requirement: Isolated sample evaluation run

The sample evaluation runner SHALL refuse to run when the resolved index name is one of the production indexes `carbon-assistant-qa-index` or `carbon-assistant-sample-index`, SHALL verify after syncing that both the demo Pinecone index and the BM25 index contain exactly one entry per sample-manual row, SHALL exit non-zero when hybrid retrieval for any evaluation case falls back or returns no BM25 results, SHALL report how many cases retrieve their ground-truth source row among the fused candidates without failing on misses, and SHALL fail before any Pinecone call when `PINECONE_API_KEY`, `OPENAI_API_KEY` or `OPENROUTER_API_KEY` is missing or empty. The runner SHALL read no index other than the evaluated one unless `--audit-index <name>` is given; with it, the runner SHALL refuse an audit target equal to the evaluated index, and SHALL compare the audited index's vector IDs before and after the run even when the run fails early or raises, exiting non-zero on any difference while letting an original exception propagate.

#### Scenario: Production index names are rejected

- **WHEN** the runner starts with `PINECONE_INDEX_NAME` set to `carbon-assistant-qa-index` or `carbon-assistant-sample-index`
- **THEN** it exits non-zero before any Pinecone call

#### Scenario: No audit by default

- **WHEN** the runner starts without `--audit-index`
- **THEN** it never reads any Pinecone index other than the evaluated one

#### Scenario: Audit survives a failing run

- **WHEN** the runner starts with `--audit-index carbon-assistant-sample-index` and the evaluation raises an exception
- **THEN** the audited index's vector IDs are still compared and the original exception propagates

#### Scenario: Index contents mismatch

- **WHEN** the demo index or the BM25 index holds a different number of entries than the sample manual after syncing
- **THEN** the runner exits non-zero without running the evaluation


<!-- @trace
source: switch-prod-knowledge-base
updated: 2026-10-21
code:
  - architecture.md
  - docs/deployment/releases.md
-->

---
### Requirement: Evaluation dataset grounded in the sample manual

The evaluation dataset `tests/rag_eval_data.json` SHALL contain exactly 50 distinct questions with distinct reference answers, and every case's `ground_truth` SHALL equal, verbatim, the `answer` of one row in the sample manual after prefix stripping. Each of the five sample-manual topics SHALL be represented by exactly 10 cases.

#### Scenario: Ground truths match the sample manual

- **WHEN** each `ground_truth` in `tests/rag_eval_data.json` is compared against the extracted sample-manual answers
- **THEN** every `ground_truth` matches one extracted answer exactly

#### Scenario: Balanced sample set

- **WHEN** the 50 cases are grouped by their source row in the sample manual
- **THEN** each topic has 10 cases and no source answer repeats
