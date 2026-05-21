"""
Step 2: Semantic Embedding Index
==================================
Encodes policy chunks with sentence-transformers (all-MiniLM-L6-v2).
Dense vectors understand meaning — "least privilege" matches "minimum
necessary access" even though they share no words.

Also builds a TF-IDF index as a fallback for offline/legacy use.

Usage:
    python embed.py

Requires:
    pip install sentence-transformers
"""

import json
import pickle
import numpy as np
from pathlib import Path

DATA_DIR  = Path("data")
INDEX_DIR = Path("data/index")
INDEX_DIR.mkdir(parents=True, exist_ok=True)

MODEL_NAME = "all-MiniLM-L6-v2"  # ~80 MB, cached after first download


def build_index():
    print("=" * 56)
    print("Step 2: Building semantic embedding index")
    print("=" * 56)

    po_path = DATA_DIR / "policy_chunks.json"
    fw_path = DATA_DIR / "framework_controls.json"

    if not po_path.exists():
        print("✗ Run ingest.py first.")
        return

    with open(po_path) as f:
        policies = json.load(f)
    with open(fw_path) as f:
        controls = json.load(f)

    print(f"\nLoaded {len(controls)} controls, {len(policies)} policy chunks")

    # ── Semantic embeddings ───────────────────────────────────────────────────
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        print("\n✗ sentence-transformers not installed.")
        print("  Run: pip install sentence-transformers")
        print("  Falling back to TF-IDF only.\n")
        _build_tfidf(controls, policies)
        return

    print(f"\nLoading model: {MODEL_NAME}")
    print("(~80 MB download on first run, cached after)\n")
    model = SentenceTransformer(MODEL_NAME)

    print("Encoding policy chunks...")
    policy_texts = [p["text"] for p in policies]
    embeddings = model.encode(
        policy_texts,
        batch_size=64,
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,   # unit vectors → dot product == cosine similarity
    )

    np.save(INDEX_DIR / "embeddings.npy", embeddings)
    with open(INDEX_DIR / "policies.json", "w") as f:
        json.dump(policies, f)
    with open(INDEX_DIR / "model_name.txt", "w") as f:
        f.write(MODEL_NAME)

    print(f"\nEmbedding matrix: {embeddings.shape[0]} chunks × {embeddings.shape[1]} dims")

    # ── TF-IDF fallback ───────────────────────────────────────────────────────
    print("\nBuilding TF-IDF fallback index...")
    _build_tfidf(controls, policies)

    # ── Smoke test ────────────────────────────────────────────────────────────
    print("\nSmoke test — query: 'multi-factor authentication for privileged users'")
    q = model.encode(["multi-factor authentication for privileged users"],
                     normalize_embeddings=True)
    scores = (q @ embeddings.T)[0]
    top3   = np.argsort(scores)[::-1][:3]
    for i in top3:
        print(f"  {scores[i]:.3f}  {policies[i]['heading'][:55]}  ({policies[i]['source']})")

    print(f"\n✓ Index saved to {INDEX_DIR}/")
    print("\nNext step: python analyze.py")


def _build_tfidf(controls, policies):
    from sklearn.feature_extraction.text import TfidfVectorizer

    all_texts    = [c["text"] for c in controls] + [p["text"] for p in policies]
    policy_texts = [p["text"] for p in policies]

    vec = TfidfVectorizer(
        stop_words="english",
        max_features=10_000,
        ngram_range=(1, 2),
        sublinear_tf=True,
    )
    vec.fit(all_texts)
    P = vec.transform(policy_texts)

    with open(INDEX_DIR / "vectorizer.pkl", "wb") as f:
        pickle.dump(vec, f)
    with open(INDEX_DIR / "policy_matrix.pkl", "wb") as f:
        pickle.dump(P, f)

    print(f"  TF-IDF: {P.shape[0]} chunks × {P.shape[1]} features")


if __name__ == "__main__":
    build_index()
