"""
Compliance RAG — Dataset Ingestion Script
==========================================
Downloads and parses two datasets:

  FRAMEWORK INDEX  — NIST SP 800-53 Rev 5 (OSCAL JSON)
                     1,000+ security controls, structured by family

  POLICY INDEX     — Your choice at startup:
    Option 1 — CISA ScubaGear Baselines (demo, auto-downloaded)
    Option 2 — Your own company docs (.txt, .md, .pdf — local or URL)

Output: data/
  framework_controls.json   — one record per NIST control
  policy_chunks.json        — one record per policy section
  policy_meta.json          — corpus metadata (name, source type)
  ingestion_summary.json    — counts and sample records

Usage:
  python ingest.py
"""

import json
import re
import time
import os
from pathlib import Path
from typing import Optional

import requests
from tqdm import tqdm

# ── Config ────────────────────────────────────────────────────────────────────

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

NIST_JSON_URL = (
    "https://raw.githubusercontent.com/usnistgov/oscal-content/main"
    "/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_catalog.json"
)

SCUBA_BASELINES = {
    "aad":        "https://raw.githubusercontent.com/cisagov/ScubaGear/main/PowerShell/ScubaGear/baselines/aad.md",
    "exo":        "https://raw.githubusercontent.com/cisagov/ScubaGear/main/PowerShell/ScubaGear/baselines/exo.md",
    "teams":      "https://raw.githubusercontent.com/cisagov/ScubaGear/main/PowerShell/ScubaGear/baselines/teams.md",
    "sharepoint": "https://raw.githubusercontent.com/cisagov/ScubaGear/main/PowerShell/ScubaGear/baselines/sharepoint.md",
    "defender":   "https://raw.githubusercontent.com/cisagov/ScubaGear/main/PowerShell/ScubaGear/baselines/defender.md",
}

INCLUDE_FAMILIES = None  # None = all families
MAX_PER_FAMILY   = None  # None = all controls per family

BASELINE_URLS = {
    "low":      "https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_LOW-baseline_profile.json",
    "moderate": "https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_MODERATE-baseline_profile.json",
    "high":     "https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_HIGH-baseline_profile.json",
}

# ── Generic helpers ───────────────────────────────────────────────────────────

def fetch(url: str, retries: int = 3) -> Optional[str]:
    for attempt in range(retries):
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            return r.text
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
            else:
                print(f"  ✗ Failed to fetch {url}: {e}")
                return None


def fetch_binary(url: str, retries: int = 3) -> Optional[bytes]:
    for attempt in range(retries):
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            return r.content
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
            else:
                print(f"  ✗ Failed to fetch {url}: {e}")
                return None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# ── NIST SP 800-53 ingestion ──────────────────────────────────────────────────

def extract_prose(parts: list, depth: int = 0) -> str:
    lines = []
    for part in parts:
        prose = part.get("prose", "") or ""
        prose = re.sub(r"\{\{.*?\}\}", "[PARAM]", prose)
        if prose.strip():
            lines.append(prose.strip())
        sub = part.get("parts", [])
        if sub:
            lines.extend(extract_prose(sub, depth + 1))
    return " ".join(lines)


def resolve_params(text: str, params: list) -> str:
    for param in params:
        label = param.get("label") or ""
        if label:
            text = text.replace("[PARAM]", f"[{label}]", 1)
    return text


def ingest_nist() -> list[dict]:
    print("\n[1/2] Fetching NIST SP 800-53 Rev 5...")
    raw = fetch(NIST_JSON_URL)
    if not raw:
        return []

    data    = json.loads(raw)
    catalog = data["catalog"]
    groups  = catalog.get("groups", [])

    controls, skipped = [], 0

    for group in tqdm(groups, desc="  Parsing families"):
        family_id   = group.get("id", "")
        family_name = group.get("title", "")

        if INCLUDE_FAMILIES and family_id not in INCLUDE_FAMILIES:
            continue

        family_controls = group.get("controls", [])
        if MAX_PER_FAMILY:
            family_controls = family_controls[:MAX_PER_FAMILY]

        for ctrl in family_controls:
            ctrl_id = ctrl.get("id", "")
            title   = ctrl.get("title", "")
            params  = ctrl.get("params", [])
            parts   = ctrl.get("parts", [])

            statement_parts = [p for p in parts if p.get("name") == "statement"]
            guidance_parts  = [p for p in parts if p.get("name") == "guidance"]

            statement = resolve_params(extract_prose(statement_parts), params)
            guidance  = extract_prose(guidance_parts)

            if not statement.strip():
                skipped += 1
                continue

            text = f"{title}. {statement}"
            if guidance:
                text += f" Guidance: {guidance}"

            controls.append({
                "id":         ctrl_id,
                "family_id":  family_id,
                "family":     family_name,
                "title":      title,
                "statement":  statement,
                "guidance":   guidance,
                "text":       text.strip(),
                "source":     "NIST SP 800-53 Rev 5",
                "chunk_type": "framework_control",
            })

            for enh in ctrl.get("controls", []):
                e_id    = enh.get("id", "")
                e_title = enh.get("title", "")
                e_parts = enh.get("parts", [])
                e_params = enh.get("params", [])
                e_stmt  = resolve_params(
                    extract_prose([p for p in e_parts if p.get("name") == "statement"]),
                    e_params,
                )
                if e_stmt.strip():
                    controls.append({
                        "id":         e_id,
                        "family_id":  family_id,
                        "family":     family_name,
                        "title":      f"{title} — {e_title}",
                        "statement":  e_stmt,
                        "guidance":   "",
                        "text":       f"{title} | {e_title}. {e_stmt}".strip(),
                        "source":     "NIST SP 800-53 Rev 5",
                        "chunk_type": "framework_control_enhancement",
                    })

    print(f"  ✓ Parsed {len(controls)} controls ({skipped} skipped — no prose)")
    return controls


# ── CISA ScubaGear policy ingestion (demo) ────────────────────────────────────

def parse_markdown_sections(md: str, source_name: str) -> list[dict]:
    chunks = []
    sections = re.split(r"\n(?=## )", md)

    for section in sections:
        section = section.strip()
        if not section:
            continue

        heading_match = re.match(r"^#{1,4} (.+)", section)
        heading = heading_match.group(1).strip() if heading_match else "Preamble"

        body = re.sub(r"<!--.*?-->", "", section, flags=re.DOTALL)
        body = re.sub(r"\n{3,}", "\n\n", body).strip()

        if len(body) < 80:
            continue

        if len(body) > 1200:
            sub_sections = re.split(r"\n(?=### )", body)
            for sub in sub_sections:
                sub = sub.strip()
                if len(sub) < 80:
                    continue
                sh_match   = re.match(r"^#{1,4} (.+)", sub)
                sub_heading = sh_match.group(1).strip() if sh_match else heading
                chunk_id    = _slug(sub_heading)
                chunks.append({
                    "id":         f"{source_name}-{chunk_id}",
                    "heading":    sub_heading,
                    "text":       sub,
                    "source":     f"ScubaGear {source_name.upper()} Baseline",
                    "chunk_type": "policy_section",
                })
        else:
            chunks.append({
                "id":         f"{source_name}-{_slug(heading)}",
                "heading":    heading,
                "text":       body,
                "source":     f"ScubaGear {source_name.upper()} Baseline",
                "chunk_type": "policy_section",
            })

    return chunks


def ingest_policies() -> list[dict]:
    print("\n[2/2] Fetching CISA ScubaGear policy baselines...")
    all_chunks = []

    for name, url in tqdm(SCUBA_BASELINES.items(), desc="  Downloading baselines"):
        raw = fetch(url)
        if not raw:
            continue
        chunks = parse_markdown_sections(raw, name)
        print(f"  ✓ {name.upper()}: {len(chunks)} sections")
        all_chunks.extend(chunks)

    print(f"  ✓ Total policy chunks: {len(all_chunks)}")
    return all_chunks


# ── Custom policy ingestion ───────────────────────────────────────────────────

def parse_txt(text: str, source_name: str) -> list[dict]:
    """Split plain text into ~800-char paragraph chunks."""
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if len(p.strip()) >= 80]
    chunks, current, chunk_num = [], "", 0

    for para in paragraphs:
        if len(current) + len(para) > 800 and current:
            chunk_num += 1
            chunks.append({
                "id":         f"{_slug(source_name)}-chunk-{chunk_num}",
                "heading":    f"{source_name} (part {chunk_num})",
                "text":       current.strip(),
                "source":     source_name,
                "chunk_type": "policy_section",
            })
            current = para
        else:
            current = (current + "\n\n" + para).strip()

    if current:
        chunk_num += 1
        chunks.append({
            "id":         f"{_slug(source_name)}-chunk-{chunk_num}",
            "heading":    f"{source_name} (part {chunk_num})",
            "text":       current.strip(),
            "source":     source_name,
            "chunk_type": "policy_section",
        })
    return chunks


def parse_pdf(source, source_name: str) -> list[dict]:
    """Extract and chunk text from a PDF. source can be a file path (str) or bytes."""
    import io
    import pdfplumber

    chunks, current, current_start = [], "", 1
    fp = io.BytesIO(source) if isinstance(source, bytes) else source

    with pdfplumber.open(fp) as pdf:
        total = len(pdf.pages)
        for i, page in enumerate(pdf.pages, 1):
            page_text = (page.extract_text() or "").strip()
            if not page_text:
                continue
            current = (current + "\n\n" + page_text).strip()

            if (i - current_start + 1) >= 3 or i == total:
                if len(current) >= 80:
                    label = f"p{current_start}" if current_start == i else f"p{current_start}-{i}"
                    chunks.append({
                        "id":         f"{_slug(source_name)}-{label}",
                        "heading":    f"{source_name} ({label})",
                        "text":       current,
                        "source":     source_name,
                        "chunk_type": "policy_section",
                    })
                current, current_start = "", i + 1

    return chunks


def load_custom_doc(name: str, path_or_url: str) -> list[dict]:
    """Load one document from a local path or URL and return chunks."""
    is_url = path_or_url.startswith(("http://", "https://"))

    if is_url:
        print(f"  Downloading {path_or_url} ...")
        if path_or_url.lower().endswith(".pdf"):
            content = fetch_binary(path_or_url)
            return parse_pdf(content, name) if content else []
        raw = fetch(path_or_url)
        if not raw:
            return []
        if re.search(r"^#{1,4} ", raw, re.MULTILINE):
            return parse_markdown_sections(raw, _slug(name))
        return parse_txt(raw, name)
    else:
        path = Path(path_or_url)
        if not path.exists():
            print(f"  ✗ File not found: {path_or_url}")
            return []
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            print(f"  Parsing PDF: {path.name} ...")
            return parse_pdf(str(path), name)
        raw = path.read_text(encoding="utf-8", errors="replace")
        print(f"  Parsing {suffix or '.txt'}: {path.name} ...")
        if suffix == ".md" or re.search(r"^#{1,4} ", raw, re.MULTILINE):
            return parse_markdown_sections(raw, _slug(name))
        return parse_txt(raw, name)


def fetch_baseline_ids(level: str) -> Optional[set]:
    """Return the set of control IDs for a baseline level, or None for ALL."""
    if level == "all":
        return None
    raw = fetch(BASELINE_URLS[level])
    if not raw:
        print(f"  ✗ Could not fetch {level.upper()} baseline — using ALL controls.")
        return None
    profile = json.loads(raw).get("profile", {})
    ids = set()
    for imp in profile.get("imports", []):
        for ic in imp.get("include-controls", []):
            for cid in ic.get("with-ids", []):
                ids.add(cid.lower())
    return ids


def choose_baseline() -> tuple[str, Optional[set]]:
    """Prompt user to choose a NIST baseline. Returns (label, id_set_or_None)."""
    print("\n┌─────────────────────────────────────────────────┐")
    print("│      Choose NIST 800-53 control baseline        │")
    print("├─────────────────────────────────────────────────┤")
    print("│  1 — LOW       (~60 controls)                   │")
    print("│  2 — MODERATE  (~260 controls)  ← most orgs     │")
    print("│  3 — HIGH      (~340 controls)                  │")
    print("│  4 — ALL       (1,016 controls)                 │")
    print("└─────────────────────────────────────────────────┘")
    mapping = {"1": "low", "2": "moderate", "3": "high", "4": "all"}
    while True:
        choice = input("\nEnter 1-4: ").strip()
        if choice in mapping:
            level = mapping[choice]
            if level != "all":
                print(f"  Fetching {level.upper()} baseline profile...")
            ids   = fetch_baseline_ids(level)
            label = level.upper()
            if ids:
                print(f"  ✓ {label} baseline: {len(ids)} control IDs loaded")
            return label, ids
        print("Please enter 1, 2, 3, or 4.")


def choose_policy_source() -> str:
    """Interactive prompt. Returns 'demo' or 'custom'."""
    print("\n┌─────────────────────────────────────────────────┐")
    print("│         Choose your policy corpus               │")
    print("├─────────────────────────────────────────────────┤")
    print("│  1 — Demo  (CISA ScubaGear M365 baselines)      │")
    print("│      Downloads 5 public policy docs.            │")
    print("│      Good for trying the pipeline.              │")
    print("│                                                 │")
    print("│  2 — Custom  (your company's policy docs)       │")
    print("│      Point to local files (.txt .md .pdf)       │")
    print("│      or paste a URL to any of those formats.    │")
    print("└─────────────────────────────────────────────────┘")
    while True:
        choice = input("\nEnter 1 or 2: ").strip()
        if choice == "1":
            return "demo"
        if choice == "2":
            return "custom"
        print("Please enter 1 or 2.")


def collect_custom_sources() -> list[tuple[str, str]]:
    """Collect file paths / URLs from the user. Returns [(label, path_or_url), ...]."""
    sources = []
    print("\nEnter a local file path or URL for each policy document.")
    print("Supported: .txt  .md  .pdf  (local or remote URL)")
    print("Press Enter on an empty line when finished.\n")

    while True:
        entry = input(f"  Source {len(sources)+1} path/URL (or Enter to finish): ").strip()
        if not entry:
            if sources:
                break
            print("  Enter at least one source.")
            continue
        if entry.startswith("http"):
            default_name = entry.rstrip("/").split("/")[-1].rsplit(".", 1)[0]
        else:
            default_name = Path(entry).stem
        label = input(f"  Label for this doc [{default_name}]: ").strip() or default_name
        sources.append((label, entry))
        print(f"  ✓ Added: {label}\n")

    return sources


def ingest_custom_policies(sources: list[tuple[str, str]]) -> list[dict]:
    print("\n[2/2] Loading company policy documents...")
    all_chunks = []
    for name, path_or_url in sources:
        chunks = load_custom_doc(name, path_or_url)
        if chunks:
            print(f"  ✓ {name}: {len(chunks)} sections")
            all_chunks.extend(chunks)
        else:
            print(f"  ✗ {name}: no content extracted")
    print(f"  ✓ Total policy chunks: {len(all_chunks)}")
    return all_chunks


# ── Save & summarise ──────────────────────────────────────────────────────────

def save(controls: list[dict], policies: list[dict], corpus_name: str, source_type: str, baseline: str = "ALL"):
    fw_path = DATA_DIR / "framework_controls.json"
    po_path = DATA_DIR / "policy_chunks.json"
    sm_path = DATA_DIR / "ingestion_summary.json"
    me_path = DATA_DIR / "policy_meta.json"

    with open(fw_path, "w") as f:
        json.dump(controls, f, indent=2)
    with open(po_path, "w") as f:
        json.dump(policies, f, indent=2)

    families = {}
    for c in controls:
        fid = c["family_id"]
        families[fid] = families.get(fid, 0) + 1

    sources = {}
    for p in policies:
        src = p["source"]
        sources[src] = sources.get(src, 0) + 1

    summary = {
        "framework_controls": {
            "total":     len(controls),
            "by_family": families,
            "sample":    controls[:2] if controls else [],
        },
        "policy_chunks": {
            "total":     len(policies),
            "by_source": sources,
            "sample":    policies[:2] if policies else [],
        },
    }
    with open(sm_path, "w") as f:
        json.dump(summary, f, indent=2)

    meta = {
        "corpus_name": corpus_name,
        "source_type": source_type,
        "baseline":    baseline,
        "sources":     list(sources.keys()),
    }
    with open(me_path, "w") as f:
        json.dump(meta, f, indent=2)

    print(f"\n✓ Saved:")
    print(f"  {fw_path}  ({len(controls)} controls)")
    print(f"  {po_path}  ({len(policies)} chunks)")
    print(f"  {sm_path}")
    print(f"  {me_path}  (corpus: {corpus_name})")


def print_summary(controls: list[dict], policies: list[dict], corpus_name: str):
    print("\n" + "─" * 56)
    print("INGESTION SUMMARY")
    print("─" * 56)

    print(f"\nFRAMEWORK INDEX  →  {len(controls)} controls")
    families = {}
    for c in controls:
        families[c["family"]] = families.get(c["family"], 0) + 1
    for fam, count in sorted(families.items(), key=lambda x: -x[1])[:8]:
        print(f"  {count:>4}  {fam}")
    if len(families) > 8:
        print(f"  ...and {len(families)-8} more families")

    print(f"\nPOLICY INDEX  →  {len(policies)} sections  [{corpus_name}]")
    sources = {}
    for p in policies:
        sources[p["source"]] = sources.get(p["source"], 0) + 1
    for src, count in sorted(sources.items()):
        print(f"  {count:>4}  {src}")

    if controls:
        c = controls[5]
        print(f"\nSAMPLE CONTROL:")
        print(f"  ID:        {c['id']}")
        print(f"  Title:     {c['title']}")
        print(f"  Statement: {c['statement'][:160]}...")

    if policies:
        p = policies[3]
        print(f"\nSAMPLE POLICY CHUNK:")
        print(f"  ID:      {p['id']}")
        print(f"  Heading: {p['heading']}")
        print(f"  Text:    {p['text'][:160]}...")

    print("\n" + "─" * 56)
    print("Next step: run embed_simple.py then analyze.py")
    print("  python embed_simple.py")
    print("─" * 56)


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 56)
    print("Compliance RAG — Ingestion Pipeline")
    print("=" * 56)

    controls = ingest_nist()

    baseline_label, baseline_ids = choose_baseline()
    if baseline_ids:
        before   = len(controls)
        controls = [c for c in controls if c["id"] in baseline_ids]
        print(f"  Filtered to {baseline_label} baseline: {len(controls)} controls (from {before})")

    source_type = choose_policy_source()

    if source_type == "demo":
        policies    = ingest_policies()
        corpus_name = "CISA ScubaGear Baselines"
    else:
        custom_sources = collect_custom_sources()
        policies       = ingest_custom_policies(custom_sources)
        corpus_name    = "Company Policy Documents"

    if not controls and not policies:
        print("\n✗ No data fetched. Check network connectivity.")
        exit(1)

    save(controls, policies, corpus_name, source_type, baseline_label)
    print_summary(controls, policies, corpus_name)
