"""长期记忆业务逻辑。

只做业务校验和错误翻译，存储细节全在 services.memory_store 里。
所有查询与修改都必须同时匹配 user_id 和 memory_id，越权一律按"不存在"处理。
"""

from services import response
from services.memory_store import get_memory_store
from database.models import MemoryCreate, MemoryUpdate


def save(payload: MemoryCreate) -> dict:
    store = get_memory_store()
    memory = store.save(
        user_id=payload.user_id,
        content=payload.content,
        memory_type=payload.memory_type,
        importance=payload.importance,
        source=payload.source,
        expires_at=payload.expires_at,
    )
    return {"memory": memory}


def search(
    user_id: str,
    query: str | None = None,
    memory_type: str | None = None,
    limit: int = 5,
) -> dict:
    store = get_memory_store()
    memories = store.search(
        user_id=user_id, query=query, memory_type=memory_type, limit=limit
    )
    return {
        "count": len(memories),
        "memories": memories,
        # 明确告诉调用方当前能力边界，避免把关键词检索当成语义检索
        "retrieval": "keyword",
        "query": query,
    }


def update(user_id: str, memory_id: str, payload: MemoryUpdate) -> dict:
    changes = payload.changes()
    if not changes:
        raise response.invalid_argument(
            "至少要提供一个要更新的字段：content / memory_type / importance / source / expires_at"
        )

    store = get_memory_store()
    memory = store.update(user_id=user_id, memory_id=memory_id, changes=changes)
    if memory is None:
        raise response.not_found("记忆不存在，或者不属于该用户")
    return {"memory": memory}


def delete(user_id: str, memory_id: str) -> dict:
    store = get_memory_store()
    deleted = store.delete(user_id=user_id, memory_id=memory_id)
    if not deleted:
        raise response.not_found("记忆不存在，或者不属于该用户")
    return {"memory_id": memory_id, "deleted": True}


def stats(user_id: str) -> dict:
    store = get_memory_store()
    return {"user_id": user_id, "total": store.count(user_id)}
