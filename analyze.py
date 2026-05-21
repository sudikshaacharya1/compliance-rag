"""
Step 3: Policy Documentation Coverage Checker
===============================================
For each NIST control, retrieves the most relevant policy chunks
and scores whether the control is documented, partially documented,
or undocumented in your policy corpus.

IMPORTANT — what this tool measures and what it does not:
  ✓  Whether your policy DOCUMENTS address a NIST control
  ✗  Whether the control is actually IMPLEMENTED
  ✗  Whether the implementation would satisfy an auditor
  ✗  Whether evidence exists to prove the control operates

Policy documentation is the first step in compliance.
Implementation, testing, and evidence are separate steps.

THREE SCORING MODES — auto-detected at startup:

  Claude    (needs ANTHROPIC_API_KEY)
    Reads control + policy text and judges documentation coverage.
    Most accurate. Understands intent, not just words.

  Semantic  (needs embed.py to have been run)
    Cosine similarity on sentence-transformer embeddings.
    Free, fast, understands meaning — recommended default.

  TF-IDF    (legacy fallback, embed_simple.py)
    Keyword overlap only. Poor on compliance text.
    Use only if neither of the above is available.

Output:
    data/findings.json   — full results
    data/findings.csv    — flat export
    data/findings.xlsx   — color-coded Excel report

Usage:
    python analyze.py
    python analyze.py --claude     # skip mode prompt
    python analyze.py --semantic
    python analyze.py --tfidf
"""

import csv
import json
import os
import pickle
import sys
import textwrap
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

# ── Config ────────────────────────────────────────────────────────────────────

FAMILY       = None   # NIST family to analyze: "ac", "ia", "si", etc. None = all
MAX_CONTROLS = None   # Cap for quick tests. None = full baseline
TOP_K        = 5      # Policy chunks retrieved per control

# Thresholds
SEMANTIC_COVERED = 0.52   # sentence-transformer cosine similarity
SEMANTIC_PARTIAL = 0.38
TFIDF_COVERED    = 0.18
TFIDF_PARTIAL    = 0.08

# ── Paths ─────────────────────────────────────────────────────────────────────

DATA_DIR  = Path("data")
INDEX_DIR = Path("data/index")

# ── Mode constants ────────────────────────────────────────────────────────────

MODE_CLAUDE   = "claude"
MODE_SEMANTIC = "semantic"
MODE_TFIDF    = "tfidf"

# ── Mode detection & selection ────────────────────────────────────────────────

def _has_semantic():
    if not (INDEX_DIR / "embeddings.npy").exists():
        return False
    try:
        import sentence_transformers  # noqa: F401
        return True
    except ImportError:
        return False


def _has_tfidf():
    return (INDEX_DIR / "vectorizer.pkl").exists()


def choose_mode() -> str:
    if "--claude"   in sys.argv: return MODE_CLAUDE
    if "--semantic" in sys.argv: return MODE_SEMANTIC
    if "--tfidf"    in sys.argv: return MODE_TFIDF

    has_key      = bool(os.getenv("ANTHROPIC_API_KEY"))
    has_semantic = _has_semantic()
    has_tfidf    = _has_tfidf()

    options = []
    key_note = "" if has_key else "  ⚠  no API key detected"
    options.append((MODE_CLAUDE,   f"Claude — most accurate{key_note}"))
    if has_semantic:
        options.append((MODE_SEMANTIC, "Semantic — sentence-transformers  (recommended)"))
    if has_tfidf:
        options.append((MODE_TFIDF,    "TF-IDF — keyword matching  (legacy fallback)"))

    if not has_semantic and not has_tfidf:
        print("\n✗ No index found. Run embed.py (or embed_simple.py) first.")
        sys.exit(1)

    print("\n┌─────────────────────────────────────────────────┐")
    print("│         Choose your scoring mode                │")
    print("├─────────────────────────────────────────────────┤")
    for i, (_, label) in enumerate(options, 1):
        print(f"│  {i} — {label:<44}│")
    print("└─────────────────────────────────────────────────┘")

    while True:
        raw = input(f"\nEnter 1-{len(options)}: ").strip()
        try:
            idx = int(raw) - 1
        except ValueError:
            print(f"Please enter a number between 1 and {len(options)}.")
            continue
        if not (0 <= idx < len(options)):
            print(f"Please enter a number between 1 and {len(options)}.")
            continue
        mode = options[idx][0]
        if mode == MODE_CLAUDE and not has_key:
            key = input("Paste your ANTHROPIC_API_KEY: ").strip()
            if key:
                os.environ["ANTHROPIC_API_KEY"] = key
            else:
                print("No key entered — falling back to semantic mode.")
                mode = MODE_SEMANTIC if has_semantic else MODE_TFIDF
        return mode

# ── Index loading ─────────────────────────────────────────────────────────────

def load_index(mode: str) -> dict:
    """
    Returns a backend dict:
      type      — "semantic" | "tfidf"
      policies  — list of policy chunk dicts
      + mode-specific keys (embeddings+model  or  vec+P)
    """
    if not INDEX_DIR.exists():
        print("✗ Index not found. Run embed.py first.")
        sys.exit(1)

    with open(INDEX_DIR / "policies.json") as f:
        policies = json.load(f)

    if mode in (MODE_CLAUDE, MODE_SEMANTIC):
        emb_path = INDEX_DIR / "embeddings.npy"
        if not emb_path.exists():
            print("✗ Semantic embeddings not found. Run embed.py first.")
            sys.exit(1)
        embeddings = np.load(emb_path)
        model_name = "all-MiniLM-L6-v2"
        mn_path    = INDEX_DIR / "model_name.txt"
        if mn_path.exists():
            model_name = mn_path.read_text().strip()
        from sentence_transformers import SentenceTransformer
        print(f"Loading embedding model ({model_name})...")
        model = SentenceTransformer(model_name)
        return {"type": MODE_SEMANTIC, "policies": policies,
                "model": model, "embeddings": embeddings}
    else:
        with open(INDEX_DIR / "vectorizer.pkl", "rb") as f:
            vec = pickle.load(f)
        with open(INDEX_DIR / "policy_matrix.pkl", "rb") as f:
            P = pickle.load(f)
        return {"type": MODE_TFIDF, "policies": policies, "vec": vec, "P": P}


def load_controls_and_meta() -> tuple[list, str, str]:
    with open(DATA_DIR / "framework_controls.json") as f:
        controls = json.load(f)

    corpus_name = "Policy Documents"
    baseline    = "ALL"
    meta_path   = DATA_DIR / "policy_meta.json"
    if meta_path.exists():
        with open(meta_path) as f:
            meta        = json.load(f)
            corpus_name = meta.get("corpus_name", corpus_name)
            baseline    = meta.get("baseline",    baseline)

    return controls, corpus_name, baseline

# ── Retrieval ─────────────────────────────────────────────────────────────────

def retrieve(backend: dict, query_text: str) -> list:
    if backend["type"] == MODE_SEMANTIC:
        q      = backend["model"].encode([query_text], normalize_embeddings=True)
        scores = (q @ backend["embeddings"].T)[0]
    else:
        q      = backend["vec"].transform([query_text])
        scores = cosine_similarity(q, backend["P"])[0]

    top_idx = np.argsort(scores)[::-1][:TOP_K]
    return [{"score": round(float(scores[i]), 4), "chunk": backend["policies"][i]}
            for i in top_idx]

# ── Scoring ───────────────────────────────────────────────────────────────────

def semantic_score(top_score: float, top_chunk: dict) -> tuple:
    if top_score >= SEMANTIC_COVERED:
        return ("documented",
                "Policy language found that addresses this control.",
                top_chunk["source"] + " — " + top_chunk["heading"])
    if top_score >= SEMANTIC_PARTIAL:
        return ("partial",
                "Related policy language found; control may not be fully documented.",
                top_chunk["source"] + " — " + top_chunk["heading"])
    return ("undocumented", "No policy documentation found for this control.", "none")


def tfidf_score(top_score: float, top_chunk: dict) -> tuple:
    if top_score >= TFIDF_COVERED:
        return ("documented",
                "Policy language found that addresses this control.",
                top_chunk["source"] + " — " + top_chunk["heading"])
    if top_score >= TFIDF_PARTIAL:
        return ("partial",
                "Related policy language found; control may not be fully documented.",
                top_chunk["source"] + " — " + top_chunk["heading"])
    return ("undocumented", "No policy documentation found for this control.", "none")


def claude_score(control: dict, retrieved: list) -> tuple:
    import anthropic

    context = "\n\n".join(
        f"[{i+1}] {r['chunk']['source']} — {r['chunk']['heading']}\n"
        f"{r['chunk']['text'][:600]}"
        for i, r in enumerate(retrieved)
    )
    prompt = f"""You are reviewing policy documentation for compliance coverage.

Control ID: {control['id']}
Control title: {control['title']}
Control requirement: {control['statement'][:500]}

Policy documentation retrieved from the org's policy corpus:
{context}

Does the policy documentation above address the requirements of this control?
Consider only what is written in the policy text — not whether the control
is actually implemented or whether evidence exists.

Reply in this exact format (3 lines, nothing else):
VERDICT: documented | partial | undocumented
REASON: one sentence explanation
CITATION: policy section name, or "none"
"""
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=120,
        messages=[{"role": "user", "content": prompt}],
    )
    verdict, reason, citation = "undocumented", "", "none"
    for line in msg.content[0].text.strip().splitlines():
        if line.startswith("VERDICT:"):
            v = line.split(":", 1)[1].strip().lower()
            if v in ("documented", "partial", "undocumented"):
                verdict = v
        elif line.startswith("REASON:"):
            reason = line.split(":", 1)[1].strip()
        elif line.startswith("CITATION:"):
            citation = line.split(":", 1)[1].strip()
    return verdict, reason, citation


def score(mode: str, backend: dict, control: dict, retrieved: list) -> tuple:
    top_score = retrieved[0]["score"] if retrieved else 0.0
    top_chunk = retrieved[0]["chunk"] if retrieved else {}
    if mode == MODE_CLAUDE:
        return claude_score(control, retrieved)
    if mode == MODE_SEMANTIC:
        return semantic_score(top_score, top_chunk)
    return tfidf_score(top_score, top_chunk)

# ── Output formatting ─────────────────────────────────────────────────────────

ICON  = {"documented": "✅", "partial": "⚠️ ", "undocumented": "❌"}
COLOR = {"documented": "\033[92m", "partial": "\033[93m", "undocumented": "\033[91m"}
RESET = "\033[0m"


def wrap(text, indent="    "):
    return textwrap.fill(text, width=70, initial_indent=indent,
                         subsequent_indent=indent)


def print_finding(control, verdict, reason, citation, top_score):
    c = COLOR.get(verdict, "")
    print(f"\n{c}{'─'*58}{RESET}")
    print(f"{ICON[verdict]}  {c}{verdict.upper():8}{RESET}  "
          f"{control['id']:10}  {control['title']}")
    if reason:
        print(wrap(f"Reason: {reason}"))
    if citation and citation.lower() != "none":
        print(wrap(f"Citation: {citation}"))
    if top_score > 0:
        print(f"    Similarity: {top_score:.3f}")


def print_summary(findings: list, mode_label: str):
    counts = defaultdict(int)
    for f in findings:
        counts[f["verdict"]] += 1
    total = len(findings)

    print(f"\n{'═'*58}")
    print(f"POLICY DOCUMENTATION SUMMARY  ({mode_label})")
    print(f"{'═'*58}")
    print(f"  Total controls checked : {total}")
    print(f"  ✅ Documented   : {counts['documented']:>4}  "
          f"({100*counts['documented']//total if total else 0}%)")
    print(f"  ⚠️  Partial      : {counts['partial']:>4}  "
          f"({100*counts['partial']//total if total else 0}%)")
    print(f"  ❌ Undocumented : {counts['undocumented']:>4}  "
          f"({100*counts['undocumented']//total if total else 0}%)")
    print(f"\n  NOTE: 'Documented' means policy text addresses the control.")
    print(f"  It does NOT mean the control is implemented or evidenced.")

    undocumented = [f for f in findings if f["verdict"] == "undocumented"]
    if undocumented:
        print(f"\nControls with no policy documentation ({len(undocumented)}):")
        for f in undocumented[:5]:
            print(f"  ❌  {f['control_id']:10}  {f['title']}")
        if len(undocumented) > 5:
            print(f"  ... and {len(undocumented)-5} more")


def print_family_breakdown(findings: list):
    by_family: dict[str, dict] = {}
    for f in findings:
        fam = f.get("family", "Unknown")
        if fam not in by_family:
            by_family[fam] = {"covered": 0, "partial": 0, "missing": 0, "total": 0}
        by_family[fam][f["verdict"]] += 1
        by_family[fam]["total"]      += 1

    if not by_family:
        return

    print(f"\n{'─'*58}")
    print("Coverage by NIST family")
    print(f"{'─'*58}")
    print(f"  {'Family':<40} {'OK':>4} {'~':>4} {'✗':>4}  Score")
    print(f"  {'─'*40}  {'─'*4} {'─'*4} {'─'*4}  {'─'*5}")

    for fam in sorted(by_family.keys()):
        c     = by_family[fam]
        total = c["total"]
        pct   = (c["covered"] + 0.5 * c["partial"]) / total * 100 if total else 0
        bar   = "█" * int(pct / 10) + "░" * (10 - int(pct / 10))
        print(f"  {fam:<40} {c['covered']:>4} {c['partial']:>4} {c['missing']:>4}  "
              f"{pct:>4.0f}%  {bar}")

# ── Export ────────────────────────────────────────────────────────────────────

def save_csv(findings: list, path: Path):
    fields = ["control_id", "family", "title", "verdict", "reason", "citation", "top_score"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(findings)
    print(f"✓ CSV  saved → {path}")


def save_excel(findings: list, path: Path, mode_label: str, corpus_name: str, baseline: str):
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        return  # openpyxl not installed — CSV is enough

    wb = openpyxl.Workbook()

    # ── Sheet 1: Summary ──────────────────────────────────────────────────────
    ws = wb.active
    ws.title = "Summary"
    counts = defaultdict(int)
    by_family: dict[str, dict] = {}
    for f in findings:
        counts[f["verdict"]] += 1
        fam = f.get("family", "Unknown")
        if fam not in by_family:
            by_family[fam] = {"covered": 0, "partial": 0, "missing": 0}
        by_family[fam][f["verdict"]] += 1

    total = len(findings)
    ws.append(["NIST Policy Documentation Coverage Report"])
    ws.append(["Scoring mode", mode_label])
    ws.append(["Policy corpus", corpus_name])
    ws.append(["Baseline", baseline])
    ws.append([])
    ws.append(["DISCLAIMER: This report measures policy DOCUMENTATION coverage only."])
    ws.append(["It does NOT assess whether controls are implemented,"])
    ws.append(["operating effectively, or supported by audit evidence."])
    ws.append([])
    ws.append(["Verdict", "Count", "Percent"])
    for verdict in ("documented", "partial", "undocumented"):
        pct = f"{100*counts[verdict]//total}%" if total else "0%"
        ws.append([verdict.title(), counts[verdict], pct])
    ws.append([])
    ws.append(["NIST Family", "Covered", "Partial", "Missing", "Score"])
    for fam in sorted(by_family.keys()):
        c   = by_family[fam]
        tot = c["covered"] + c["partial"] + c["missing"]
        pct = f"{(c['covered'] + 0.5*c['partial'])/tot*100:.0f}%" if tot else "0%"
        ws.append([fam, c["covered"], c["partial"], c["missing"], pct])
    ws.column_dimensions["A"].width = 48

    # ── Sheet 2: Findings ─────────────────────────────────────────────────────
    ws2 = wb.create_sheet("Findings")
    headers = ["Control ID", "Family", "Title", "Verdict", "Reason", "Citation", "Score"]
    ws2.append(headers)
    hdr_font = Font(bold=True)
    for cell in ws2[1]:
        cell.font = hdr_font

    fill_map = {
        "documented":   PatternFill("solid", fgColor="C6EFCE"),
        "partial":      PatternFill("solid", fgColor="FFEB9C"),
        "undocumented": PatternFill("solid", fgColor="FFC7CE"),
    }
    for f in findings:
        row = [f["control_id"], f.get("family",""), f["title"],
               f["verdict"].title(), f["reason"], f["citation"],
               f["top_score"]]
        ws2.append(row)
        fill = fill_map.get(f["verdict"])
        if fill:
            for cell in ws2[ws2.max_row]:
                cell.fill = fill

    for col, width in zip("ABCDEFG", [12, 40, 40, 10, 60, 50, 8]):
        ws2.column_dimensions[col].width = width

    wb.save(path)
    print(f"✓ Excel saved → {path}")

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    mode       = choose_mode()
    mode_label = {"claude": "Claude", "semantic": "Semantic", "tfidf": "TF-IDF"}[mode]

    backend               = load_index(mode)
    controls, corpus_name, baseline = load_controls_and_meta()

    if FAMILY:
        controls = [c for c in controls if c["family_id"] == FAMILY]
    controls = [c for c in controls if "." not in c["id"]]
    if MAX_CONTROLS:
        controls = controls[:MAX_CONTROLS]

    print(f"\n{'='*58}")
    print(f"NIST Policy Documentation Coverage Checker")
    print(f"{'='*58}")
    print(f"  Scoring   : {mode_label}")
    print(f"  Framework : NIST SP 800-53 Rev 5  [{baseline} baseline]")
    print(f"  Policy    : {corpus_name}")
    print(f"  Family    : {FAMILY.upper() if FAMILY else 'ALL'}")
    print(f"  Controls  : {len(controls)}")
    print(f"{'='*58}")
    print(f"  ⚠  This tool checks policy DOCUMENTATION only.")
    print(f"     It does not assess implementation or audit readiness.")
    print(f"{'='*58}\n")

    if mode == MODE_CLAUDE:
        print("  Claude mode: each control = 1 API call. "
              f"Estimated ~{len(controls)} calls.\n")

    findings = []
    for ctrl in controls:
        retrieved             = retrieve(backend, ctrl["text"])
        verdict, reason, cit  = score(mode, backend, ctrl, retrieved)
        top_score             = retrieved[0]["score"] if retrieved else 0.0

        print_finding(ctrl, verdict, reason, cit, top_score)

        findings.append({
            "control_id": ctrl["id"],
            "family":     ctrl["family"],
            "title":      ctrl["title"],
            "verdict":    verdict,
            "reason":     reason,
            "citation":   cit,
            "top_score":  top_score,
        })

    print_summary(findings, mode_label)
    print_family_breakdown(findings)

    json_out  = DATA_DIR / "findings.json"
    csv_out   = DATA_DIR / "findings.csv"
    excel_out = DATA_DIR / "findings.xlsx"

    with open(json_out, "w") as f:
        json.dump(findings, f, indent=2)
    print(f"\n✓ JSON saved → {json_out}")

    save_csv(findings, csv_out)
    save_excel(findings, excel_out, mode_label, corpus_name, baseline)


if __name__ == "__main__":
    main()
