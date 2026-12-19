## Why

Gemini 2.5 Flash 已無供應商。維運者需要透過環境設定更換共用模型。

## What Changes

以 Gemini 3.1 Flash Lite 為預設，允許用 OPENROUTER_MODEL 覆寫。

## Capabilities

### New Capabilities

- `openrouter-model` 共用模型選擇。

## Impact

影響共用 LLM、Compose、評估與環境設定文件。沿用既有 API key。
