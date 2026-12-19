"""
Hybrid Query Router for the Agentic RAG pipeline.

Decides whether a user query should go through RAG retrieval ("rag") or be
answered directly by the LLM ("direct"). Replaces the old intent_classifier,
which only ever filtered off-topic questions — this router additionally
absorbs query rewriting (turning a follow-up question into a standalone
one), replacing rag_pipeline.rewrite_query().

Two-stage hybrid routing:
    Stage 1 (zero latency): keyword/pattern rules decide the obvious cases.
    Stage 2 (LLM fallback): only "uncertain" queries reach the LLM, which
        returns route + rewritten_query + reasoning in a single structured
        output call.
"""
import logging
import re
from typing import Literal, Optional

from langsmith import traceable
from pydantic import BaseModel, Field

from .services import get_llm

logger = logging.getLogger("query_router")


_FOLLOW_UP_DESCRIPTION = (
    "True only if the query cannot be understood without the conversation history "
    "(for example it uses 那/它/這個 or leaves out the subject). A complete question "
    "is not a follow-up, even if adding context would make it more specific."
)


class RouterResult(BaseModel):
    route: Literal["rag", "direct"] = Field(description="Chosen route: 'rag' or 'direct'")
    rewritten_query: str = Field(description="Rewritten standalone query, or original if no rewrite needed")
    reasoning: str = Field(description="Brief routing rationale, for logging/debug")
    # Required (no default): a defaulted field is optional in the schema, and
    # a model that omits it would silently turn every follow-up into "not one".
    is_follow_up: bool = Field(description=_FOLLOW_UP_DESCRIPTION)


class RewriteResult(BaseModel):
    is_follow_up: bool = Field(description=_FOLLOW_UP_DESCRIPTION)
    rewritten_query: str = Field(
        description="The follow-up rewritten as a standalone question; for a complete question, the question unchanged"
    )


def _choose_query(message: str, is_follow_up, rewritten) -> str:
    """Spec follow-up-rewriting: only a follow-up uses the model's rewrite;
    anything else (not a follow-up, no judgement, empty rewrite) keeps the
    user's original wording."""
    if is_follow_up is not True:
        return message
    text = (rewritten or "").strip()
    return text or message


# ---------------------------------------------------------------------------
# Stage 1: rule-based routing constants
# ---------------------------------------------------------------------------

# Knowledge-base keywords. Matched case-insensitively as substrings of the
# (lower-cased) query. Keep this list the single source of truth for "this
# query needs the knowledge base". The knowledge base is CarbonM system
# operation Q&A, so it covers both carbon-accounting terms and the system's
# own features (accounts, boundaries, review, reports).
RAG_KEYWORDS = [
    # Carbon accounting
    "碳", "esg", "溫室氣體", "碳足跡", "碳排", "碳盤查", "碳中和", "淨零",
    "排放", "排放係數", "排放源", "盤查邊界", "活動數據", "固定源", "移動源",
    "生質能源", "汽電共生", "環境部登錄", "碳權", "碳交易",
    "燃料", "冷媒", "化糞池", "廢棄物", "外購電力", "外購能源", "原燃物料",
    "逸散", "gwp", "數據品質", "鑑別準則", "門檻值", "查證機構", "運輸路徑",
    # CarbonM system operation: accounts, boundaries, review, reports
    "密碼", "登入", "登出", "帳號", "服務條款",
    "邊界", "多廠區", "管理者",
    "數據條目", "審核", "清冊", "報告書", "戰情室", "儀表板", "cfv",
    "系統預設", "基本資訊",
    # Sample-manual terms. Only compounds that do not occur outside CarbonM:
    # substring matching wins over the LLM stage, so 係數/範疇/盤查/廠區/
    # 填報/啟用信/批次匯入 alone would also catch questions about other
    # products or general topics (ROUTING_NEGATIVES in scripts/eval_sample_manual.py).
    "盤查年度", "盤查報告", "範疇二", "範疇三", "第三方查證", "係數庫",
    # English / mixed
    "carbon", "emission", "ghg", "carbonm",
    "scope 1", "scope 2", "scope 3", "scope1", "scope2", "scope3",
]

# Common general-purpose query patterns that clearly do NOT need retrieval.
# Regex, matched case-insensitively with re.search against the raw query.
DIRECT_PATTERNS = [
    r"^\s*(你好|嗨|哈囉|hi|hello|hey)\b",           # greetings
    r"(謝謝|感謝|thank you|thanks)",                  # thanks
    r"\d+\s*[\+\-\*×x/]\s*\d+",                       # simple math, e.g. "1+1"
    r"(翻譯|translate)",                              # translation requests
    r"(寫.{0,6}(程式|code)|write.{0,10}code|debug|演算法|function\s*\(|python|javascript)",  # coding
    r"(講個笑話|說個笑話|tell me a joke|joke)",        # jokes
]

_RAG_KEYWORDS_LOWER = [kw.lower() for kw in RAG_KEYWORDS]
_DIRECT_PATTERNS_COMPILED = [re.compile(p, re.IGNORECASE) for p in DIRECT_PATTERNS]


def _rule_route(message: str) -> str:
    """Fast, zero-latency rule-based routing.

    Returns "rag", "direct", or "uncertain" (fall through to the LLM stage).
    Domain keywords are checked first so a query that happens to also match
    a general pattern (e.g. mentions both carbon and code) still routes to
    "rag".
    """
    if not message:
        return "uncertain"

    lowered = message.lower()

    if any(kw in lowered for kw in _RAG_KEYWORDS_LOWER):
        return "rag"

    if any(pattern.search(message) for pattern in _DIRECT_PATTERNS_COMPILED):
        return "direct"

    return "uncertain"


# ---------------------------------------------------------------------------
# History helpers (duplicated locally, not imported from rag_pipeline, to
# avoid a circular import: rag_pipeline will import route_query from this
# module).
# ---------------------------------------------------------------------------


def _parse_history_turns(history: list, max_turns: int = 3) -> list:
    if not history:
        return []
    turns = []
    i = 0
    while i < len(history) - 1:
        msg = history[i]
        next_msg = history[i + 1]
        if isinstance(msg, dict) and isinstance(next_msg, dict):
            if msg.get("role") == "user" and next_msg.get("role") == "assistant":
                turns.append((msg["content"], next_msg["content"]))
                i += 2
                continue
        i += 1
    return turns[-max_turns:] if turns else []


def _format_history_block(history: list, max_turns: int = 3) -> str:
    recent = _parse_history_turns(history, max_turns)
    if not recent:
        return ""
    lines = [f"User: {u}\nAssistant: {a}" for u, a in recent]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Stage 1 follow-up: rewrite-only LLM call (route already decided by rules)
# ---------------------------------------------------------------------------


@traceable(name="Query Rewriting")
async def _rewrite_only(message: str, history: list) -> tuple[str, bool]:
    """Rewrites a follow-up question into a standalone query, without
    touching routing. Used when the rule stage already decided the route but
    there is conversation history to fold in.
    """
    history_block = _format_history_block(history)
    if not history_block:
        return message, False

    prompt = f"""Given the conversation history and the user's question, decide whether the question is a follow-up that cannot be understood without the conversation history.
If it is a follow-up, rewrite it into a standalone question.
If it is already complete and self-contained, it is not a follow-up: return it unchanged and do not add product names or details.

Conversation history:
{history_block}

Follow-up question: {message}

Rewritten standalone question:"""

    try:
        structured_llm = get_llm().with_structured_output(RewriteResult)
        result = await structured_llm.ainvoke(prompt)
        is_follow_up = getattr(result, "is_follow_up", None)
        chosen = _choose_query(message, is_follow_up, getattr(result, "rewritten_query", None))
        logger.info(
            "[Query Router] Rewrite-only. follow_up=%s Original: %s | Used: %s",
            is_follow_up, message, chosen,
        )
        return chosen, is_follow_up is True
    except Exception as e:
        logger.warning("[Query Router] Rewrite-only ERROR: %s", e)
        return message, False


# ---------------------------------------------------------------------------
# Stage 2: LLM routing + rewriting (single call, only for "uncertain")
# ---------------------------------------------------------------------------


async def _llm_route(message: str, history: list) -> RouterResult:
    history_block = _format_history_block(history)
    history_section = f"\nConversation history:\n{history_block}\n" if history_block else ""

    prompt = f"""You route a user query for a carbon-management assistant (CarbonM) that can also chat generally.
The knowledge base covers carbon accounting and the CarbonM system's features:
- 帳號與安全：登入、密碼、個人資料、兩步驟驗證、帳號啟用與停用
- 角色與權限
- 廠區與盤查邊界
- 排放源與排放係數
- 數據填報、匯入與審核
- 報表、清冊與儀表板
- 第三方查證

Classify the task, not just the vocabulary. For data questions, apply this distinction first:
- "direct": 通用資料處理，例如清洗資料、去重、處理缺失值或統計分析。即使未指定其他產品，也不可只因提到「資料」或「數據」就推定在操作 CarbonM。
- "rag": 系統內的填報、匯入或審核，或與碳盤查、排放量直接相關的資料處理。Use history to resolve an actual follow-up.

Decide "rag" when the query:
- asks about carbon accounting, emissions or greenhouse-gas concepts or practice (碳盤查、排放、溫室氣體、ESG); the question itself must be about carbon or emissions, not a similarly named term from another field (統計的相關係數、倉庫的庫存盤查 are not carbon accounting), or
- asks how to operate or configure something, or what the system does, within the features above, and 沒有指明其他產品或服務 (a question like "如何修改個人資料？" is about CarbonM).

Decide "direct" when the query names another product or service (for example Gmail, iPhone, Excel, Google 表單), asks about a general IT or 資安概念 (for example the difference between two-step verification and multi-factor authentication), is a how-to unrelated to the features above, general knowledge, or chit-chat.

Set is_follow_up to true only when there is conversation history and the query cannot be understood without it (for example it uses 那/它/這個 or leaves out the subject); then rewrite it into a standalone query. A complete question is not a follow-up: return it unchanged and do not add product names or details.
{history_section}
Query: {message}"""

    try:
        structured_llm = get_llm().with_structured_output(RouterResult)
        result: RouterResult = await structured_llm.ainvoke(prompt)
        is_follow_up = bool(history_block) and getattr(result, "is_follow_up", None) is True
        chosen = _choose_query(message, is_follow_up, result.rewritten_query)
        result = RouterResult(
            route=result.route, rewritten_query=chosen, reasoning=result.reasoning, is_follow_up=is_follow_up,
        )
        logger.info("[Query Router] LLM route=%s follow_up=%s rewritten=%s", result.route, is_follow_up, chosen)
        return result
    except Exception as e:
        logger.warning("[Query Router] LLM routing ERROR: %s", e)
        return RouterResult(
            route="direct",
            rewritten_query=message,
            reasoning=f"LLM 路由發生錯誤，回退為 direct：{e}",
            is_follow_up=False,
        )


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


@traceable(name="Query Routing")
async def route_query(message: str, history: Optional[list] = None) -> RouterResult:
    """Hybrid router: rule-based fast path first, LLM fallback for the rest.

    Regardless of which stage decides the route, the returned rewritten_query
    is a standalone version of `message` when there is conversation history
    to fold in (or `message` unchanged otherwise).
    """
    stage = _rule_route(message)

    if stage == "rag":
        rewritten, is_follow_up = await _rewrite_only(message, history)
        return RouterResult(
            route="rag", rewritten_query=rewritten, reasoning="規則路由：命中碳管理關鍵字", is_follow_up=is_follow_up,
        )

    if stage == "direct":
        rewritten, is_follow_up = await _rewrite_only(message, history)
        return RouterResult(
            route="direct", rewritten_query=rewritten, reasoning="規則路由：命中一般問答模式", is_follow_up=is_follow_up,
        )

    return await _llm_route(message, history)
