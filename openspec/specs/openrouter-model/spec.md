# openrouter-model Specification

## Purpose

Allow operators to change the shared model without code edits.

## Requirements

### Requirement: Shared OpenRouter model selection
All LLM tasks including evaluation SHALL use the trimmed OPENROUTER_MODEL value or default to google/gemini-3.1-flash-lite when absent or blank.

#### Scenario: Explicit model
- **WHEN** OPENROUTER_MODEL is set to " vendor/model "
- **THEN** the selected model is vendor/model

#### Scenario: Default model
- **WHEN** OPENROUTER_MODEL is absent, empty or whitespace only
- **THEN** the selected model is google/gemini-3.1-flash-lite
