## Why

Gemini 3.1 Flash Lite 把通用資料清理問題分到知識庫。兩次樣本評估的忠實度低於歷史基準超過 0.05。

## What Changes

明確區分通用資料處理與 CarbonM 操作，要求回答只採用能支持結論的內容。

## Capabilities

### New Capabilities

- `carbonm-prompt-guidance` 路由與回答的提示規則。

### Modified Capabilities

- `low-confidence-handling` 省略附註時應與空附註一致，允許更新共用提示。

- `sample-knowledge-base` 保留原 12 題，每個主題各 10 題，共 50 題。

## Impact

調整路由與生成提示、測試及架構文件。保留原模型、檢索與門檻。新增分類方向及條件、限定詞的提示，使用相同 50 題比較前後版本。
