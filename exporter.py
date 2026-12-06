"""Excel export for JobTracker using openpyxl."""

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


# Export column definitions: (header, field_getter)
COLUMNS = [
    ("公司", lambda j, cl_map, jd_map: j.company or ""),
    ("职位", lambda j, cl_map, jd_map: j.title or ""),
    ("状态", lambda j, cl_map, jd_map: j.status or ""),
    ("薪资", lambda j, cl_map, jd_map: j.salary or ""),
    ("地点", lambda j, cl_map, jd_map: j.location or ""),
    ("投放日期", lambda j, cl_map, jd_map: j.applied_date or ""),
    ("求职信摘要", lambda j, cl_map, jd_map: _summary(cl_map.get(j.id), 100)),
    ("职位描述摘要", lambda j, cl_map, jd_map: _summary(jd_map.get(j.id), 100)),
]


def _summary(obj, max_len: int) -> str:
    """Extract content text and truncate to max_len characters."""
    if obj is None:
        return ""
    text = getattr(obj, "content", "") or ""
    if len(text) > max_len:
        return text[:max_len] + "..."
    return text


HEADER_FONT = Font(name="Arial", bold=True, size=11)
HEADER_FILL = PatternFill(start_color="B8CCE4", end_color="B8CCE4", fill_type="solid")
HEADER_ALIGNMENT = Alignment(horizontal="center", vertical="center")


def export_to_excel(jobs, cover_letters_map, descriptions_map, filepath: str) -> str:
    """Export jobs to an Excel file.

    Args:
        jobs: list of Job objects
        cover_letters_map: dict job_id -> CoverLetter
        descriptions_map: dict job_id -> JobDescription
        filepath: output .xlsx path

    Returns:
        The filepath on success.

    Raises:
        ValueError: if no jobs to export.
        Exception: on write failure.
    """
    if not jobs:
        raise ValueError("没有可导出的职位记录")

    wb = Workbook()
    ws = wb.active
    ws.title = "求职记录"

    # Write header row
    for col_idx, (header, _) in enumerate(COLUMNS, 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGNMENT

    # Write data rows
    for row_idx, job in enumerate(jobs, 2):
        for col_idx, (_, getter) in enumerate(COLUMNS, 1):
            value = getter(job, cover_letters_map, descriptions_map)
            ws.cell(row=row_idx, column=col_idx, value=value or "")

    # Auto-fit column widths (sample first 100 + last 10 rows for performance)
    import unicodedata

    def _cell_width(val: str) -> int:
        """Estimate display width treating CJK fullwidth chars as 2-wide."""
        return sum(2 if unicodedata.east_asian_width(c) in ('W', 'F') else 1
                   for c in val)

    total_rows = len(jobs)
    sample_rows = set(range(2, min(102, total_rows + 2)))  # first 100 data rows
    if total_rows > 100:
        sample_rows.update(range(max(102, total_rows + 1), total_rows + 2))  # last 10
    sample_rows = sorted(sample_rows)

    for col_idx in range(1, len(COLUMNS) + 1):
        max_len = _cell_width(str(ws.cell(row=1, column=col_idx).value or ""))
        for row_idx in sample_rows:
            cell_val = ws.cell(row=row_idx, column=col_idx).value
            if cell_val:
                max_len = max(max_len, _cell_width(str(cell_val)))
        # Cap at 60 chars, min 10
        width = min(max(max_len + 4, 10), 60)
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    wb.save(filepath)
    return filepath
