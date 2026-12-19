# carbonm-prompt-guidance Specification

## Purpose

Distinguish general data tasks from product workflows and ground product answers.

## Requirements

### Requirement: CarbonM prompt guidance
The router SHALL distinguish general data preparation from in-product operations. The answer prompt SHALL require support for factual claims from relevant context, preserve the direction of category membership, conditions, thresholds and qualifiers, and retain the low-confidence note.

#### Scenario: General data preparation
- **WHEN** a question asks how to clean data without a product or emissions task
- **THEN** the prompt directs the model to choose direct

##### Example: 如何處理缺失值？

- **GIVEN** no prior conversation or relevant context
- **WHEN** the user asks "如何處理缺失值？"
- **THEN** the prompt specifies "direct"

#### Scenario: Product operation
- **WHEN** the user asks how to import records into CarbonM
- **THEN** the prompt directs the model to choose rag

##### Example: 在 CarbonM 如何匯入資料？

- **GIVEN** no prior conversation or relevant context
- **WHEN** the user asks "在 CarbonM 如何匯入資料？"
- **THEN** the prompt specifies "rag"

#### Scenario: Incomplete support
- **WHEN** a requested product detail is missing
- **THEN** the prompt requires stating the uncertainty without inventing details

##### Example: 是否支援離線操作？

- **GIVEN** no prior conversation or relevant context
- **WHEN** the user asks "是否支援離線操作？"
- **THEN** the prompt specifies "Cannot confirm without evidence"

#### Scenario: General conversation
- **WHEN** a general question has no relevant context
- **THEN** the prompt permits general knowledge

##### Example: 什麼是彩虹？

- **GIVEN** no prior conversation or relevant context
- **WHEN** the user asks "什麼是彩虹？"
- **THEN** the prompt specifies "General explanation allowed"

#### Scenario: Preserve scope and conditions
- **WHEN** a passage gives an example or a conditional rule
- **THEN** the generation prompt requires preserving the direction of membership, all conditions, and qualifiers

##### Example: Conditional warning
- **GIVEN** a warning applies above 5%
- **WHEN** the user asks about exclusions
- **THEN** the prompt requires retaining the strict threshold and the condition
