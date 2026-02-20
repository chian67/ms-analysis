# Modern Slavery Statement Analyser

An automated pipeline for analysing corporate Modern Slavery Statements (MSS) against the **ETI (Ethical Trading Initiative) framework**, using AI to extract and score compliance across 6 elements and 3 maturity levels.

---

## What It Does

- Extracts text from PDF reports block by block
- Sends each block to **GPT-4o-mini** to identify which ETI framework criteria are addressed
- Produces a **matrix output** (1/0 per criteria) with AI-generated explanations
- Calculates a **progressive compliance score** (E1–E6) per report
- Outputs per-file detail sheets and a consolidated summary across all reports

---

## ETI Framework Coverage

| Element | Description |
|---|---|
| E1 | Structure & governance |
| E2 | Policies & commitments |
| E3 | Risk assessment |
| E4 | Due diligence |
| E5 | KPIs & performance measurement |
| E6 | Training & capacity building |

Each element is scored across **3 maturity levels** (LV1 → LV3), assessed progressively.

---

## Project Structure

```
ms-analysis/
│
├── ms_v2.py                ← Main analysis pipeline
├── setting.py              ← API keys & config (not tracked by git)
├── setting.example.py      ← Config template
├── requirements.txt        ← Python dependencies
├── .gitignore
├── README.md
│
├── pdf_statements/            ← Input PDF folder (not tracked by git)
└── output_results/         ← Output folder (not tracked by git)
    ├── <report>_detail.xlsx
    └── summary_all_reports.xlsx
```

---

## Setup

**1. Clone the repository:**
```bash
git clone https://github.com/chian67/ms-analysis.git
cd ms-analysis
```

**2. Create and activate virtual environment:**
```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# Mac/Linux
source .venv/bin/activate
```

**3. Install dependencies:**
```bash
pip install -r requirements.txt
```

**4. Download spaCy language model:**
```bash
python -m spacy download en_core_web_sm
```

**5. Configure settings:**
```bash
# Copy the example config and fill in your credentials
cp setting.example.py setting.py
```

Then edit `setting.py`:
```python
OPENAI_API_KEY = "sk-..."

FRAMEWORK_LABELS = [
    "E1-LV1: Description of what business does...",
    # ... full list
]
```

---

## Usage

**1. Place PDF reports into the `pdf_statements/` folder.**

**2. Update the directory path in `ms_v2.py`:**
```python
PDF_DIRECTORY    = r"./pdf_statements"
OUTPUT_DIRECTORY = "./output_results"
```

**3. Run:**
```bash
python ms_v2.py
```

---

## Output Files

### Per-file: `<report>_detail.xlsx`

| Sheet | Description |
|---|---|
| `Criteria Detail` | Matrix: each row = one text block, columns E1-LV1 to E6-LV3 (1/0), with AI Explanation |
| `All Blocks` | All extracted text blocks with labels found |
| `Score` | Progressive score summary for this file |

### Consolidated: `summary_all_reports.xlsx`

| Sheet | Description |
|---|---|
| `Score Summary` | One row per file — matrix columns (E1-LV1 to E6-LV3) + element scores (E1–E6) + Total |
| `All Criteria Found` | Combined matrix detail across all files |

---

## Terminal Output Example

```
============================================================
[09:12:01] [File 1/3] START: Abloy - MS.pdf
============================================================
[09:12:01]   Step 1/4 — Extracting text from PDF...
[09:12:01]     ✓ Done: 142 blocks | 18 pages
[09:12:02]   Step 2/4 — Sentence splitting (spaCy)...
[09:12:03]   Step 3/4 — LLM analysis of 142 blocks (gpt-4o-mini)...
[09:12:08]       Block  10/142 — (no criteria found)
[09:12:11]       Block  15/142 — Found: E1-LV1, E2-LV2
...
[09:14:22]     ✓ LLM done | Total criteria: 24 | Blocks with findings: 11/142
[09:14:22]   Step 4/4 — Scoring and saving...
[09:14:23]     ✓ Saved: Abloy - MS_detail.xlsx
[09:14:23]     ✓ Score: {'E1': 1, 'E2': 2, 'E3': 1, ...} | Total: 7
```

---

## Dependencies

| Package | Purpose |
|---|---|
| `openai` | GPT-4o-mini API calls |
| `pymupdf` | PDF text extraction |
| `spacy` | Sentence splitting |
| `pandas` | Data manipulation |
| `openpyxl` | Excel output |

---

## Notes

- Analysis cost depends on the number and length of PDF reports. Each block is a separate API call to GPT-4o-mini.
- Special characters from PDFs (bullets, em-dashes, etc.) are automatically cleaned before writing to Excel.
- If a character causes an Excel write error, the pipeline falls back gracefully and leaves the cell blank rather than crashing.
- `setting.py` is excluded from git — never commit your API key.