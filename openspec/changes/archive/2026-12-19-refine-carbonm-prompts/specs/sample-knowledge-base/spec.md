## MODIFIED Requirements

### Requirement: Evaluation dataset grounded in the sample manual

The evaluation dataset `tests/rag_eval_data.json` SHALL contain exactly 50 distinct questions with distinct reference answers, and every case's `ground_truth` SHALL equal, verbatim, the `answer` of one row in the sample manual after prefix stripping. Each of the five sample-manual topics SHALL be represented by exactly 10 cases.

#### Scenario: Ground truths match the sample manual

- **WHEN** each `ground_truth` in `tests/rag_eval_data.json` is compared against the extracted sample-manual answers
- **THEN** every `ground_truth` matches one extracted answer exactly

#### Scenario: Balanced sample set

- **WHEN** the 50 cases are grouped by their source row in the sample manual
- **THEN** each topic has 10 cases and no source answer repeats
