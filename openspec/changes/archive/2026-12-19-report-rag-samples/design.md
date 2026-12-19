## Context

RAGAS 的 scores 和 traces 依樣本順序排列，原本只輸出平均數。

## Goals / Non-Goals

保留可驗證的逐題結果，不增加 judge 呼叫，不調整提示、檢索或模型。

## Decisions

沿用報告的四個彙總欄位，加入 cases。依順序配對，不以問題文字當鍵。只擷取陳述判定，不匯出整份追蹤。拒絕缺分與非有限分數，缺少判定時標示 null。

## Risks / Trade-offs

升級 RAGAS 可能改變追蹤格式。缺少判定時仍可人工對照原文。產物含手冊內容，保留在本機。
