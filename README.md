# NIST Policy Documentation Coverage Checker

> Find which NIST SP 800-53 controls your policy documents address — and which ones you haven't written policy for yet.

---

## What this tool does — and what it does not

**It does:** scan your policy documents and tell you which NIST controls have policy language written for them, which are partially addressed, and which have nothing at all.

**It does not:** tell you whether those controls are actually implemented, whether the implementation works, or whether you would pass an audit.

```
✅  DOCUMENTED    ac-17  Remote Access
    Policy language found that addresses this control.
    Citation: Access Control Policy — 5. Remote Access Standards

⚠️   PARTIAL       ac-2   Account Management
    Related policy language found; control may not be fully documented.
    Citation: Access Control Policy — 3. Privileged Accounts

❌  UNDOCUMENTED  ac-5   Separation of Duties
    No policy documentation found for this control.
```

Policy documentation is the **first step** in a compliance program. Implementation, testing, and evidence collection are separate steps that this tool does not assess.

---

## The Business Case

### The problem

Writing and maintaining a NIST SP 800-53 policy set is a prerequisite for FedRAMP, FISMA, and most enterprise security programs. The MODERATE baseline covers ~260 controls across 18 families — Access Control, Incident Response, Contingency Planning, and more. Most organisations do not know which controls they have policy coverage for and which they have never addressed.

The standard approach is manual: a compliance analyst reads each control, searches through policy documents, and makes a judgment call — one by one. At 15–30 minutes per control, a MODERATE baseline assessment takes **65–130 hours of analyst time**. That is 2–3 weeks before any policy writing begins.

### What this tool replaces

The mechanical lookup phase. Instead of a human searching policy docs for each control, this tool retrieves the most relevant policy sections semantically (meaning-aware, not keyword-only) and scores whether each control is documented. An analyst still reviews and makes final calls — but they start from a prioritised list, not a blank spreadsheet.

### Who it is for

| Role | Use case |
|---|---|
| Compliance engineer | Identify which NIST controls need new policy written before an assessment |
| GRC team | Track policy documentation coverage as the policy set evolves |
| Security team | Scope the policy writing effort before pursuing FedRAMP or FISMA |
| MSSP / consultant | Rapid first-pass policy gap analysis for a new client |

### What it is not for

| Claim | True? |
|---|---|
| "Our policy covers this control" | Partially — policy text exists, but coverage quality needs human review |
| "We are compliant with NIST MODERATE" | No — compliance requires implemented controls, evidence, and testing |
| "We are ready for an audit" | No — this tool does not assess implementation or evidence |

---

## When RAG is — and isn't — needed here

RAG adds complexity. It is worth being honest about when it earns that complexity.

### What RAG does in this project

For each NIST control, the pipeline retrieves the top-5 most similar policy chunks from your corpus, then scores the control against only those chunks. The core risk is a **retrieval miss**: the relevant policy section does not rank in the top-5, so a control gets marked undocumented even though your policy covers it. In compliance that is a false negative — the worst kind of error.

### The simpler alternative

A typical company policy corpus is 5–20 documents, 20–100 pages total. Claude's context window is 200,000 tokens. For most organisations you could skip retrieval entirely:

```
Here are all our policy documents: [paste everything]
Here are the 260 NIST MODERATE controls.
For each: documented / partial / undocumented + reason + citation.
```

One API call instead of 260. More accurate because Claude sees the full picture. Simpler because there is no embedding or indexing step.

### So why keep RAG at all?

| Scenario | RAG needed? | Why |
|---|---|---|
| Company with 10–20 policy docs | No | Fits in one Claude context window |
| Large org, 500+ docs, millions of tokens | Yes | Cannot fit everything in context |
| Offline use — no API key | Yes | Semantic and TF-IDF modes require it |
| Adding one new policy doc | Yes | Re-embed that doc only, no full rebuild |
| Multi-tenant use across many clients | Yes | Cost efficiency per query |

The offline modes (Semantic and TF-IDF) are the strongest justification for RAG here. Without retrieval there is no LLM, so the free path depends on it entirely. RAG also scales correctly if your corpus grows beyond context window limits.

**Practical takeaway:** for Claude mode against a standard-sized policy corpus, consider passing full documents directly and skipping retrieval — you will get fewer false negatives. RAG earns its complexity at scale and for offline use.

---

## How it works

```
Your policy docs (.pdf, .md, .txt)
           ↓
     ingest.py       Parse + chunk docs, download NIST controls
           ↓
      embed.py        Encode each policy chunk as a semantic vector
           ↓
     analyze.py       For each NIST control:
                        1. Retrieve top-5 most similar policy chunks
                        2. Score: documented / partial / undocumented
                        3. Collect findings → report
           ↓
  findings.xlsx       Color-coded Excel, ready for policy review
```

**Scoring modes:**

| Mode | How it works | Accuracy | Cost |
|---|---|---|---|
| Claude | LLM reads policy text, judges documentation coverage | Highest | ~$5 per full run |
| Semantic | Sentence-transformer cosine similarity | Good | Free |
| TF-IDF | Keyword overlap | Low | Free |

---

## Quickstart

```bash
pip install requests tqdm scikit-learn anthropic sentence-transformers openpyxl pdfplumber

# Step 1: download NIST controls + load your policy docs
python ingest.py
# → choose NIST baseline (LOW / MODERATE / HIGH / ALL)
# → choose policy source (demo  OR  your own files)

# Step 2: build semantic index (~1 min, cached after first run)
python embed.py

# Step 3: run coverage check
python analyze.py
# → choose scoring mode (Claude / Semantic / TF-IDF)
```

Output written to `data/`:
- `findings.json`  — machine-readable results
- `findings.csv`   — flat export
- `findings.xlsx`  — color-coded Excel: Summary sheet + Findings sheet

---

## Using your own policy documents

When `ingest.py` asks for your policy corpus, choose option 2:

```
Choose your policy corpus
  1 — Demo  (CISA ScubaGear M365 baselines)
  2 — Custom  (your company's policy docs)

Enter 1 or 2: 2

  Source 1 path/URL: /path/to/access-control-policy.pdf
  Label [access-control-policy]: Access Control Policy

  Source 2 path/URL: /path/to/incident-response.md
  Label [incident-response]: Incident Response Policy

  Source 3 path/URL: (Enter to finish)
```

Supported: `.pdf`, `.md`, `.txt` — local files or public URLs.

---

## NIST baseline selection

| Baseline | Controls | Typical use |
|---|---|---|
| LOW | ~60 | Low-impact systems |
| MODERATE | ~260 | Most commercial and government systems |
| HIGH | ~340 | High-impact or sensitive data systems |
| ALL | 1,016 | Full catalog |

The tool fetches the official OSCAL baseline profiles from NIST — not hardcoded lists.

---

## Sample dry run

The following is a real run against the NIST MODERATE baseline using CISA ScubaGear as the demo policy corpus and Semantic scoring mode.

### Step 1 — `python ingest.py`

```
========================================================
Compliance RAG — Ingestion Pipeline
========================================================

[1/2] Fetching NIST SP 800-53 Rev 5...
  Parsing families: 100%|██████████| 20/20
  ✓ Parsed 1016 controls (23 skipped — no prose)

┌─────────────────────────────────────────────────┐
│      Choose NIST 800-53 control baseline        │
├─────────────────────────────────────────────────┤
│  1 — LOW       (~60 controls)                   │
│  2 — MODERATE  (~260 controls)  ← most orgs     │
│  3 — HIGH      (~340 controls)                  │
│  4 — ALL       (1,016 controls)                 │
└─────────────────────────────────────────────────┘
Enter 1-4: 2

  Fetching MODERATE baseline profile...
  ✓ MODERATE baseline: 287 control IDs loaded
  Filtered to MODERATE baseline: 287 controls (from 1016)

┌─────────────────────────────────────────────────┐
│         Choose your policy corpus               │
├─────────────────────────────────────────────────┤
│  1 — Demo  (CISA ScubaGear M365 baselines)      │
│  2 — Custom  (your company's policy docs)       │
└─────────────────────────────────────────────────┘
Enter 1 or 2: 1

[2/2] Fetching CISA ScubaGear policy baselines...
  ✓ AAD: 41 sections
  ✓ EXO: 36 sections
  ✓ TEAMS: 21 sections
  ✓ SHAREPOINT: 16 sections
  ✓ DEFENDER: 33 sections
  ✓ Total policy chunks: 147

✓ Saved:
  data/framework_controls.json  (287 controls)
  data/policy_chunks.json       (147 chunks)
  data/policy_meta.json         (corpus: CISA ScubaGear Baselines, baseline: MODERATE)
```

### Step 2 — `python embed.py`

```
========================================================
Step 2: Building semantic embedding index
========================================================

Loaded 287 controls, 147 policy chunks
Loading model: all-MiniLM-L6-v2

Encoding policy chunks...
Batches: 100%|██████████| 3/3

Embedding matrix: 147 chunks × 384 dims
Building TF-IDF fallback index...

Smoke test — query: 'multi-factor authentication for privileged users'
  0.589  7. Highly Privileged User Access  (ScubaGear AAD Baseline)
  0.575  1. Legacy Authentication          (ScubaGear AAD Baseline)
  0.558  Implementation                    (ScubaGear AAD Baseline)

✓ Index saved to data/index/
```

Notice the difference from TF-IDF: semantic scoring returns 0.57–0.59 for genuinely relevant sections. TF-IDF returned 0.07 for the same query.

### Step 3 — `python analyze.py`

```
┌─────────────────────────────────────────────────┐
│         Choose your scoring mode                │
├─────────────────────────────────────────────────┤
│  1 — Claude — most accurate                     │
│  2 — Semantic — sentence-transformers (recommended) │
│  3 — TF-IDF — keyword matching (legacy fallback)│
└─────────────────────────────────────────────────┘
Enter 1-3: 2

==========================================================
NIST Policy Documentation Coverage Checker
==========================================================
  Scoring   : Semantic
  Framework : NIST SP 800-53 Rev 5  [MODERATE baseline]
  Policy    : CISA ScubaGear Baselines
  Family    : ALL
  Controls  : 177
==========================================================
  ⚠  This tool checks policy DOCUMENTATION only.
     It does not assess implementation or audit readiness.
==========================================================

✅  DOCUMENTED    ac-3   Access Enforcement
    Policy language found that addresses this control.
    Citation: ScubaGear TEAMS Baseline — Policies
    Similarity: 0.571

⚠️   PARTIAL       ac-4   Information Flow Enforcement
    Related policy language found; control may not be fully documented.
    Citation: ScubaGear SHAREPOINT Baseline — Policies
    Similarity: 0.503

❌  UNDOCUMENTED  ac-1   Policy and Procedures
    No policy documentation found for this control.
    Similarity: 0.273

❌  UNDOCUMENTED  ac-2   Account Management
    No policy documentation found for this control.
    Similarity: 0.256
```

### Sample output — summary

```
══════════════════════════════════════════════════════════
POLICY DOCUMENTATION SUMMARY  (Semantic)
══════════════════════════════════════════════════════════
  Total controls checked :  177
  ✅ Documented   :    8  (4%)
  ⚠️  Partial      :   45  (25%)
  ❌ Undocumented : 124  (70%)

  NOTE: 'Documented' means policy text addresses the control.
  It does NOT mean the control is implemented or evidenced.

Controls with no policy documentation (124):
  ❌  ac-1        Policy and Procedures
  ❌  ac-2        Account Management
  ❌  ac-7        Unsuccessful Logon Attempts
  ❌  ac-8        System Use Notification
  ❌  ac-11       Device Lock
  ... and 119 more
```

### Sample output — family breakdown

```
──────────────────────────────────────────────────────────
Coverage by NIST family
──────────────────────────────────────────────────────────
  Family                                   OK    ~    ✗  Score
  ─────────────────────────────────────── ──── ──── ────  ─────
  Access Control                            1    3   13   15%  █░░░░░░░░░
  Assessment, Authorization & Monitoring    0    0    7    0%  ░░░░░░░░░░
  Audit and Accountability                  4    2    5   45%  ████░░░░░░
  Awareness and Training                    0    0    4    0%  ░░░░░░░░░░
  Configuration Management                  2    1    9   21%  ██░░░░░░░░
  Contingency Planning                      0    0    9    0%  ░░░░░░░░░░
  Identification and Authentication         1    5    4   35%  ███░░░░░░░
  Incident Response                         0    2    6   12%  █░░░░░░░░░
  Maintenance                               0    1    5    8%  ░░░░░░░░░░
  Media Protection                          0    1    6    7%  ░░░░░░░░░░
  Personnel Security                        0    3    6   17%  █░░░░░░░░░
  Physical and Environmental Protection     0    4   12   12%  █░░░░░░░░░
  Planning                                  0    3    3   25%  ██░░░░░░░░
  Risk Assessment                           0    2    4   17%  █░░░░░░░░░
  Supply Chain Risk Management              0    2    7   11%  █░░░░░░░░░
  System and Communications Protection      0   10    8   28%  ██░░░░░░░░
  System and Information Integrity          0    5    6   23%  ██░░░░░░░░
  System and Services Acquisition           0    1   10    5%  ░░░░░░░░░░

✓ JSON saved → data/findings.json
✓ CSV  saved → data/findings.csv
✓ Excel saved → data/findings.xlsx
```

**Reading the results:** ScubaGear is an M365 hardening guide — it covers authentication and logging topics well (IA at 35%, AU at 45%) and is completely silent on Contingency Planning, Awareness & Training, and Physical Security. That is expected. With your real policy corpus, the distribution should be very different.

---

## Understanding the output

**Console — family breakdown:**
```
Coverage by NIST family
  Family                                   OK    ~    ✗  Score
  Audit and Accountability                  4    2    5   45%  ████░░░░░░
  Identification and Authentication         1    5    4   35%  ███░░░░░░░
  Contingency Planning                      0    0    9    0%  ░░░░░░░░░░
```

**What to do with the results:**
- `❌ Undocumented` controls — these need policy written for them
- `⚠️  Partial` controls — existing policy may need strengthening or the retrieval missed the right section; review manually
- `✅ Documented` controls — policy language exists; verify it is current and accurate
- Families at 0% — no policy documentation at all; start here

**What the results do not tell you:**
- Whether the policy is implemented
- Whether the implementation would satisfy an auditor
- Whether evidence exists to support the control

---

## Project structure

```
compliance-rag/
│
├── ingest.py          Download NIST + parse policy docs   → data/
├── embed.py           Semantic embedding index            → data/index/
├── embed_simple.py    TF-IDF fallback index               → data/index/
├── analyze.py         Coverage check + report export      → data/findings.*
│
├── data/
│   ├── framework_controls.json    NIST controls (baseline-filtered)
│   ├── policy_chunks.json         Policy doc sections
│   ├── policy_meta.json           Corpus + baseline metadata
│   ├── findings.json              Full results
│   ├── findings.csv               Flat export
│   ├── findings.xlsx              Color-coded Excel report
│   └── index/                     Embeddings + TF-IDF index
│
└── README.md
```

---

## Data sources

| Index | Source | Records | License |
|---|---|---|---|
| Framework controls | NIST SP 800-53 Rev 5 — [usnistgov/oscal-content](https://github.com/usnistgov/oscal-content) | 1,016 controls | Public domain |
| Demo policy | CISA ScubaGear baselines — [cisagov/ScubaGear](https://github.com/cisagov/ScubaGear) | 147 sections | Public domain |
| Your policies | Local files or URLs you provide | — | Yours |

---

## Requirements

```
requests              download datasets
tqdm                  progress bars
scikit-learn          TF-IDF fallback
sentence-transformers semantic embeddings (recommended)
anthropic             Claude scoring mode
pdfplumber            PDF ingestion
openpyxl              Excel report export
```

Python 3.10+

---

## Future work

### Multi-framework support

The biggest limitation today is that only NIST SP 800-53 is supported as a framework. Most organisations need to demonstrate compliance against multiple frameworks simultaneously — and a lot of the policy writing effort is duplicated because controls overlap.

Frameworks to add next, in priority order:

| Framework | Structured source available? | Notes |
|---|---|---|
| **NIST CSF 2.0** | Yes — JSON from NIST | Widely adopted; maps well to 800-53 |
| **CIS Controls v8** | Yes — OSCAL JSON | Practical, implementation-focused |
| **FedRAMP** | Yes — OSCAL overlays on 800-53 | Required for US federal cloud |
| **PCI DSS v4** | Partial — PDF only | Parseable but needs cleaning |
| **HIPAA Security Rule** | Yes — public text | Needs manual structuring |
| **ISO 27001 / 27002** | No — ISO proprietary | Would need user to supply their own copy |
| **SOC 2 Trust Service Criteria** | No — AICPA proprietary | Same — user-supplied |

The plan is to add a framework selection step at the start of `ingest.py`, alongside the baseline selection already there. For proprietary frameworks (ISO 27001, SOC 2), a "bring your own framework" CSV option — `control_id, title, description` — would cover the gap without licensing issues.

### Cross-framework mapping

The most valuable feature for a compliance engineer is not running one framework at a time — it is mapping a single policy corpus against multiple frameworks simultaneously and showing which policy sections satisfy which controls across frameworks. For example: "this paragraph in your Access Control Policy satisfies NIST AC-2, CIS Control 5.3, and SOC 2 CC6.1." That eliminates duplicate policy writing and makes audit prep dramatically faster.

### Other planned improvements

- **Long-context Claude mode** — for small-to-medium policy corpora, skip RAG entirely and pass all policy documents in a single Claude prompt. More accurate, fewer retrieval misses, one API call instead of one per control. See the [When RAG is needed](#when-rag-is--and-isnt--needed-here) section for the tradeoff.
- **Policy quality scoring** — beyond "does a policy section exist," evaluate whether the language is specific enough to satisfy an auditor (e.g. "we do MFA" vs. "all privileged accounts require phishing-resistant MFA as defined in NIST SP 800-63B AAL3").
- **GRC integration** — push undocumented controls directly to Jira, ServiceNow, or a GRC platform as tickets to write policy, with the control text pre-populated.
- **Change detection** — re-run when a policy document is updated and surface which previously documented controls became undocumented or partial.
