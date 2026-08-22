"""混合检索：向量（Chroma）+ BM25（中文按字符 bigram），权重可配。"""
import re
from typing import Any

import chromadb
import numpy as np
from chromadb.config import Settings as ChromaSettings
from rank_bm25 import BM25Okapi

from app.core.config import get_settings
from app.tools.search import _extract_primary_terms

_CJK = re.compile(r"[\u4e00-\u9fff]")


def _bm25_tokens(text: str) -> list[str]:
    text = (text or "").lower()
    tokens = re.findall(r"[a-z0-9]+", text)
    chars = [ch for ch in text if _CJK.match(ch)]
    tokens.extend("".join(chars[i : i + 2]) for i in range(len(chars) - 1))
    return tokens


def _resolve_exclude_sources(query: str, exclude_sources: list[str] | None) -> list[str]:
    """默认排除同人《三体X》；查询明确提到三体X/同人时豁免。"""
    if exclude_sources is not None:
        return list(exclude_sources)
    if "三体X" in (query or "") or "同人" in (query or ""):
        return []
    return ["三体X修订增补版.txt"]


def _filter_and_take(
    docs: list[dict],
    scores: Any,
    order: Any,
    top_k: int,
    source_filter: list[str] | None,
    exclude_sources: list[str],
) -> list[dict]:
    results = []
    for i in order:
        src = docs[i]["source"]
        if src in exclude_sources:
            continue
        if source_filter and not any(f in src for f in source_filter):
            continue
        results.append({"text": docs[i]["text"], "source": src, "score": float(scores[i])})
        if len(results) >= top_k:
            break
    return results


class HybridRetriever:
    """向量 + BM25 混合检索，结果含 source 元数据。"""

    def __init__(self, settings: Any | None = None) -> None:
        self.settings = settings or get_settings()
        self._collection: Any = None
        self._bm25: BM25Okapi | None = None
        self._docs: list[dict] = []
        self._id_to_idx: dict[str, int] = {}

    def _ensure(self) -> None:
        if self._collection is not None:
            return
        client = chromadb.PersistentClient(
            path=self.settings.vector_store_dir,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = client.get_collection(self.settings.collection_name)
        data = self._collection.get(include=["documents", "metadatas"])
        ids = data.get("ids") or []
        texts = data.get("documents") or []
        metas = data.get("metadatas") or []
        for i, (doc_id, text) in enumerate(zip(ids, texts, strict=True)):
            meta = metas[i] if i < len(metas) else {}
            self._docs.append({"text": text, "source": (meta or {}).get("source", "未知")})
            self._id_to_idx[doc_id] = i
        self._bm25 = BM25Okapi([_bm25_tokens(d["text"]) for d in self._docs])

    def _embed_query(self, q: str) -> list[float]:
        from ollama import Client as OllamaClient

        if getattr(self, "_ollama", None) is None:
            self._ollama = OllamaClient(host=self.settings.ollama_base_url)
        resp = self._ollama.embed(model=self.settings.embedding_model, input=[q])
        return list(resp["embeddings"][0])

    def search(
        self,
        query: str,
        top_k: int | None = None,
        alpha: float | None = None,
        source_filter: list[str] | None = None,
        exclude_sources: list[str] | None = None,
    ) -> list[dict]:
        self._ensure()
        n = len(self._docs)
        if n == 0:
            return []
        top_k = top_k or self.settings.retrieval_top_k
        alpha = self.settings.retrieval_alpha if alpha is None else alpha
        q = _extract_primary_terms(query) or query

        assert self._bm25 is not None
        bm_scores: Any = self._bm25.get_scores(_bm25_tokens(q))
        bm25_scores: Any = np.asarray(bm_scores, dtype=float)
        bm_max = float(bm25_scores.max()) if n else 1.0
        bm_norm: Any = bm25_scores / bm_max if bm_max > 0 else bm25_scores

        vec: Any = np.zeros(n, dtype=float)
        qres = self._collection.query(
            query_embeddings=[self._embed_query(q)], n_results=min(top_k * 4, n), include=["distances"]
        )
        for doc_id, dist in zip(qres["ids"][0], qres["distances"][0], strict=True):
            idx = self._id_to_idx.get(doc_id)
            if idx is not None:
                vec[idx] = 1.0 / (1.0 + float(dist))
        v_max = float(vec.max()) if n else 1.0
        vec_norm = vec / v_max if v_max > 0 else vec

        combined: Any = alpha * vec_norm + (1.0 - alpha) * bm_norm
        order = np.argsort(-combined)
        return _filter_and_take(
            self._docs,
            combined,
            order,
            top_k,
            source_filter,
            _resolve_exclude_sources(query, exclude_sources),
        )
