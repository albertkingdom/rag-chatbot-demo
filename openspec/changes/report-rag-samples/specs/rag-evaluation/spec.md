## ADDED Requirements

### Requirement: Per-sample evaluation report
The JSON report SHALL preserve the aggregate gate and include ordered cases with question, answer, ground_truth, contexts, all four scores and available faithfulness statements, verdicts and reasons from the same run.

#### Scenario: Partial support
- **WHEN** two statements have verdicts 1 and 0 in one answer
- **THEN** the case records both verdicts and a faithfulness score of 0.5 without applying a separate case gate

#### Scenario: Missing trace
- **WHEN** no statement verdicts are available
- **THEN** the case retains its scores and records null for the statement list

#### Scenario: Incomplete scores
- **WHEN** a row is missing or a score is missing or non-finite
- **THEN** evaluation exits unsuccessfully without publishing a partial report
