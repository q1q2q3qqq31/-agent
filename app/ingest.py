from pathlib import Path

from langchain_chroma import Chroma
try:
    from langchain_ollama import OllamaEmbeddings
except Exception:
    from langchain_community.embeddings import OllamaEmbeddings
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import BASE_DIR, settings


def _read_text(path: Path) -> str:
    encodings = ["utf-8-sig", "utf-8", "gbk", "gb18030", "cp936", "ansi"]
    last_error = None
    for encoding in encodings:
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    raise last_error or UnicodeDecodeError("utf-8", b"", 0, 1, "Unable to decode file")


def _collect_text_sources(target: Path):
    if target.is_file():
        if target.name.lower() == "three_body.txt":
            return []
        return [target]
    if target.is_dir():
        candidates = [p for p in sorted(target.glob("*.txt")) if p.name.lower() != "three_body.txt"]
        return candidates
    return []


def ingest_book(book_path: str | None = None) -> Chroma:
    target = Path(book_path or settings.book_path)
    if not target.exists():
        raise FileNotFoundError(f"Book path not found: {target}")

    sources = _collect_text_sources(target)
    if not sources:
        raise FileNotFoundError(
            f"No valid text files were found in {target}. Put the book corpus in the folder or point BOOK_PATH to a .txt file."
        )

    texts = []
    for source in sources:
        text = _read_text(source)
        text = text.strip()
        if text:
            texts.append(text)

    if not texts:
        raise ValueError(f"No readable text content found in: {target}")

    combined_text = "\n\n".join(texts)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        length_function=len,
    )
    chunks = splitter.split_text(combined_text)
    documents = [Document(page_content=chunk) for chunk in chunks if chunk.strip()]

    embeddings = OllamaEmbeddings(model=settings.embedding_model, base_url=settings.ollama_base_url)
    vector_store = Chroma.from_documents(
        documents=documents,
        embedding=embeddings,
        persist_directory=str(BASE_DIR / "vector_store"),
        collection_name=settings.collection_name,
    )
    return vector_store


if __name__ == "__main__":
    ingest_book()
    print(f"Ingested book corpus into vector store: {BASE_DIR / 'vector_store'}")
