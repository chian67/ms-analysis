import os
import re
import json
import fitz # PyMuPDF
import pandas as pd
import spacy
from openai import OpenAI

from setting import (
    OPENAI_API_KEY, 
    FRAMEWORK_LABELS
)

# Khởi tạo OpenAI client
client = OpenAI(api_key=OPENAI_API_KEY)

# Tất cả label codes theo thứ tự — dùng để tạo cột ma trận
ALL_LABEL_CODES = [
    "E1-LV1", "E1-LV2", "E1-LV3",
    "E2-LV1", "E2-LV2", "E2-LV3",
    "E3-LV1", "E3-LV2", "E3-LV3",
    "E4-LV1", "E4-LV2", "E4-LV3",
    "E5-LV1", "E5-LV2", "E5-LV3",
    "E6-LV1", "E6-LV2", "E6-LV3",
]
ELEMENTS = ["E1", "E2", "E3", "E4", "E5", "E6"]

# ---------------------------------------------------------
# CLASS XỬ LÝ PDF
# ---------------------------------------------------------

class PDFProcessor:
    def __init__(self):
        self.nlp = spacy.load("en_core_web_sm")

    def extract_text(self, pdf_path):
        """Trích xuất text theo từng block từ file PDF."""
        doc = fitz.open(pdf_path)
        all_blocks = []
        for page_num, page in enumerate(doc, 1):
            blocks = page.get_text("blocks")
            for b in blocks:
                text = b[4].strip()
                if text and len(text) > 10:
                    is_heading = bool(re.match(r'^[A-Z \d\.\-]+$', text)) and len(text) < 100
                    all_blocks.append({
                        "page": page_num,
                        "is_heading": is_heading,
                        "text": text
                    })
        doc.close()
        return pd.DataFrame(all_blocks)

    def process_sentences(self, df):
        """Tách câu cho từng đoạn văn bản."""
        def split_sents(text):
            doc = self.nlp(text)
            return [sent.text.strip() for sent in doc.sents if len(sent.text.strip()) > 5]
        df["sentences"] = df["text"].apply(split_sents)
        return df

    def analyze_llm(self, text):
        """Gọi OpenAI phân tích một đoạn text, trả về danh sách labels."""
        clean_text = " ".join(text.split())
        labels_str = "\n".join([f"- {label}" for label in FRAMEWORK_LABELS])

        system_message = (
            "You are a specialist in ESG and Modern Slavery compliance auditing. "
            "Your task is to analyze text segments from corporate statements with high precision."
        )

        user_prompt = f"""Analyze the following text from a Modern Slavery Statement.

### INSTRUCTION:
- Identify which categories from the Framework below are DIRECTLY addressed.
- If the text is generic or irrelevant, return an empty findings list.
- Only assign a label if there is specific evidence in the text.
- For each label found, provide a brief 1-2 sentence explanation (in English) of WHY this label applies.

### MODERN SLAVERY FRAMEWORK:
{labels_str}

### OUTPUT REQUIREMENTS:
- Return ONLY a valid JSON object. No extra text.
- Format:
{{
  "findings": [
    {{"label": "E1-LV1", "explanation": "The text explicitly states that..."}},
    {{"label": "E2-LV2", "explanation": "The company describes..."}}
  ]
}}
- If nothing is found: {{"findings": []}}

### TEXT TO ANALYZE:
"{clean_text}"

### JSON RESULT:
"""

        try:
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=512,  # Tăng token vì có thêm explanation
                temperature=0.1,
                top_p=1.0
            )

            raw_content = response.choices[0].message.content.strip()

            if "```json" in raw_content:
                raw_content = re.search(r'```json\s*(.*?)\s*```', raw_content, re.DOTALL).group(1)
            elif "```" in raw_content:
                raw_content = re.search(r'```\s*(.*?)\s*```', raw_content, re.DOTALL).group(1)

            return json.loads(raw_content)

        except Exception as e:
            print(f"  [LỖI] Phân tích LLM: {e}")
            return {"findings": []}


# ---------------------------------------------------------
# HÀM TÍNH ĐIỂM
# ---------------------------------------------------------

def calculate_ms_score(df):
    """Tính điểm E1-E6 theo tính lũy tiến từ cột 'findings'."""
    elements = ['E1', 'E2', 'E3', 'E4', 'E5', 'E6']

    all_labels = []
    for item in df['findings']:
        if isinstance(item, list):
            all_labels.extend([f['label'] for f in item if isinstance(f, dict) and 'label' in f])

    final_scores = {}
    for e in elements:
        levels_found = set()
        for label in all_labels:
            m = re.search(rf"{e}-LV(\d)", label)
            if m:
                levels_found.add(int(m.group(1)))

        max_lv = 0
        for lv in [1, 2, 3]:
            if all(i in levels_found for i in range(1, lv + 1)):
                max_lv = lv
            else:
                break
        final_scores[e] = max_lv
    return final_scores


# ---------------------------------------------------------
# TẠO BẢNG CHI TIẾT: MỖI DÒNG = 1 CRITERIA ĐƯỢC TÌM THẤY
# ---------------------------------------------------------

def clean_for_excel(value):
    """Loại bỏ các ký tự không hợp lệ trong Excel (control chars, emoji, ký tự đặc biệt)."""
    if not isinstance(value, str):
        return value
    # Bước 1: Chuẩn hoá xuống dòng
    value = value.replace('\r\n', ' ').replace('\r', ' ').replace('\n', ' ')
    # Bước 2: Thay thế các ký tự đặc biệt phổ biến bằng ASCII tương đương
    replacements = {
        '\u2022': '-',    # • bullet
        '\u2013': '-',    # – en dash
        '\u2014': '-',    # — em dash
        '\u2018': "'",    # ‘ left single quote
        '\u2019': "'",    # ’ right single quote
        '\u201c': '"',    # “ left double quote
        '\u201d': '"',    # ” right double quote
        '\u2026': '...',  # … ellipsis
        '\u00a0': ' ',    # non-breaking space
        '\u2665': '',     # ♥ heart
        '\u00ad': '',     # soft hyphen
        '\u2023': '-',    # ‣ triangular bullet
        '\u25cf': '-',    # ● black circle
        '\u25aa': '-',    # ▪ small black square
    }
    for char, replacement in replacements.items():
        value = value.replace(char, replacement)
    # Bước 3: Loại bỏ mọi ký tự vẫn còn ngoài dải hợp lệ của XML/Excel
    value = re.sub(r'[^\x09\x0A\x0D\x20-\x7E\xA0-\uD7FF\uE000-\uFFFD]', '', value)
    # Bước 4: Dọn khoảng trắng thừa
    value = re.sub(r' {2,}', ' ', value).strip()
    return value


def clean_df_for_excel(df):
    """Áp dụng clean_for_excel cho toàn bộ cột string trong DataFrame."""
    return df.apply(lambda col: col.map(clean_for_excel) if col.dtype == object else col)


def build_detail_df(result_df, pdf_filename):
    """
    Tạo DataFrame dạng MA TRẬN:
    - Mỗi dòng = 1 block text có ít nhất 1 criteria được tìm thấy.
    - Các cột E1-LV1 ... E6-LV3: 1 nếu criteria đó được tìm thấy trong block, 0 nếu không.
    - Cột AI Explanation: ghép tất cả explanation của block đó lại.
    """
    rows = []
    for _, row in result_df.iterrows():
        findings = row.get("findings", [])
        if not findings:
            continue

        # Tập hợp labels tìm được trong block này
        labels_in_block = {}
        for finding in findings:
            lbl = finding.get("label", "").strip()
            exp = finding.get("explanation", "").strip()
            # Lấy code phần đầu (vd "E1-LV1") — bỏ qua phần mô tả nếu LLM trả về dài hơn
            m = re.match(r'(E\d-LV\d)', lbl)
            if m:
                code = m.group(1)
                labels_in_block[code] = exp

        if not labels_in_block:
            continue

        # Gộp tất cả explanation thành 1 chuỗi
        combined_explanation = " ".join(
            f"[{code}] {exp}" for code, exp in labels_in_block.items()
        )

        # Xây dựng dòng ma trận
        matrix_row = {
            "PDF File":       pdf_filename,
            "Page":           row.get("page", ""),
            "Is Heading":     row.get("is_heading", False),
            "Text":           row.get("text", ""),
            "AI Explanation": combined_explanation,
        }
        # Cột ma trận: 1 nếu có, 0 nếu không
        for code in ALL_LABEL_CODES:
            matrix_row[code] = 1 if code in labels_in_block else 0

        rows.append(matrix_row)

    if not rows:
        # Trả về DataFrame rỗng với đúng cấu trúc cột
        cols = ["PDF File", "Page", "Is Heading", "Text", "AI Explanation"] + ALL_LABEL_CODES
        return pd.DataFrame(columns=cols)

    return pd.DataFrame(rows)


# ---------------------------------------------------------
# TIỆN ÍCH LOG
# ---------------------------------------------------------

def log(msg, indent=2):
    """In log kèm timestamp ra terminal."""
    from datetime import datetime
    ts     = datetime.now().strftime("%H:%M:%S")
    prefix = " " * indent
    print(f"[{ts}]{prefix}{msg}", flush=True)


# ---------------------------------------------------------
# XỬ LÝ TỪNG FILE PDF
# ---------------------------------------------------------

def _write_sheet(writer, df_in, sheet_name, clean=True):
    """
    Ghi một sheet vào ExcelWriter.
    - Lần 1: ghi bình thường (có clean nếu clean=True).
    - Nếu gặp lỗi ký tự lạ → fallback: thay toàn bộ cell lỗi bằng chuỗi rỗng rồi ghi lại.
    Trả về: 'ok' | 'fallback' | 'failed'
    """
    target = clean_df_for_excel(df_in) if clean else df_in.copy()
    try:
        target.to_excel(writer, sheet_name=sheet_name, index=False)
        return "ok"
    except Exception as e1:
        log(f"  [CẢNH BÁO] Sheet '{sheet_name}' gặp ký tự lạ ({e1}). Thử fallback...", indent=4)
        # Fallback: thay từng cell lỗi bằng chuỗi rỗng
        fallback = target.copy()
        for col in fallback.select_dtypes(include="object").columns:
            def safe_cell(val):
                if not isinstance(val, str):
                    return val
                try:
                    val.encode("utf-8")
                    return val
                except Exception:
                    return ""
            fallback[col] = fallback[col].apply(safe_cell)
        # Thử lại với openpyxl's illegal char remover
        try:
            from openpyxl.utils.exceptions import IllegalCharacterError
            import openpyxl
            ILLEGAL_CHARACTERS_RE = openpyxl.utils.escape.ILLEGAL_CHARACTERS_RE
            for col in fallback.select_dtypes(include="object").columns:
                fallback[col] = fallback[col].apply(
                    lambda v: ILLEGAL_CHARACTERS_RE.sub('', v) if isinstance(v, str) else v
                )
            fallback.to_excel(writer, sheet_name=sheet_name, index=False)
            log(f"  [FALLBACK OK] Sheet '{sheet_name}' đã lưu sau khi làm sạch ký tự lạ.", indent=4)
            return "fallback"
        except Exception as e2:
            log(f"  [LỖI] Sheet '{sheet_name}' vẫn thất bại sau fallback: {e2}", indent=4)
            return "failed"


def _save_detail_xlsx(detail_path, detail_df, df, scores, filename):
    """
    Lưu file _detail.xlsx với 3 sheets.
    Mỗi sheet dùng _write_sheet() — tự động fallback nếu có ký tự lạ.
    Trả về True nếu ghi thành công (kể cả qua fallback).
    """
    try:
        all_blocks = df[["page", "is_heading", "text", "labels_str"]].rename(columns={
            "page":       "Page",
            "is_heading": "Is Heading",
            "text":       "Text",
            "labels_str": "Labels Found",
        })
        score_df = pd.DataFrame([{"Filename": filename, **scores, "Total": sum(scores.values())}])

        with pd.ExcelWriter(detail_path, engine="openpyxl") as writer:
            r1 = _write_sheet(writer, detail_df,  "Criteria Detail", clean=True)
            r2 = _write_sheet(writer, all_blocks, "All Blocks",      clean=True)
            r3 = _write_sheet(writer, score_df,   "Score",           clean=False)

        statuses = [r1, r2, r3]
        if "failed" in statuses:
            log(f"  [CẢNH BÁO] Một số sheet không lưu được — kiểm tra file thủ công.", indent=2)
            return False
        if "fallback" in statuses:
            log(f"  [FALLBACK] File lưu thành công nhưng một số ô có ký tự lạ đã bị để trống.", indent=2)
        return True

    except Exception as e:
        log(f"  [LỖI] Không lưu được file {os.path.basename(detail_path)}: {e}", indent=2)
        return False


def run_ms_analysis_single(pdf_path, processor, output_dir, file_idx=None, total_files=None):
    """Phân tích một file PDF, lưu kết quả chi tiết và điểm tổng."""
    filename   = os.path.basename(pdf_path)
    file_label = f"[File {file_idx}/{total_files}]" if file_idx and total_files else ""

    print(f"\n{'='*60}", flush=True)
    log(f"{file_label} BẮT ĐẦU: {filename}", indent=0)
    print(f"{'='*60}", flush=True)

    try:
        # --------------------------------------------------
        # Bước 1: Trích xuất text
        # --------------------------------------------------
        log("Bước 1/4 — Trích xuất text từ PDF...")
        df = processor.extract_text(pdf_path)
        if df.empty:
            log("  [CẢNH BÁO] Không trích xuất được text. Bỏ qua file này.")
            return None, None
        # Làm sạch ký tự đặc biệt NGAY sau khi đọc PDF
        df['text'] = df['text'].apply(clean_for_excel)
        log(f"  ✓ Xong: {len(df)} blocks | {df['page'].max()} trang")

        # --------------------------------------------------
        # Bước 2: Tách câu
        # --------------------------------------------------
        log("Bước 2/4 — Tách câu (spaCy)...")
        df = processor.process_sentences(df)
        log(f"  ✓ Xong.")

        # --------------------------------------------------
        # Bước 3: Phân tích LLM từng block
        # --------------------------------------------------
        total_blocks = len(df)
        log(f"Bước 3/4 — Gọi LLM phân tích {total_blocks} blocks...")
        log(f"  (Cập nhật mỗi 10 blocks hoặc khi có criteria được tìm thấy)", indent=4)

        findings_list      = []
        criteria_count     = 0
        blocks_with_hits   = 0

        for i, text in enumerate(df['text']):
            result   = processor.analyze_llm(text)
            findings = result.get('findings', []) if isinstance(result, dict) else []
            findings_list.append(result)

            # Đếm criteria tìm được trong block này
            if findings:
                labels_found    = [f['label'] for f in findings if isinstance(f, dict) and 'label' in f]
                criteria_count += len(labels_found)
                blocks_with_hits += 1
                log(f"  Block {i+1:>3}/{total_blocks} — Tìm thấy: {', '.join(labels_found)}", indent=4)
            elif (i + 1) % 10 == 0:
                # In tiến trình định kỳ dù không có findings
                log(f"  Block {i+1:>3}/{total_blocks} — (không có criteria)", indent=4)

        df['findings']   = [r.get('findings', []) if isinstance(r, dict) else [] for r in findings_list]
        df['labels_str'] = df['findings'].apply(
            lambda f_list: ", ".join([f['label'] for f in f_list if isinstance(f, dict)]) if f_list else ""
        )

        log(f"  ✓ LLM xong | Tổng criteria: {criteria_count} | Blocks có findings: {blocks_with_hits}/{total_blocks}")

        # --------------------------------------------------
        # Bước 4: Tính điểm & lưu file
        # --------------------------------------------------
        log("Bước 4/4 — Tính điểm và lưu kết quả...")
        scores    = calculate_ms_score(df)
        detail_df = build_detail_df(df, filename)

        detail_path = os.path.join(output_dir, filename.replace(".pdf", "_detail.xlsx"))
        save_ok = _save_detail_xlsx(detail_path, detail_df, df, scores, filename)

        if save_ok:
            log(f"  ✓ Đã lưu: {os.path.basename(detail_path)}")
        log(f"  ✓ Điểm: {scores} | Tổng: {sum(scores.values())}")

        return scores, detail_df

    except Exception as e:
        log(f"  [LỖI] {filename}: {e}", indent=0)
        return None, None


# ---------------------------------------------------------
# DUYỆT THƯ MỤC
# ---------------------------------------------------------

def run_ms_analysis_batch(pdf_dir, output_dir="./output_results"):
    """
    Duyệt toàn bộ thư mục PDF, phân tích từng file và tổng hợp kết quả.

    Output:
      output_dir/
        ├── <file1>_detail.xlsx       ← Chi tiết từng criteria cho file 1
        ├── <file2>_detail.xlsx       ← Chi tiết từng criteria cho file 2
        └── summary_all_reports.xlsx  ← Bảng điểm tổng hợp tất cả files
    """
    from datetime import datetime
    os.makedirs(output_dir, exist_ok=True)

    pdf_files = [
        os.path.join(pdf_dir, f)
        for f in sorted(os.listdir(pdf_dir))
        if f.lower().endswith(".pdf")
    ]

    if not pdf_files:
        print(f"[CẢNH BÁO] Không tìm thấy file PDF nào trong: {pdf_dir}", flush=True)
        return

    start_time = datetime.now()
    print(f"\n{'#'*60}", flush=True)
    print(f"  MODERN SLAVERY ANALYSIS — BẮT ĐẦU", flush=True)
    print(f"  Thư mục: {pdf_dir}", flush=True)
    print(f"  Tìm thấy: {len(pdf_files)} file PDF", flush=True)
    print(f"  Bắt đầu lúc: {start_time.strftime('%H:%M:%S %d/%m/%Y')}", flush=True)
    print(f"{'#'*60}\n", flush=True)

    processor    = PDFProcessor()
    summary_rows = []
    all_details  = []

    for idx, pdf_path in enumerate(pdf_files, 1):
        scores, detail_df = run_ms_analysis_single(
            pdf_path, processor, output_dir,
            file_idx=idx, total_files=len(pdf_files)
        )

        filename = os.path.basename(pdf_path)
        row      = {"Filename": filename}

        if scores is not None:
            row.update(scores)
            row["Total_Score"] = sum(scores.values())
            row["Status"]      = "Success"
            if detail_df is not None and not detail_df.empty:
                all_details.append(detail_df)
        else:
            row.update({e: None for e in ['E1', 'E2', 'E3', 'E4', 'E5', 'E6']})
            row["Total_Score"] = None
            row["Status"]      = "Failed"

        summary_rows.append(row)

        # In tiến trình tổng thể sau mỗi file
        elapsed = (datetime.now() - start_time).seconds
        done    = idx
        remain  = len(pdf_files) - done
        avg_s   = elapsed / done if done else 0
        eta_s   = int(avg_s * remain)
        log(f"Tiến trình tổng: {done}/{len(pdf_files)} files xong | "
            f"Đã chạy: {elapsed//60}p{elapsed%60}s | "
            f"ETA: ~{eta_s//60}p{eta_s%60}s", indent=0)

    # --------------------------------------------------
    # Lưu file tổng hợp
    # --------------------------------------------------
    summary_path = os.path.join(output_dir, "summary_all_reports.xlsx")

    # Gom toàn bộ detail_df (dạng ma trận) từ tất cả files
    combined_detail = pd.concat(all_details, ignore_index=True) if all_details else pd.DataFrame()

    # Xây dựng Score Summary dạng ma trận:
    # Cột: Filename | E1-LV1 ... E6-LV3 | E1 ... E6 | Total_Score | Status
    summary_rows_matrix = []
    for row in summary_rows:
        fname   = row["Filename"]
        status  = row.get("Status", "Failed")
        e_scores = {e: row.get(e) for e in ELEMENTS}
        total   = row.get("Total_Score")

        # Tính 1/0 cho từng label code: có nếu file đó có ít nhất 1 dòng với code=1
        code_flags = {}
        if not combined_detail.empty and "PDF File" in combined_detail.columns:
            file_rows = combined_detail[combined_detail["PDF File"] == fname]
            for code in ALL_LABEL_CODES:
                if code in file_rows.columns:
                    code_flags[code] = 1 if file_rows[code].sum() > 0 else 0
                else:
                    code_flags[code] = 0
        else:
            code_flags = {code: 0 for code in ALL_LABEL_CODES}

        summary_row = {"Filename": fname}
        summary_row.update(code_flags)          # E1-LV1 ... E6-LV3
        summary_row.update(e_scores)            # E1 ... E6 (điểm lũy tiến)
        summary_row["Total_Score"] = total
        summary_row["Status"]      = status
        summary_rows_matrix.append(summary_row)

    summary_df = pd.DataFrame(summary_rows_matrix)

    with pd.ExcelWriter(summary_path, engine="openpyxl") as writer:
        summary_df.to_excel(writer, sheet_name="Score Summary", index=False)
        if not combined_detail.empty:
            combined_detail.to_excel(writer, sheet_name="All Criteria Found", index=False)

    total_elapsed = (datetime.now() - start_time).seconds
    print(f"\n{'#'*60}", flush=True)
    print(f"  HOÀN TẤT", flush=True)
    print(f"  Đã xử lý:         {len(summary_rows)} file", flush=True)
    print(f"  Tổng thời gian:   {total_elapsed//60} phút {total_elapsed%60} giây", flush=True)
    print(f"  Kết quả tổng hợp: {summary_path}", flush=True)
    print(f"{'#'*60}", flush=True)
    print(f"\n{summary_df.to_string(index=False)}", flush=True)

    return summary_df


# ---------------------------------------------------------
# CHẠY CHƯƠNG TRÌNH
# ---------------------------------------------------------

if __name__ == "__main__":
    PDF_DIRECTORY    = r"C:/Users/a1962160/hanh/reports"
    OUTPUT_DIRECTORY = "./output_results"

    run_ms_analysis_batch(
        pdf_dir=PDF_DIRECTORY,
        output_dir=OUTPUT_DIRECTORY
    )