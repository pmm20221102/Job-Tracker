"""Tests for Excel exporter."""
import os
import tempfile
import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from models import Job, CoverLetter, JobDescription
from database import Database
from exporter import export_to_excel, _summary


@pytest.fixture
def db():
    """Create a temporary database for testing."""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    database = Database(db_path=tmp.name)
    yield database
    database.close()
    os.unlink(tmp.name)


@pytest.fixture
def sample_jobs(db):
    """Insert sample jobs and return them."""
    jobs = [
        Job(company="Google", title="SWE", status="已投递",
            salary="30k", location="Beijing", applied_date="2026-01-01"),
        Job(company="Microsoft", title="PM", status="面试中",
            salary="25k", location="Shanghai"),
        Job(company="Apple", title="QA"),
    ]
    for j in jobs:
        db.add_job(j)
    return db.get_all_jobs()


def test_export_basic(sample_jobs):
    """Basic export produces a valid xlsx with correct row count."""
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        result = export_to_excel(sample_jobs, {}, {}, path)
        assert result == path
        assert os.path.exists(path)

        wb = load_workbook(path)
        ws = wb.active
        # 1 header + 3 data rows
        assert ws.max_row == 4
        assert ws.max_column == 8
        wb.close()
    finally:
        os.unlink(path)


def test_export_header_style(sample_jobs):
    """Header row has bold font and blue fill."""
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        export_to_excel(sample_jobs, {}, {}, path)
        wb = load_workbook(path)
        ws = wb.active
        header_cell = ws.cell(row=1, column=1)
        assert header_cell.font.bold is True
        assert header_cell.fill.start_color.rgb == "00B8CCE4"
        # Check header text
        headers = [ws.cell(row=1, column=c).value for c in range(1, 9)]
        assert headers == ["公司", "职位", "状态", "薪资", "地点", "投放日期",
                           "求职信摘要", "职位描述摘要"]
        wb.close()
    finally:
        os.unlink(path)


def test_export_with_cover_letter(sample_jobs, db):
    """Cover letter summary is included when present."""
    cl = CoverLetter(job_id=sample_jobs[0].id, content="Dear Hiring Manager, " + "x" * 200)
    db.add_cover_letter(cl)
    cl_map = db.get_all_cover_letters()

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        export_to_excel(sample_jobs, cl_map, {}, path)
        wb = load_workbook(path)
        ws = wb.active
        # Row 2 is the first job (Google)
        cl_summary = ws.cell(row=2, column=7).value
        assert cl_summary.startswith("Dear Hiring Manager")
        assert cl_summary.endswith("...")
        assert len(cl_summary) == 103  # 100 chars + "..."
        wb.close()
    finally:
        os.unlink(path)


def test_export_empty_jobs():
    """Exporting empty list raises ValueError."""
    with pytest.raises(ValueError, match="没有可导出的职位记录"):
        export_to_excel([], {}, {}, "/tmp/should_not_exist.xlsx")


def test_export_with_job_description(sample_jobs, db):
    """Job description summary is included."""
    jd = JobDescription(job_id=sample_jobs[1].id, content="We are looking for a PM " + "z" * 150)
    db.save_job_description(jd)
    jd_map = db.get_all_job_descriptions()

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        export_to_excel(sample_jobs, {}, jd_map, path)
        wb = load_workbook(path)
        ws = wb.active
        # Row 3 is the second job (Microsoft)
        jd_summary = ws.cell(row=3, column=8).value
        assert "We are looking for a PM" in jd_summary
        assert len(jd_summary) <= 103  # truncated
        wb.close()
    finally:
        os.unlink(path)


def test_export_no_cl_jd_shows_empty(sample_jobs):
    """When no CL/JD maps, summary columns are empty."""
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        export_to_excel(sample_jobs, {}, {}, path)
        wb = load_workbook(path)
        ws = wb.active
        # openpyxl reads empty cells as None
        assert not ws.cell(row=2, column=7).value
        assert not ws.cell(row=2, column=8).value
        wb.close()
    finally:
        os.unlink(path)


def test_summary_short_text():
    """Short text is returned as-is."""
    cl = CoverLetter(job_id=1, content="Hello World")
    assert _summary(cl, 100) == "Hello World"


def test_summary_none_object():
    """None object returns empty string."""
    assert _summary(None, 100) == ""


def test_summary_empty_content():
    """Object with empty content returns empty string."""
    cl = CoverLetter(job_id=1, content="")
    assert _summary(cl, 100) == ""


def test_export_column_widths(sample_jobs):
    """Column widths are set (non-zero)."""
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        export_to_excel(sample_jobs, {}, {}, path)
        wb = load_workbook(path)
        ws = wb.active
        for col_idx in range(1, 9):
            col_letter = get_column_letter(col_idx)
            dim = ws.column_dimensions[col_letter]
            assert dim.width >= 10
        wb.close()
    finally:
        os.unlink(path)


def test_database_get_all_cover_letters(db):
    """get_all_cover_letters returns correct mapping."""
    job = Job(company="Test", title="Dev")
    job_id = db.add_job(job)
    cl = CoverLetter(job_id=job_id, content="Test letter")
    db.add_cover_letter(cl)
    cl_map = db.get_all_cover_letters()
    assert job_id in cl_map
    assert cl_map[job_id].content == "Test letter"


def test_database_get_all_job_descriptions(db):
    """get_all_job_descriptions returns correct mapping."""
    job = Job(company="Test", title="Dev")
    job_id = db.add_job(job)
    jd = JobDescription(job_id=job_id, content="Test desc")
    db.save_job_description(jd)
    jd_map = db.get_all_job_descriptions()
    assert job_id in jd_map
    assert jd_map[job_id].content == "Test desc"
