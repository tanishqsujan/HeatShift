import json

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from heatshift.config import INDEX_FILE, CHUNKS_FILE, EMBED_MODEL, TOP_K, MIN_SCORE


class Retriever:
    def __init__(self):
        if not INDEX_FILE.exists() or not CHUNKS_FILE.exists():
            raise FileNotFoundError(
                "Index not found. Run this first: python -m heatshift.rag.build_index"
            )
        self.model = SentenceTransformer(EMBED_MODEL, model_kwargs={"use_kernels": False})
        self.index = faiss.read_index(str(INDEX_FILE))
        with open(CHUNKS_FILE, encoding="utf-8") as f:
            self.chunks = json.load(f)

    def search(self, question, k=TOP_K):
        """Return the top k chunks for a question, best first, with similarity scores."""
        q_vec = self.model.encode([question], normalize_embeddings=True)
        q_vec = np.asarray(q_vec, dtype="float32")
        scores, ids = self.index.search(q_vec, k)

        results = []
        for score, i in zip(scores[0], ids[0]):
            if i == -1:
                continue
            chunk = dict(self.chunks[i])
            chunk["score"] = float(score)
            results.append(chunk)
        return results


_retriever = None


def _get_retriever():
    global _retriever
    if _retriever is None:
        _retriever = Retriever()
    return _retriever


def retrieve_rules(question, k=TOP_K, min_score=MIN_SCORE):
    """
    Main function the agents use. Returns a dict:
      found      -> True if the best chunk is at least min_score
      best_score -> similarity of the best chunk
      chunks     -> the top k chunks (only the useful ones if found is True)
    """
    results = _get_retriever().search(question, k)
    best = results[0]["score"] if results else 0.0
    found = best >= min_score
    if found:
        results = [r for r in results if r["score"] >= min_score]
    return {"found": found, "best_score": best, "chunks": results}


def get_chunk(chunk_id):
    """Look up one chunk by its citation ID, for example MOHRE-3. Returns None if unknown."""
    for c in _get_retriever().chunks:
        if c["chunk_id"] == chunk_id:
            return dict(c)
    return None


def format_for_prompt(chunks):
    """Turn retrieved chunks into text that can be given to an LLM, with citation IDs."""
    parts = []
    for c in chunks:
        parts.append(f"[{c['chunk_id']}] ({c['source']}; {c['authority']}) {c['text']}")
    return "\n\n".join(parts)


if __name__ == "__main__":
    test_questions = [
        "Can we pour concrete during the midday break?",
        "How much can a new worker do on their first day in the heat?",
        "A worker is confused and has stopped sweating, what do we do?",
        "What are the rules for night shift work in Dubai?",
        "What is the best pasta recipe?",
    ]
    for q in test_questions:
        result = retrieve_rules(q)
        print("=" * 90)
        print("QUESTION:", q)
        print(f"found={result['found']}  best_score={result['best_score']:.3f}")
        for c in result["chunks"]:
            print(f"  [{c['chunk_id']}] score={c['score']:.3f}  {c['title']}")
            print(f"      source: {c['source']}  ({c['authority']})")
