"""Offline unit tests for app.ingest (source collection / CLI parsing)."""
from pathlib import Path

import pytest

from app.ingest import _collect_text_sources, _is_placeholder, _parse_args


def test_is_placeholder():
    assert _is_placeholder(Path("three_body.txt"))
    assert _is_placeholder(Path("THREE_BODY.TXT"))
    assert not _is_placeholder(Path("三体1疯狂年代.txt"))
    assert not _is_placeholder(Path("knowledge.md"))


def test_collect_sources_dir_includes_txt_and_md(tmp_path):
    (tmp_path / "novel1.txt").write_text("a", encoding="utf-8")
    (tmp_path / "背景知识.md").write_text("b", encoding="utf-8")
    (tmp_path / "three_body.txt").write_text("skip me", encoding="utf-8")
    (tmp_path / "notes.log").write_text("not supported", encoding="utf-8")

    sources = _collect_text_sources(tmp_path)
    names = [p.name for p in sources]
    assert "novel1.txt" in names
    assert "背景知识.md" in names
    assert "three_body.txt" not in names
    assert "notes.log" not in names


def test_collect_sources_single_file(tmp_path):
    f = tmp_path / "extra.md"
    f.write_text("x", encoding="utf-8")
    assert _collect_text_sources(f) == [f]
    placeholder = tmp_path / "three_body.txt"
    placeholder.write_text("x", encoding="utf-8")
    assert _collect_text_sources(placeholder) == []


def test_parse_args_add():
    args = _parse_args(["--add", "data/knowledge.example.md", "data/notes"])
    assert args.add == ["data/knowledge.example.md", "data/notes"]

    args = _parse_args([])
    assert args.add is None


def test_split_documents_carry_source_metadata():
    from app.ingest import _split_into_documents

    documents, ids = _split_into_documents(
        [("a.md", "第一段内容\n\n第二段内容\n\n第三段内容"), ("b.txt", "另一份资料内容")]
    )
    assert documents
    sources = {d.metadata["source"] for d in documents}
    assert sources == {"a.md", "b.txt"}
    assert len(ids) == len(documents)
    assert len(set(ids)) == len(ids)


def test_kb_list_and_delete(tmp_path, monkeypatch):
    import app.ingest as ingest_mod
    import chromadb

    monkeypatch.setattr(ingest_mod, "_persist_dir", lambda: tmp_path)
    monkeypatch.setattr(ingest_mod.settings, "book_path", str(tmp_path))

    client = chromadb.PersistentClient(path=str(tmp_path))
    col = client.get_or_create_collection(ingest_mod.settings.collection_name)
    col.add(
        ids=["1", "2", "3", "4"],
        documents=["a", "b", "c", "d"],
        metadatas=[{"source": "x.md"}, {"source": "x.md"}, {"source": "y.md"}, {"source": "y.md"}],
    )
    (tmp_path / "x.md").write_text("x", encoding="utf-8")

    assert ingest_mod.kb_list() == {"x.md": 2, "y.md": 2}

    deleted = ingest_mod.kb_delete("x.md")
    assert deleted == 2
    assert ingest_mod.kb_list() == {"y.md": 2}
    assert not (tmp_path / "x.md").exists()
    assert (tmp_path / "_trash" / "x.md").exists()


def test_kb_list_empty_when_no_collection(tmp_path, monkeypatch):
    import app.ingest as ingest_mod

    monkeypatch.setattr(ingest_mod, "_persist_dir", lambda: tmp_path)
    assert ingest_mod.kb_list() == {}


def test_parse_args_list_delete():
    args = _parse_args(["--list"])
    assert args.list is True
    args = _parse_args(["--delete", "知识补充.md"])
    assert args.delete == "知识补充.md"


def test_batched_embeddings_splits_calls():
    from app.ingest import BatchedOllamaEmbeddings

    class FakeInner:
        def __init__(self):
            self.calls = []

        def embed_documents(self, texts):
            self.calls.append(list(texts))
            return [[1.0] * 3 for _ in texts]

        def embed_query(self, text):
            return [1.0, 1.0, 1.0]

    inner = FakeInner()
    b = BatchedOllamaEmbeddings("m", "u", batch_size=2, inner=inner)
    out = b.embed_documents(["a", "b", "c", "d", "e"])
    assert len(out) == 5
    assert [len(c) for c in inner.calls] == [2, 2, 1]
    assert b.embed_query("x") == [1.0, 1.0, 1.0]
