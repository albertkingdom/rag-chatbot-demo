## Context

Compose 讀取 .env，Python 直接執行時沿用程序環境。RAGAS 使用共用模型名稱。

## Goals / Non-Goals

所有任務使用同一模型，維持串流與溫度設定。不加入自動切換。

## Decisions

建立共用 client 時去除模型名稱前後空白。缺值時使用程式預設，讓舊部署仍能啟動。Compose 傳入空字串時也套用此規則。

## Risks / Trade-offs

模型名稱錯誤時由供應商回報。變更後須重建容器或重啟程序。
