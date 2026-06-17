"""Inject retrieved company knowledge into LLM user turns."""

from __future__ import annotations

import uuid

from common.logging import get_logger
from modules.knowledge.retrieval_service import RetrievalService

log = get_logger("ai.knowledge_context")

_KNOWLEDGE_USER_TEMPLATE = """Relevant company knowledge (prioritize this when answering):

{context}

---

User message:
{user_message}"""


async def augment_user_input_for_llm(
    organization_id: uuid.UUID | None,
    user_input: str,
    *,
    call_id: str | None = None,
    retrieval: RetrievalService | None = None,
) -> str:
    """Prepend retrieved knowledge to the user turn sent to the LLM.

    Returns ``user_input`` unchanged when retrieval is unavailable, fails,
    or returns no chunks so existing agent behavior is preserved.
    """

    if not organization_id:
        return user_input

    service = retrieval or RetrievalService()
    if not service.is_configured():
        return user_input

    try:
        result = await service.retrieve(organization_id, user_input)
    except Exception as exc:
        log.warning(
            "ai.knowledge_retrieval_failed",
            call_id=call_id,
            organization_id=str(organization_id),
            error_type=type(exc).__name__,
        )
        return user_input

    if not result.context.strip():
        log.debug(
            "ai.knowledge_retrieval_empty",
            call_id=call_id,
            organization_id=str(organization_id),
        )
        return user_input

    log.info(
        "ai.knowledge_injected",
        call_id=call_id,
        organization_id=str(organization_id),
        chunk_count=len(result.chunks),
        context_length=len(result.context),
    )
    return _KNOWLEDGE_USER_TEMPLATE.format(
        context=result.context.strip(),
        user_message=user_input,
    )


def organization_id_from_meta(meta: dict | None) -> uuid.UUID | None:
    raw = (meta or {}).get("organization_id")
    if not raw:
        return None
    try:
        return uuid.UUID(str(raw))
    except (TypeError, ValueError):
        return None
