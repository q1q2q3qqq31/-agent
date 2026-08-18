"""Build or extend the local vector knowledge base.

Full (re)build from BOOK_PATH:
    python -m app.ingest

Incrementally add new knowledge files/dirs into the existing collection:
    python -m app.ingest --add data/background_knowledge.md data/notes/

Knowledge base management:
    python -m app.ingest --list
    python -m app.ingest --delete 知识补充.md
"""
import argparse
import hashlib
import shutil
from pathlib import Path

from langchain_chroma import Chroma
try:
    from langchain_ollama import OllamaEmbeddings
except Exception:
    from langchain_community.embeddings import OllamaEmbeddings
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import APP_DATA_DIR, settings

TEXT_EXTENSIONS = (".txt", ".md")


def _read_text(path: Path) -> str:
    encodings = ["utf-8-sig", "utf-8", "gbk", "gb18030", "cp936", "ansi"]
    last_error = None
    for encoding in encodings:
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    raise last_error or UnicodeDecodeError("utf-8", b"", 0, 1, "Unable to decode file")


def _is_placeholder(path: Path) -> bool:
    # 占位说明文件与目录说明文档不参与入库
    return path.name.lower() in ("three_body.txt", "readme.md")


def _collect_text_sources(target: Path):
    """Collect .txt/.md sources from a file or directory (skips the placeholder)."""
    if target.is_file():
        return [] if _is_placeholder(target) else [target]
    if target.is_dir():
        candidates = []
        for ext in TEXT_EXTENSIONS:
            candidates.extend(p for p in sorted(target.glob(f"*{ext}")) if not _is_placeholder(p))
        return sorted(set(candidates))
    return []


def _load_sources(target: Path) -> list[tuple[str, str]]:
    """Return [(source_name, text), ...] for each readable file under target."""
    sources = _collect_text_sources(target)
    if not sources:
        raise FileNotFoundError(
            f"No valid text files were found in {target}. Put the corpus in a folder "
            "or point BOOK_PATH to a .txt/.md file."
        )
    items = []
    for source in sources:
        text = _read_text(source).strip()
        if text:
            items.append((source.name, text))
    if not items:
        raise ValueError(f"No readable text content found in: {target}")
    return items


def _split_into_documents(items: list[tuple[str, str]]):
    """Split per-file texts into chunks; ids are content hashes (idempotent re-add)."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        length_function=len,
    )
    documents = []
    for source_name, text in items:
        for chunk in splitter.split_text(text):
            chunk = chunk.strip()
            if chunk:
                documents.append(Document(page_content=chunk, metadata={"source": source_name}))
    ids = [hashlib.sha1(doc.page_content.encode("utf-8")).hexdigest() for doc in documents]
    return documents, ids


class BatchedOllamaEmbeddings:
    """Wrap OllamaEmbeddings and batch embed_documents calls.

    Sending thousands of chunks in a single request can fail (payload too large),
    so split into batches to keep the rebuild / incremental add robust.
    """

    def __init__(
        self,
        model: str,
        base_url: str,
        batch_size: int = 64,
        inner=None,
    ):
        self._inner = inner or OllamaEmbeddings(model=model, base_url=base_url)
        self.batch_size = batch_size

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        results = []
        for i in range(0, len(texts), self.batch_size):
            results.extend(self._inner.embed_documents(texts[i : i + self.batch_size]))
        return results

    def embed_query(self, text: str) -> list[float]:
        return self._inner.embed_query(text)


def _get_embeddings():
    return BatchedOllamaEmbeddings(
        model=settings.embedding_model, base_url=settings.ollama_base_url
    )


def _persist_dir() -> Path:
    return APP_DATA_DIR / "vector_store"


def _get_chroma_client(persist_dir: Path | None = None):
    import chromadb

    return chromadb.PersistentClient(path=str(persist_dir or _persist_dir()))


def _collection_exists(persist_dir: Path, name: str) -> bool:
    client = _get_chroma_client(persist_dir)
    return name in client.list_collections()


def _delete_collection(persist_dir: Path, name: str) -> None:
    client = _get_chroma_client(persist_dir)
    try:
        client.delete_collection(name)
    except Exception:
        pass


def ingest_book(book_path: str | None = None) -> Chroma:
    """(Re)build the vector store from all sources under book_path."""
    target = Path(book_path or settings.book_path)
    if not target.exists():
        raise FileNotFoundError(f"Book path not found: {target}")
    documents, _ = _split_into_documents(_load_sources(target))
    persist_dir = _persist_dir()
    _delete_collection(persist_dir, settings.collection_name)
    return Chroma.from_documents(
        documents=documents,
        embedding=_get_embeddings(),
        persist_directory=str(persist_dir),
        collection_name=settings.collection_name,
    )


def ingest_add(paths: list[str]) -> Chroma:
    """Incrementally add documents from files/dirs into the existing collection."""
    persist_dir = _persist_dir()
    if not _collection_exists(persist_dir, settings.collection_name):
        return ingest_book()

    all_items: list[tuple[str, str]] = []
    for p in paths:
        target = Path(p)
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {target}")
        all_items.extend(_load_sources(target))

    documents, ids = _split_into_documents(all_items)
    if not documents:
        raise ValueError("No new readable text content to add.")

    vector_store = Chroma(
        persist_directory=str(persist_dir),
        embedding_function=_get_embeddings(),
        collection_name=settings.collection_name,
    )
    vector_store.add_documents(documents=documents, ids=ids)
    return vector_store


def import_files(paths: list[str]) -> int:
    """Copy files into the data folder (if needed) and incrementally add them.

    Returns the number of files actually imported.
    """
    data_dir = Path(settings.book_path)
    data_dir.mkdir(parents=True, exist_ok=True)
    data_resolved = data_dir.resolve()
    targets = []
    for p in paths:
        src = Path(p)
        if not src.is_file():
            continue
        if src.resolve().parent == data_resolved:
            targets.append(str(src))
            continue
        dest = data_dir / src.name
        shutil.copy2(src, dest)
        targets.append(str(dest))
    if not targets:
        raise ValueError("没有可导入的文件。")
    ingest_add(targets)
    return len(targets)


def kb_list() -> dict[str, int]:
    """Return {source_name: chunk_count} for the current collection."""
    client = _get_chroma_client()
    if settings.collection_name not in client.list_collections():
        return {}
    col = client.get_collection(settings.collection_name)
    data = col.get(include=["metadatas"])
    counts: dict[str, int] = {}
    for m in data.get("metadatas") or []:
        src = (m or {}).get("source") or "未知来源"
        counts[src] = counts.get(src, 0) + 1
    return dict(sorted(counts.items()))


def kb_delete(source: str) -> int:
    """Delete all chunks of a source and move data/<source> to data/_trash/.

    Returns the number of chunks deleted.
    """
    client = _get_chroma_client()
    if settings.collection_name not in client.list_collections():
        raise FileNotFoundError("知识库不存在，请先构建。")
    col = client.get_collection(settings.collection_name)
    data = col.get(where={"source": source}, include=[])
    ids = data.get("ids") or []
    if ids:
        col.delete(ids=ids)

    data_dir = Path(settings.book_path)
    src_path = data_dir / source
    if src_path.is_file():
        trash = data_dir / "_trash"
        trash.mkdir(parents=True, exist_ok=True)
        dest = trash / source
        n = 1
        while dest.exists():
            dest = trash / f"{n}_{source}"
            n += 1
        src_path.replace(dest)
    return len(ids)


def _parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build or extend the local vector knowledge base.")
    parser.add_argument(
        "--add",
        nargs="+",
        metavar="PATH",
        help="增量添加指定文件/目录到已有向量库（不重建）；未指定则全量重建 BOOK_PATH。",
    )
    parser.add_argument("--list", action="store_true", help="列出知识库中的资料与片段数。")
    parser.add_argument("--delete", metavar="SOURCE", help="按来源文件名删除资料（如 知识补充.md）。")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    if args.list:
        for src, cnt in kb_list().items():
            print(f"{src}\t{cnt}")
    elif args.delete:
        n = kb_delete(args.delete)
        print(f"已删除 {args.delete}：{n} 条片段")
    elif args.add:
        ingest_add(args.add)
        print(f"Added documents into vector store: {_persist_dir()}")
    else:
        ingest_book()
        print(f"Ingested book corpus into vector store: {_persist_dir()}")
