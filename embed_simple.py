"""
Step 2: Build the search index
Reads data/ from ingest.py, builds a TF-IDF index over policy chunks.
No API keys, no external models, runs entirely offline.

Usage:
    python embed_simple.py
"""

import json
import pickle
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

DATA_DIR  = Path("data")
INDEX_DIR = Path("data/index")
INDEX_DIR.mkdir(parents=True, exist_ok=True)


def build_index():
    print("=" * 50)
    print("Step 2: Building search index")
    print("=" * 50)

    # Load data
    fw_path = DATA_DIR / "framework_controls.json"
    po_path = DATA_DIR / "policy_chunks.json"

    if not fw_path.exists():
        print("✗ Run ingest.py first.")
        return

    with open(fw_path) as f:
        controls = json.load(f)
    with open(po_path) as f:
        policies = json.load(f)

    print(f"\nLoaded {len(controls)} controls, {len(policies)} policy chunks")

    # Fit TF-IDF on all text so vocab covers both sides
    print("\nBuilding TF-IDF index...")
    all_texts = [c["text"] for c in controls] + [p["text"] for p in policies]
    vec = TfidfVectorizer(
        stop_words="english",
        max_features=10000,
        ngram_range=(1, 2),   # unigrams + bigrams
        sublinear_tf=True,    # dampens very frequent terms
    )
    vec.fit(all_texts)

    # Build policy matrix (what we search against)
    policy_texts = [p["text"] for p in policies]
    P = vec.transform(policy_texts)

    print(f"Vocabulary size: {len(vec.vocabulary_):,} terms")
    print(f"Policy matrix:   {P.shape[0]} chunks × {P.shape[1]} features")

    # Save everything
    with open(INDEX_DIR / "vectorizer.pkl", "wb") as f:
        pickle.dump(vec, f)
    with open(INDEX_DIR / "policy_matrix.pkl", "wb") as f:
        pickle.dump(P, f)
    with open(INDEX_DIR / "policies.json", "w") as f:
        json.dump(policies, f)

    print(f"\n✓ Index saved to {INDEX_DIR}/")

    # Quick smoke test
    print("\nSmoke test — query: 'multi-factor authentication'")
    q = vec.transform(["multi-factor authentication for privileged accounts"])
    scores = cosine_similarity(q, P)[0]
    top3 = np.argsort(scores)[::-1][:3]
    for i in top3:
        print(f"  {scores[i]:.3f}  {policies[i]['heading'][:55]}  ({policies[i]['source']})")

    print("\nNext step: python analyze.py")


if __name__ == "__main__":
    build_index()
