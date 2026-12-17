# -*- coding: utf-8 -*-
"""
Unified report processor.
Mode 1: spray JSON → processed Excel + URL list
Mode 2: ehole Excel → beautified Excel + summary
Mode 3: port scan Excel → summary sheet
"""
import json
import pandas as pd
import os
import sys
import shutil
from openpyxl import load_workbook
from openpyxl.styles import Border, Side, Alignment, Font, PatternFill
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.utils import get_column_letter

# ── Styles ──────────────────────────────────────────────
HEADER_FILL = PatternFill(start_color="2F5496", end_color="2F5496", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
SUB_HEADER_FILL = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
SUB_HEADER_FONT = Font(bold=True, size=10)
DATA_FONT = Font(size=10)
URL_FONT = Font(color="0563C1", underline="single", size=10)
THIN_BORDER = Border(
    left=Side(style="thin", color="B4C6E7"),
    right=Side(style="thin", color="B4C6E7"),
    top=Side(style="thin", color="B4C6E7"),
    bottom=Side(style="thin", color="B4C6E7"),
)
WRAP = Alignment(wrap_text=True, vertical="center")
CENTER = Alignment(horizontal="center", vertical="center")

# ── Status code colors ─────────────────────────────────
STATUS_COLORS = {
    200: "C6EFCE", 301: "FFEB9C", 302: "FFEB9C",
    403: "FFC7CE", 404: "FFC7CE", 500: "FFC7CE",
}


def style_header(ws, row, n):
    for c in range(1, n + 1):
        cell = ws.cell(row=row, column=c)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = THIN_BORDER


def style_body(ws, start_row, end_row, n):
    for r in range(start_row, end_row + 1):
        for c in range(1, n + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = DATA_FONT
            cell.alignment = WRAP
            cell.border = THIN_BORDER
            if (r - start_row) % 2 == 1:
                cell.fill = PatternFill(start_color="F2F7FC", end_color="F2F7FC", fill_type="solid")


def auto_width(ws, max_width=50):
    for col in ws.columns:
        ml = max((len(str(c.value or "")) for c in col), default=0) + 3
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(ml, max_width)


def add_url_links(ws, url_col_idx):
    """Make URLs clickable"""
    for r in range(2, ws.max_row + 1):
        cell = ws.cell(row=r, column=url_col_idx)
        if cell.value and isinstance(cell.value, str) and cell.value.startswith(("http://", "https://")):
            cell.hyperlink = cell.value
            cell.font = URL_FONT


def color_status_codes(ws, col_idx):
    """Color-code status column"""
    for r in range(2, ws.max_row + 1):
        cell = ws.cell(row=r, column=col_idx)
        try:
            code = int(cell.value)
            color = STATUS_COLORS.get(code)
            if color:
                cell.fill = PatternFill(start_color=color, end_color=color, fill_type="solid")
        except (ValueError, TypeError):
            pass


# ── Mode 1: Spray JSON → Excel ─────────────────────────
def process_spray_json(input_file, output_excel):
    print(f"[process] spray JSON: {input_file}")
    data_list = []
    with open(input_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data_list.append(json.loads(line))
            except json.JSONDecodeError:
                pass

    if not data_list:
        print("[process] WARNING: empty JSON, writing empty Excel")
        pd.DataFrame().to_excel(output_excel, index=False)
        return

    # Detect column names from first record
    keys = set()
    for d in data_list:
        keys.update(d.keys())

    # Build DataFrame, flatten nested fields
    rows = []
    for d in data_list:
        row = {}
        for k in keys:
            v = d.get(k)
            if isinstance(v, dict):
                # Flatten 'frameworks' into strings
                if k == "frameworks":
                    names = []
                    for fk, fv in v.items():
                        if isinstance(fv, dict) and "name" in fv:
                            names.append(fv["name"])
                    row[k] = " | ".join(names)
                else:
                    row[k] = json.dumps(v, ensure_ascii=False)
            elif isinstance(v, list):
                row[k] = "; ".join(str(x) for x in v) if v else ""
            else:
                row[k] = v
        rows.append(row)

    df = pd.DataFrame(rows)

    # Reorder: put url/full_url first, status/status_code second
    preferred = ["url", "full_url", "path", "status", "status_code",
                  "title", "content_type", "body_length", "header_length",
                  "frameworks", "error", "source", "spend"]
    ordered = [c for c in preferred if c in df.columns]
    ordered += [c for c in df.columns if c not in ordered]
    df = df[ordered]

    # Filter 200 status
    status_col = None
    for sc in ["status", "status_code"]:
        if sc in df.columns:
            status_col = sc
            break

    url_col_name = None
    for uc in ["url", "full_url"]:
        if uc in df.columns:
            url_col_name = uc
            break

    if status_col:
        df[status_col] = pd.to_numeric(df[status_col], errors="coerce")
        df_200 = df[df[status_col] == 200].copy()
        print(f"[process] total={len(df)}, 200={len(df_200)}")
        save_df = df_200 if len(df_200) > 0 else df
    else:
        save_df = df

    save_df.to_excel(output_excel, index=False, engine="openpyxl")

    # Beautify
    wb = load_workbook(output_excel)
    ws = wb.active
    ncols = ws.max_column
    style_header(ws, 1, ncols)
    if ws.max_row > 1:
        style_body(ws, 2, ws.max_row, ncols)
    auto_width(ws)

    # Link + color
    if url_col_name:
        try:
            ci = list(df.columns).index(url_col_name) + 1
            add_url_links(ws, ci)
        except ValueError:
            pass
    if status_col:
        try:
            ci = list(df.columns).index(status_col) + 1
            color_status_codes(ws, ci)
        except ValueError:
            pass

    wb.save(output_excel)
    print(f"[process] Excel: {output_excel}")

    # Extract URL list to .txt (with fingerprints: status framework title)
    txt_out = os.path.splitext(output_excel)[0] + ".txt"
    out_df = df_200 if status_col and len(df_200) > 0 else df
    lines = []
    for _, row in out_df.iterrows():
        u = str(row.get(url_col_name or 'url', ''))
        if not u or u == 'nan' or not u.strip(): continue
        st = int(row[status_col]) if status_col and status_col in out_df.columns and pd.notna(row.get(status_col)) else '?'
        fw = str(row.get('frameworks', ''))
        if fw == 'nan' or not fw: fw = '-'
        bl = int(row.get('body_length', 0)) if 'body_length' in out_df.columns and pd.notna(row.get('body_length')) else '?'
        title = str(row.get('title', ''))[:50] if 'title' in out_df.columns and pd.notna(row.get('title')) else ''
        lines.append(f'[{st}] {u} ({bl}B) FW:{fw} {title}')
    if lines:
        with open(txt_out, "w", encoding="utf-8") as f:
            f.write('\n'.join(lines) + '\n')
        print(f"[process] TXT with fingerprints ({len(lines)}): {txt_out}")
    else:
        # fallback: plain URLs
        urls = df[url_col_name].dropna().unique().tolist() if url_col_name else []
        urls = [u for u in urls if isinstance(u, str) and u.strip()]
        if urls:
            with open(txt_out, "w", encoding="utf-8") as f:
                f.write("\n".join(urls))
            print(f"[process] TXT fallback ({len(urls)}): {txt_out}")


# ── Mode 2: Ehole Excel → beautified ───────────────────
def beautify_ehole(input_file, output_file):
    print(f"[process] beautify ehole: {input_file}")
    if input_file != output_file:
        shutil.copy2(input_file, output_file)

    try:
        wb = load_workbook(output_file)
        ws = wb.active
        if ws.max_row <= 1:
            print("[process] ehole result empty")
            wb.save(output_file)
            return

        ncols = ws.max_column
        style_header(ws, 1, ncols)
        if ws.max_row > 1:
            style_body(ws, 2, ws.max_row, ncols)
        auto_width(ws, 60)

        # URL links
        header_vals = [str(c.value or "") for c in ws[1]]
        for kw in ["url", "网址", "URL"]:
            for i, hv in enumerate(header_vals):
                if kw.lower() in hv.lower():
                    add_url_links(ws, i + 1)
                    break

        wb.save(output_file)
        print(f"[process] beautified: {output_file}")

        # Build summary tab
        ws_summary = wb.create_sheet("summary", 0)
        ws_summary["A1"] = "Ehole Fingerprint Summary"
        ws_summary["A1"].font = Font(bold=True, size=14, color="2F5496")
        ws_summary["A3"] = "Total records"
        ws_summary["B3"] = ws.max_row - 1

        # Count by framework/component
        frame_col = None
        for i, hv in enumerate(header_vals):
            if any(k in hv.lower() for k in ["framework", "component", "指纹", "中间件"]):
                frame_col = i + 1
                break
        if frame_col:
            counts = {}
            for r in range(2, ws.max_row + 1):
                v = str(ws.cell(row=r, column=frame_col).value or "")
                if v and v != "nan":
                    counts[v] = counts.get(v, 0) + 1
            if counts:
                ws_summary["A5"] = "Fingerprint Distribution"
                ws_summary["A5"].font = SUB_HEADER_FONT
                ws_summary["A5"].fill = SUB_HEADER_FILL
                ws_summary["B5"].fill = SUB_HEADER_FILL
                for idx, (k, v) in enumerate(sorted(counts.items(), key=lambda x: -x[1])):
                    ws_summary.cell(row=6 + idx, column=1, value=k)
                    ws_summary.cell(row=6 + idx, column=2, value=v)
                ws_summary.column_dimensions["A"].width = 40
                ws_summary.column_dimensions["B"].width = 15

        wb.save(output_file)
        print(f"[process] summary added: {output_file}")

    except Exception as e:
        print(f"[process] beautify error: {e}")


# ── Mode 3: Port scan summary ──────────────────────────
def add_port_summary(port_excel_path):
    """Add a summary sheet to the port scan Excel"""
    try:
        wb = load_workbook(port_excel_path)
        ws = wb.active
        if "summary" in [s.title for s in wb.worksheets]:
            return

        ncols = ws.max_column
        header_vals = [str(c.value or "") for c in ws[1]]

        # Find IP + port columns
        ip_col = port_col = service_col = None
        for i, hv in enumerate(header_vals):
            h = hv.lower()
            if "ip" in h:
                ip_col = i + 1
            elif "port" in h or "端口" in h:
                port_col = i + 1
            elif "service" in h or "服务" in h:
                service_col = i + 1

        ws_sum = wb.create_sheet("summary", 0)
        ws_sum["A1"] = "Port Scan Summary"
        ws_sum["A1"].font = Font(bold=True, size=14, color="2F5496")

        total = ws.max_row - 1
        ws_sum["A3"] = "Open ports found"; ws_sum["B3"] = total

        # Port distribution
        if port_col:
            port_counts = {}
            for r in range(2, ws.max_row + 1):
                p = str(ws.cell(row=r, column=port_col).value or "")
                if p:
                    port_counts[p] = port_counts.get(p, 0) + 1
            if port_counts:
                ws_sum["A5"] = "Top Ports"
                ws_sum["A5"].font = SUB_HEADER_FONT
                ws_sum["A5"].fill = SUB_HEADER_FILL
                ws_sum["B5"].fill = SUB_HEADER_FILL
                for idx, (p, c) in enumerate(sorted(port_counts.items(), key=lambda x: -x[1])[:30]):
                    ws_sum.cell(row=6 + idx, column=1, value=p)
                    ws_sum.cell(row=6 + idx, column=2, value=c)

        if service_col:
            svc_counts = {}
            for r in range(2, ws.max_row + 1):
                v = str(ws.cell(row=r, column=service_col).value or "").strip()
                if v and v != "nan":
                    svc_counts[v] = svc_counts.get(v, 0) + 1
            if svc_counts:
                start_row = 8 + (port_col and len(port_counts) or 0)
                ws_sum.cell(row=start_row, column=1, value="Top Services")
                ws_sum.cell(row=start_row, column=1).font = SUB_HEADER_FONT
                ws_sum.cell(row=start_row, column=1).fill = SUB_HEADER_FILL
                ws_sum.cell(row=start_row, column=2).fill = SUB_HEADER_FILL
                for idx, (s, c) in enumerate(sorted(svc_counts.items(), key=lambda x: -x[1])[:20]):
                    ws_sum.cell(row=start_row + 1 + idx, column=1, value=s)
                    ws_sum.cell(row=start_row + 1 + idx, column=2, value=c)

        ws_sum.column_dimensions["A"].width = 30
        ws_sum.column_dimensions["B"].width = 12
        wb.save(port_excel_path)
        print(f"[process] port summary added: {port_excel_path}")
    except Exception as e:
        print(f"[process] add_port_summary error: {e}")


# ── Main ────────────────────────────────────────────────
def main():
    if len(sys.argv) < 3:
        print("Usage:")
        print("  spray JSON:  python process_data.py <input.json> <output.xlsx>")
        print("  beautify:    python process_data.py <input.xlsx> <output.xlsx>")
        sys.exit(1)

    inp, out = sys.argv[1], sys.argv[2]
    ext = os.path.splitext(inp)[1].lower()

    if ext == ".json":
        process_spray_json(inp, out)
    elif ext in (".xlsx", ".xls"):
        beautify_ehole(inp, out)
    else:
        print(f"[process] unknown extension: {ext}")


if __name__ == "__main__":
    main()
