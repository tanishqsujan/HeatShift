import json
import re

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from heatshift.config import KB_DIR, INDEX_DIR, INDEX_FILE, CHUNKS_FILE, EMBED_MODEL


def read_kb_file(path):
    """Split one knowledge base file into header info and a list of sections."""
    lines = path.read_text(encoding="utf-8").splitlines()

    header = {}
    sections = []
    current = None

    for line in lines:
        if line.startswith("## "):
            if current:
                sections.append(current)
            current = {"heading": line[3:].strip(), "lines": []}
        elif current is None:
            if ":" in line:
                key, value = line.split(":", 1)
                header[key.strip()] = value.strip()
        else:
            current["lines"].append(line)

    if current:
        sections.append(current)

    return header, sections


def build_chunks():
    chunks = []
    files = sorted(p for p in KB_DIR.glob("*.md") if re.match(r"^\d\d_", p.name))

    if not files:
        raise SystemExit(f"No knowledge base files found in {KB_DIR}")

    for path in files:
        header, sections = read_kb_file(path)

        for sec in sections:
            m = re.match(r"^\[(.+?)\]\s*(.*)$", sec["heading"])
            if m:
                chunk_id, title = m.group(1), m.group(2)
            else:
                chunk_id, title = f"{path.stem}-{len(chunks)}", sec["heading"]

            text = " ".join(l.strip() for l in sec["lines"] if l.strip())
            if not text:
                continue

            chunks.append({
                "chunk_id": chunk_id,
                "title": title,
                "text": text,
                "file": path.name,
                "source": header.get("source", ""),
                "publisher": header.get("publisher", ""),
                "url": header.get("url", ""),
                "date": header.get("date", ""),
                "authority": header.get("authority", ""),
                "country": header.get("country", ""),
            })

    return chunks


def main():
    chunks = build_chunks()
    print(f"Found {len(chunks)} chunks")

    texts_to_embed = [f"{c['title']}. {c['text']}" for c in chunks]

    model = SentenceTransformer(EMBED_MODEL, model_kwargs={"use_kernels": False})
    vectors = model.encode(texts_to_embed, normalize_embeddings=True, show_progress_bar=True)
    vectors = np.asarray(vectors, dtype="float32")

    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(INDEX_FILE))
    with open(CHUNKS_FILE, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)

    print(f"Index saved to {INDEX_FILE}")
    print(f"Chunks saved to {CHUNKS_FILE}")
    print(f"Vector shape: {vectors.shape}")


if __name__ == "__main__":
    main()
