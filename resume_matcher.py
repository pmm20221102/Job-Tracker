"""Resume-Job matching scorer: rule-based + optional Ollama LLM supplement."""

import os
import re
import json
import time
import logging
import fitz  # pymupdf
import requests
from pathlib import Path
from typing import Optional, Dict, Any, List
from datetime import datetime

logger = logging.getLogger(__name__)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
DEBUG_DIR = Path(__file__).parent / "output" / "debug"


# ── Debug Output ──────────────────────────────────────────────────────────────

def _ensure_debug_dir():
    """Create debug output directory if it doesn't exist."""
    DEBUG_DIR.mkdir(parents=True, exist_ok=True)


def _save_debug(filename: str, data: Any, is_json: bool = True):
    """Save debug data to file."""
    _ensure_debug_dir()
    filepath = DEBUG_DIR / filename
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            if is_json:
                json.dump(data, f, indent=2, ensure_ascii=False, default=str)
            else:
                f.write(str(data))
        logger.debug("Saved debug file: %s", filepath)
    except Exception as e:
        logger.warning("Failed to save debug file %s: %s", filepath, e)


# ── LLM Output Schema Validation ─────────────────────────────────────────────

REQUIRED_LLM_FIELDS = [
    "tech_score", "experience_score", "education_score",
    "location_score", "salary_score", "composite_score",
    "overall_reason", "matched_skills", "missing_skills",
]

VALID_MATCH_LEVELS = {"strong", "partial", "weak", "missing"}
VALID_CONFIDENCE = {"high", "medium", "low"}
VALID_IMPORTANCE = {"must-have", "nice-to-have", "implicit"}


def validate_llm_output(result: dict) -> dict:
    """Validate and sanitize LLM output. Returns cleaned result or fallback."""
    if not isinstance(result, dict):
        logger.warning("LLM output is not a dict, using fallback")
        return _get_fallback_result()

    # Check required fields
    missing_fields = [f for f in REQUIRED_LLM_FIELDS if f not in result]
    if missing_fields:
        logger.warning("LLM output missing fields: %s", missing_fields)
        for f in missing_fields:
            result[f] = 0 if "score" in f else ""

    # Validate scores are in range 0-100
    for key in ["tech_score", "experience_score", "education_score",
                "location_score", "salary_score", "composite_score"]:
        if key in result:
            try:
                val = int(result[key])
                result[key] = max(0, min(100, val))
            except (ValueError, TypeError):
                result[key] = 50

    # Validate lists
    for key in ["matched_skills", "missing_skills", "strengths", "weaknesses"]:
        if key in result and not isinstance(result[key], list):
            result[key] = []

    # Validate requirements_analysis if present
    if "requirements_analysis" in result:
        result["requirements_analysis"] = _validate_requirements_analysis(
            result["requirements_analysis"]
        )

    # Apply critical rule: if must-have missing, cap composite score
    if "must_have_missing" in result and result["must_have_missing"]:
        if result.get("composite_score", 0) > 60:
            logger.info("Capping composite score from %d to 60 due to missing must-haves",
                       result["composite_score"])
            result["composite_score"] = 60
            result["grade"] = "Moderate Match"

    return result


def _validate_requirements_analysis(analysis: list) -> list:
    """Validate requirements_analysis array."""
    if not isinstance(analysis, list):
        return []

    validated = []
    for item in analysis:
        if not isinstance(item, dict):
            continue

        # Ensure required fields with defaults
        item.setdefault("requirement", "Unknown requirement")
        item.setdefault("importance", "implicit")
        item.setdefault("match_level", "missing")
        item.setdefault("evidence", "")
        item.setdefault("has_practical_context", False)
        item.setdefault("gap", "")

        # Validate match_level
        if item["match_level"] not in VALID_MATCH_LEVELS:
            item["match_level"] = "missing"

        # Validate importance
        if item["importance"] not in VALID_IMPORTANCE:
            item["importance"] = "implicit"

        validated.append(item)

    return validated


def _get_fallback_result() -> dict:
    """Return fallback result when LLM fails completely."""
    return {
        "tech_score": 30,
        "tech_reason": "LLM analysis failed - using conservative estimate",
        "experience_score": 30,
        "experience_reason": "LLM analysis failed - using conservative estimate",
        "education_score": 30,
        "education_reason": "LLM analysis failed - using conservative estimate",
        "location_score": 30,
        "location_reason": "LLM analysis failed - using conservative estimate",
        "salary_score": 30,
        "salary_reason": "LLM analysis failed - using conservative estimate",
        "composite_score": 30,
        "overall_reason": "LLM analysis failed - conservative fallback applied",
        "matched_skills": [],
        "missing_skills": [],
        "strengths": [],
        "weaknesses": [],
        "must_have_missing": [],
        "overall_confidence": "low",
        "overall_risk": ["Unable to perform detailed analysis"],
        "requirements_analysis": [],
        "llm_enhanced": False,
    }


def _fix_truncated_json(text: str) -> str:
    """Attempt to fix truncated JSON by closing open brackets/strings.

    Returns fixed string if successful, None otherwise.
    """
    if not text:
        return None

    # Find the last complete JSON value
    # Try to find the last closing bracket
    last_brace = text.rfind('}')
    if last_brace == -1:
        return None

    # Truncate to last complete object and try to close
    truncated = text[:last_brace + 1]

    # Count open brackets
    open_braces = truncated.count('{') - truncated.count('}')
    open_brackets = truncated.count('[') - truncated.count(']')

    # Close any open brackets
    for _ in range(open_brackets):
        truncated += ']'

    # Close any open braces
    for _ in range(open_braces):
        truncated += '}'

    # Handle unclosed strings - find last unclosed quote
    # Count quotes outside of escaped positions
    in_string = False
    last_quote_pos = -1
    i = 0
    while i < len(truncated):
        if truncated[i] == '"' and (i == 0 or truncated[i-1] != '\\'):
            in_string = not in_string
            if in_string:
                last_quote_pos = i
        i += 1

    # If we're still in a string, close it
    if in_string and last_quote_pos >= 0:
        truncated = truncated[:last_quote_pos + 1]

    return truncated


# ── Constants ────────────────────────────────────────────────────────────────

SKILL_ALIASES = {
    "react.js": "react", "reactjs": "react",
    "vue.js": "vue", "vuejs": "vue",
    "angular.js": "angular", "angularjs": "angular",
    "next.js": "nextjs", "nextjs": "nextjs",
    "node.js": "nodejs", "nodejs": "nodejs",
    "express.js": "express", "expressjs": "express",
    "spring boot": "springboot", "springboot": "springboot",
    "django": "django", "flask": "flask", "fastapi": "fastapi",
    "c#": "csharp", "csharp": "csharp",
    "c++": "cpp", "cpp": "cpp",
    ".net": "dotnet", "asp.net": "dotnet",
    "postgres": "postgresql", "postgresql": "postgresql",
    "mongo": "mongodb", "mongodb": "mongodb",
    "amazon web services": "aws", "aws": "aws",
    "microsoft azure": "azure", "azure": "azure",
    "google cloud": "gcp", "gcp": "gcp",
}

TECH_KEYWORDS = [
    "python", "java", "javascript", "typescript", "c#", "c++", "go", "rust",
    "react", "vue", "angular", "nextjs", "nodejs", "express",
    "spring", "django", "flask", "fastapi",
    "html", "css", "tailwind", "sass",
    "mysql", "postgresql", "mongodb", "redis", "elasticsearch",
    "docker", "kubernetes", "terraform", "jenkins", "gitlab",
    "aws", "azure", "gcp",
    "tensorflow", "pytorch", "scikit-learn", "pandas", "numpy",
    "git", "linux", "nginx", "graphql", "rest", "grpc",
    "machine learning", "deep learning", "nlp", "computer vision",
    "sql", "nosql",
    "flutter", "swift", "kotlin", "react native",
    "customtkinter", "tkinter", "sqlite", "ollama", "pymupdf", "playwright",
    "camoufox", "pyinstaller",
]

EDUCATION_LEVELS = {
    "high school": 1, "high school": 1,
    "associate": 2, "专科": 2, "associate": 2,
    "bachelor": 3, "bachelor": 3, "bachelor": 3, "b.sc": 3, "b.s.": 3, "ba": 3,
    "master": 4, "graduate": 4, "master": 4, "m.sc": 4, "m.s.": 4, "ma": 4, "mba": 4,
    "phd": 5, "doctor": 5, "phd": 5, "ph.d": 5,
}

CITY_ALIASES = {
    "北京": ["beijing", "bj", "北京"],
    "上海": ["shanghai", "sh", "上海"],
    "深圳": ["shenzhen", "sz", "深圳"],
    "广州": ["guangzhou", "gz", "广州"],
    "杭州": ["hangzhou", "hz", "杭州"],
    "成都": ["chengdu", "cd", "成都"],
    "南京": ["nanjing", "nj", "南京"],
    "武汉": ["wuhan", "武汉"],
    "西安": ["xian", "xi'an", "西安"],
    "苏州": ["suzhou", "苏州"],
    "远程": ["remote", "wfh", "work from home"],
}

DIMENSION_WEIGHTS = {
    "tech": 0.30,
    "experience": 0.25,
    "education": 0.15,
    "location": 0.15,
    "salary": 0.15,
}

SCORING_PROMPT = """Analyze job-resume match. Be EVIDENCE-BASED and CONSERVATIVE.

## Resume
{resume_text}

## Job Description
{job_text}

## Rules
1. Cite resume evidence for every judgment
2. No practical context = "weak", never "strong"
3. If JD has no salary info → salary_score = 40-50
4. If JD "Vor Ort" and resume different city → location_score = 40-60
5. If must_have missing → composite_score max 60

## Output JSON (ALL fields required)
{{
  "tech_score": <0-100>,
  "tech_reason": "One sentence",
  "experience_score": <0-100>,
  "experience_reason": "One sentence",
  "education_score": <0-100>,
  "education_reason": "One sentence",
  "location_score": <0-100>,
  "location_reason": "One sentence",
  "salary_score": <0-100>,
  "salary_reason": "One sentence",
  "composite_score": <0-100>,
  "overall_reason": "2-3 sentences",
  "matched_skills": ["skill1", "skill2"],
  "missing_skills": ["skill1", "skill2"],
  "must_have_missing": ["item1"],
  "overall_confidence": "high|medium|low",
  "overall_risk": ["risk1"],
  "requirements_analysis": [
    {{
      "requirement": "JD requirement text",
      "importance": "must-have|nice-to-have|implicit",
      "match_level": "strong|partial|weak|missing",
      "evidence": "Resume quote or 'Keine Evidenz'",
      "has_practical_context": true/false,
      "gap": "Gap if not strong"
    }}
  ]
}}

Output ONLY valid JSON."""


# ── File Parsing ─────────────────────────────────────────────────────────────


def preprocess_job_description(text: str) -> str:
    """Extract key sections from job description text.

    Focuses on: Responsibilities, Requirements, Skills, Qualifications,
    What you bring, Nice to have, Benefits, etc.
    Removes: navigation, footers, ads, boilerplate.
    """
    if not text:
        return text

    lines = text.split("\n")
    result_lines = []
    in_relevant_section = False
    skip_until_section = False

    # Section headers that indicate relevant content (English + German)
    relevant_headers = [
        # English
        r"responsibilit", r"duties", r"what you.?ll do", r"role",
        r"requirement", r"qualif", r"essential", r"must.?have",
        r"skill", r"tech", r"experience", r"education",
        r"what you bring", r"nice.?to.?have", r"preferred", r"bonus",
        r"about the role", r"about the job", r"about us",
        r"benefit", r"offer", r"what we offer", r"perks",
        r"your profile", r"your background", r"who you are",
        r"we expect", r"we offer", r"joining us",
        # German
        r"stellenbeschreibung", r"aufgaben", r"verantwortlich",
        r"anforderung", r"anforderungen", r"qualifikation",
        r"kenntnisse", r"fertigkeiten", r"erfahrung", r"bildung",
        r"was sie mitbringen", r"was wir bieten", r"ihr profil",
        r"ihre aufgaben", r"ihre qualifikation", r"sie bringen mit",
        r"wir bieten", r"unternehmensbeschreibung", r"über uns",
        r"technisch", r"idealerweise", r"wünschenswert",
    ]

    # Section headers that indicate irrelevant content
    irrelevant_headers = [
        r"similar", r"related", r"also viewed", r"people also",
        r"sign.?in", r"log.?in", r"apply now", r"share",
        r"report", r"save", r"cookie", r"privacy",
        r"impressum", r"datenschutz", r"agb", r"kontakt",
    ]

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if in_relevant_section:
                result_lines.append("")
            continue

        # Check if this is a section header (short line, possibly bold/caps)
        is_header = len(stripped) < 80 and (
            stripped.isupper() or
            stripped.endswith(":") or
            any(h in stripped.lower() for h in relevant_headers)
        )

        # Check if it's an irrelevant section
        if any(h in stripped.lower() for h in irrelevant_headers):
            in_relevant_section = False
            skip_until_section = True
            continue

        if is_header:
            skip_until_section = False
            if any(h in stripped.lower() for h in relevant_headers):
                in_relevant_section = True
            elif any(h in stripped.lower() for h in irrelevant_headers):
                in_relevant_section = False

        if in_relevant_section or not skip_until_section:
            # Skip very short lines that are likely UI elements
            if len(stripped) > 3:
                result_lines.append(stripped)

    cleaned = "\n".join(result_lines).strip()

    # If preprocessing removed too much, fall back to original
    if len(cleaned) < len(text) * 0.3:
        return text

    return cleaned

def _extract_pdf_text_structured(doc) -> str:
    """Extract text from PDF with better structure preservation.

    Handles multi-column layouts, tables, and preserves section ordering.
    """
    all_text = []

    for page_num in range(len(doc)):
        page = doc[page_num]

        # Method 1: Try dict mode for structured extraction
        try:
            text_dict = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
            page_text = _parse_text_dict(text_dict)
            if page_text.strip():
                all_text.append(page_text)
                continue
        except Exception:
            pass

        # Method 2: Fallback to basic text with blocks
        try:
            blocks = page.get_text("blocks")
            page_lines = []
            for block in blocks:
                if block[6] == 0:  # text block (not image)
                    text_content = block[4].strip()
                    if text_content:
                        page_lines.append(text_content)
            if page_lines:
                all_text.append("\n".join(page_lines))
                continue
        except Exception:
            pass

        # Method 3: Simple text extraction
        text = page.get_text()
        if text.strip():
            all_text.append(text)

    return "\n\n".join(all_text)


def _parse_text_dict(text_dict: dict) -> str:
    """Parse PyMuPDF text dict output into clean text.

    The dict contains blocks -> lines -> spans with font info.
    We use font size to detect headings vs body text.
    """
    lines = []

    for block in text_dict.get("blocks", []):
        if block.get("type") != 0:  # skip image blocks
            continue

        block_lines = []
        for line in block.get("lines", []):
            line_text = ""
            max_font_size = 0

            for span in line.get("spans", []):
                text = span.get("text", "")
                font_size = span.get("size", 12)
                line_text += text
                max_font_size = max(max_font_size, font_size)

            line_text = line_text.strip()
            if not line_text:
                continue

            # Detect headings by font size (larger than 12pt)
            if max_font_size >= 14:
                block_lines.append(f"\n{line_text}")
            else:
                block_lines.append(line_text)

        if block_lines:
            lines.append("\n".join(block_lines))

    return "\n".join(lines)


def _extract_tables_from_pdf(doc) -> str:
    """Try to extract table data from PDF pages."""
    tables_text = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        try:
            # PyMuPDF table extraction (available in newer versions)
            tabs = page.find_tables()
            if tabs and tabs.tables:
                for tab in tabs.tables:
                    table_data = tab.extract()
                    if table_data:
                        # Convert table to text representation
                        for row in table_data:
                            row_text = " | ".join(str(cell) if cell else "" for cell in row)
                            if row_text.strip():
                                tables_text.append(row_text)
        except Exception:
            # Table extraction not available or failed
            pass

    return "\n".join(tables_text)


def parse_resume_file(file_path: str, max_size_mb: int = 10) -> str:
    """Extract text from a resume file (PDF or TXT).

    Uses multi-pass extraction for better quality:
    1. Structured text extraction with font info
    2. Block-based extraction for layout
    3. Table extraction for tabular data
    4. Fallback to simple text extraction

    Args:
        file_path: Path to the resume file.
        max_size_mb: Maximum allowed file size in MB (default 10).

    Raises:
        ValueError: If file is too large, encrypted, corrupted, unsupported,
                    or contains no extractable text (scanned/image-only PDF).
    """
    path = Path(file_path)
    suffix = path.suffix.lower()

    # File size check
    file_size_mb = path.stat().st_size / (1024 * 1024)
    if file_size_mb > max_size_mb:
        raise ValueError(f"File too large ({file_size_mb:.1f}MB > {max_size_mb}MB)，Please compress and try again")

    if suffix == ".pdf":
        try:
            doc = fitz.open(str(path))
            try:
                if doc.is_encrypted:
                    raise ValueError("PDF is encrypted, please provide an unencrypted version")

                # Multi-pass extraction
                text = _extract_pdf_text_structured(doc)

                # Try to extract tables if available
                try:
                    tables = _extract_tables_from_pdf(doc)
                    if tables:
                        text = text + "\n\n" + tables
                except Exception:
                    pass

            finally:
                doc.close()

            if not text.strip():
                raise ValueError("PDF has no extractable text (may be scanned/image-only, please provide text-based PDF)")

            # Clean up the extracted text
            text = _clean_resume_text(text)
            return text.strip()

        except fitz.FileDataError:
            raise ValueError("PDF file is corrupted or invalid, please check file integrity")
        except ValueError:
            raise  # re-raise our own ValueError (encrypted, empty, etc.)
    elif suffix == ".txt":
        return path.read_text(encoding="utf-8").strip()
    else:
        raise ValueError(f"Unsupported file type: {suffix} (only PDF/TXT supported)")


def _clean_resume_text(text: str) -> str:
    """Clean extracted resume text for better analysis."""
    import re as _re

    # Remove excessive whitespace but preserve paragraph breaks
    text = _re.sub(r'[ \t]+', ' ', text)
    text = _re.sub(r'\n{3,}', '\n\n', text)

    # Remove common PDF artifacts
    text = _re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text)

    # Fix broken words (hyphenated line breaks)
    text = _re.sub(r'(\w)-\n(\w)', r'\1\2', text)

    # Normalize bullet points
    text = _re.sub(r'[•●○◦‣⁃]\s*', '• ', text)

    return text


# ── Tech Stack Matching ──────────────────────────────────────────────────────

def extract_tech_keywords(text: str) -> set:
    """Extract normalized tech keywords from text."""
    text_lower = text.lower()
    found = set()

    for keyword in TECH_KEYWORDS:
        pattern = r'\b' + re.escape(keyword) + r'\b'
        if re.search(pattern, text_lower):
            found.add(keyword)

    normalized = set()
    for skill in found:
        normalized.add(SKILL_ALIASES.get(skill, skill))

    return normalized


def score_tech_match(resume_text: str, job_text: str) -> dict:
    """Tech stack match score (0-100)."""
    resume_skills = extract_tech_keywords(resume_text)
    job_skills = extract_tech_keywords(job_text)

    if not job_skills:
        return {"score": 50, "matched": [], "missing": [], "extra": [],
                "reason": "Job description does not mention specific technical requirements"}

    matched = resume_skills & job_skills
    missing = job_skills - resume_skills
    extra = resume_skills - job_skills

    match_ratio = len(matched) / len(job_skills)
    score = min(100, int(match_ratio * 100))

    return {
        "score": score,
        "matched": sorted(matched),
        "missing": sorted(missing),
        "extra": sorted(extra),
        "reason": f"Matched {len(matched)}/{len(job_skills)} technical requirements"
    }


# ── Experience Matching ──────────────────────────────────────────────────────

def extract_years_of_experience(text: str) -> Optional[float]:
    """Extract required work years from job text. None if not found."""
    patterns = [
        r'(\d+)\+?\s*years?\s*(?:of\s+)?(?:experience|work)',
        r'experience\s*[:：]\s*(\d+)\+?\s*years?',
        r'(\d+)\+?\s*years(?:\+|approx\.)?\s*(?:work|relevant|development)?\s*(?:experience)?',
        r'(\d+)\s*[-–]\s*(\d+)\s*years?',
        r'(\d+)\s*[-–]\s*(\d+)\s*years',
        r'(\d+)\+?\s*年(?:以上|左右)?(?:工作|相关|开发)?(?:经验|经历)',
        r'(\d+)\s*[-–至]\s*(\d+)\s*年',
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            groups = match.groups()
            if len(groups) == 2 and groups[1]:
                return (float(groups[0]) + float(groups[1])) / 2
            return float(groups[0])

    level_hints = [
        (r'\b(?:junior|entry[- ]level|internship|intern)\b', 1),
        (r'\b(?:mid[- ]level|mid-level|3[-+]?\s*years)\b', 3),
        (r'\b(?:senior|senior|lead|principal)\b', 5),
        (r'\b(?:staff|architect|expert)\b', 8),
    ]
    for pattern, default_years in level_hints:
        if re.search(pattern, text, re.IGNORECASE):
            return float(default_years)

    return None


def extract_resume_years(resume_text: str) -> float:
    """Infer actual work years from resume date ranges."""
    from datetime import datetime

    date_patterns = [
        r'(\d{4})[./years-](\d{1,2})?\s*[-–to]+\s*(\d{4})[./years-](\d{1,2})?',
        r'(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+(\d{4})\s*[-–]\s*(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+)?(\d{4}|[Pp]resent|present|present)',
    ]

    total_months = 0
    current_year = datetime.now().year

    for pattern in date_patterns:
        matches = re.finditer(pattern, resume_text, re.IGNORECASE)
        for m in matches:
            try:
                start_year = int(m.group(1))
                end_str = m.group(3) if len(m.groups()) >= 3 else m.group(2)
                if end_str.lower() in ('present', 'present', 'present', 'current'):
                    end_year = current_year
                else:
                    end_year = int(end_str)
                total_months += (end_year - start_year) * 12
            except (ValueError, IndexError):
                continue

    if total_months > 0:
        return round(total_months / 12, 1)

    return 0.0


def score_experience_match(resume_text: str, job_text: str) -> dict:
    """Experience match score (0-100)."""
    required = extract_years_of_experience(job_text)
    actual = extract_resume_years(resume_text)

    if required is None:
        return {"score": 60, "required": None, "actual": actual,
                "reason": "Job does not specify required work experience"}

    if actual >= required:
        excess = actual - required
        score = min(100, 80 + int(excess * 2))
    else:
        ratio = actual / required if required > 0 else 0
        score = max(0, int(ratio * 80))

    return {
        "score": score,
        "required": required,
        "actual": actual,
        "reason": f"required{required}years，Resume shows{actual}years"
    }


# ── Education Matching ───────────────────────────────────────────────────────

def extract_education_level(text: str) -> int:
    """Extract highest education level (numeric)."""
    text_lower = text.lower()
    max_level = 0
    for keyword, level in EDUCATION_LEVELS.items():
        if keyword in text_lower:
            max_level = max(max_level, level)
    return max_level


def score_education_match(resume_text: str, job_text: str) -> dict:
    """Education match score (0-100), including when no level is specified."""
    required = extract_education_level(job_text)
    actual = extract_education_level(resume_text)

    level_names = {v: k for k, v in EDUCATION_LEVELS.items()}

    if required == 0:
        return {"score": 60, "required": "Not specified", "actual": level_names.get(actual, "Unknown"),
                "reason": "Job does not specify education requirement - cannot fully assess"}

    if actual >= required:
        score = min(100, 80 + (actual - required) * 10)
    else:
        diff = required - actual
        score = max(0, 100 - diff * 30)

    return {
        "score": score,
        "required": level_names.get(required, str(required)),
        "actual": level_names.get(actual, str(actual)),
        "reason": f"required{level_names.get(required, '?')}，Resume{level_names.get(actual, '?')}"
    }


# ── Location Matching ────────────────────────────────────────────────────────

def normalize_city(city: str) -> str:
    """Normalize city name."""
    city_lower = city.lower().strip()
    for standard, aliases in CITY_ALIASES.items():
        if city_lower in [a.lower() for a in aliases]:
            return standard
    return city


def extract_location(text: str) -> dict:
    """Extract location info from text."""
    text_lower = text.lower()

    remote_patterns = [r'\bremote\b', r'远程', r'Work from home', r'wfh', r'work\s+from\s+home']
    is_remote = any(re.search(p, text_lower) for p in remote_patterns)

    hybrid_patterns = [r'\bhybrid\b', r'Hybrid', r'Flexible work', r'Flexible']
    is_hybrid = any(re.search(p, text_lower) for p in hybrid_patterns)

    cities = []
    for city, aliases in CITY_ALIASES.items():
        for alias in aliases:
            if re.search(r'\b' + re.escape(alias) + r'\b', text_lower):
                cities.append(city)
                break

    return {
        "cities": list(set(cities)),
        "is_remote": is_remote,
        "is_hybrid": is_hybrid,
    }


def score_location_match(resume_text: str, job_text: str) -> dict:
    """Location match score (0-100)."""
    job_loc = extract_location(job_text)
    resume_loc = extract_location(resume_text)

    if job_loc["is_remote"]:
        return {"score": 90, "reason": "Job supports remote work",
                "job_location": job_loc, "resume_location": resume_loc}

    if job_loc["cities"] and resume_loc["cities"]:
        overlap = set(job_loc["cities"]) & set(resume_loc["cities"])
        if overlap:
            score = 95
            reason = f"Location match: {', '.join(overlap)}"
        else:
            score = 30
            reason = f"Location mismatch: Job{job_loc['cities']}，Resume{resume_loc['cities']}"
    elif not job_loc["cities"]:
        score = 50
        reason = "Job does not specify location"
    else:
        score = 40
        reason = "Resume does not specify desired location"

    return {"score": score, "reason": reason,
            "job_location": job_loc, "resume_location": resume_loc}


# ── Salary Matching ──────────────────────────────────────────────────────────

def extract_salary(text: str):
    """Extract salary range, return (min, max) in k/month. None if not found."""
    patterns = [
        r'(\d+(?:\.\d+)?)\s*[kK]\s*[-–toto]+\s*(\d+(?:\.\d+)?)\s*[kK]',
        r'(\d+(?:\.\d+)?)\s*[-–toto]+\s*(\d+(?:\.\d+)?)\s*(?:/months||/months)',
        r'(\d+(?:\.\d+)?)\s*[-–toto]+\s*(\d+(?:\.\d+)?)\s*(?:0000/years|w/years|0000|w)',
        r'\$\s*([\d,]+)\s*[-–]\s*\$\s*([\d,]+)',
        r'years salary\s*(\d+(?:\.\d+)?)\s*[-–toto]+\s*(\d+(?:\.\d+)?)\s*(?:0000|w)',
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            low = float(match.group(1).replace(',', ''))
            high = float(match.group(2).replace(',', ''))

            segment = text[match.start():match.end()]
            if '0000' in segment or 'w' in segment.lower():
                low = low * 10 / 12
                high = high * 10 / 12
            elif 'k' in segment.lower():
                pass
            elif low > 1000:
                low = low / 1000
                high = high / 1000

            return (low, high)

    return (None, None)


def score_salary_match(resume_text: str, job_text: str) -> dict:
    """Salary range match score (0-100), with a neutral score for missing data."""
    job_min, job_max = extract_salary(job_text)
    resume_min, resume_max = extract_salary(resume_text)

    if job_min is None or resume_min is None:
        missing = []
        if job_min is None:
            missing.append("Job salary")
        if resume_min is None:
            missing.append("Resume expected salary")
        return {"score": 50, "reason": f"{' and '.join(missing)} not provided - cannot assess match",
                "job_range": (job_min, job_max), "resume_range": (resume_min, resume_max)}

    overlap_min = max(job_min, resume_min)
    overlap_max = min(job_max, resume_max)

    if overlap_min <= overlap_max:
        overlap = overlap_max - overlap_min
        job_range = job_max - job_min
        if job_range > 0:
            score = min(100, 80 + int(overlap / job_range * 20))
        else:
            score = 90
        reason = f"Salary ranges overlap ({overlap_min:.0f}k-{overlap_max:.0f}k/months)"
    else:
        if resume_min > job_max:
            gap = (resume_min - job_max) / job_max * 100
            score = max(0, 50 - int(gap))
            reason = f"Expected salary({resume_min:.0f}k)Exceeds job salary range({job_max:.0f}k)"
        else:
            score = 95
            reason = f"Job salary({job_min:.0f}k-{job_max:.0f}k)Exceeds expectations({resume_min:.0f}k)"

    return {
        "score": score,
        "reason": reason,
        "job_range": (job_min, job_max),
        "resume_range": (resume_min, resume_max),
    }


# ── Composite Scoring ────────────────────────────────────────────────────────

def calculate_composite_score(scores: dict) -> dict:
    """Calculate weighted composite score (0-100)."""
    weighted_sum = 0
    for dimension, weight in DIMENSION_WEIGHTS.items():
        if dimension in scores:
            weighted_sum += scores[dimension] * weight

    composite = int(weighted_sum)

    if composite >= 80:
        grade = "Excellent Match"
    elif composite >= 60:
        grade = "Good Match"
    elif composite >= 40:
        grade = "Moderate Match"
    else:
        grade = "Poor Match"

    return {"composite_score": composite, "grade": grade}


# ── Ollama LLM ───────────────────────────────────────────────────────────────

def call_ollama_scoring(resume_text: str, job_text: str,
                        model: str = "mistral",
                        timeout: int = 180,
                        retries: int = 2) -> dict:
    """Call Ollama for semantic matching score.

    Preprocesses job description to extract key sections before scoring.
    Includes debug output and schema validation.
    Uses longer timeout (180s) and retries with exponential backoff.
    """
    # Preprocess job description to focus on relevant sections
    processed_job_text = preprocess_job_description(job_text)

    prompt = SCORING_PROMPT.format(
        resume_text=resume_text[:6000],
        job_text=processed_job_text[:6000],
    )

    # Save debug files
    _save_debug("extracted_resume_text.txt", resume_text[:6000], is_json=False)
    _save_debug("extracted_jd_text.txt", processed_job_text[:6000], is_json=False)
    _save_debug("llm_prompt.txt", prompt, is_json=False)

    last_error = None
    for attempt in range(retries + 1):
        try:
            response = requests.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                    "options": {
                        "temperature": 0.2,  # Lower temperature for more consistent output
                        "num_predict": 4096,  # Increased from 2048 to handle detailed analysis
                    }
                },
                timeout=timeout,
            )
            response.raise_for_status()

            result = response.json()
            raw_response = result["response"]

            # Save raw LLM response for debugging
            _save_debug("llm_raw_response.txt", raw_response, is_json=False)

            # Parse with retry on truncated JSON
            parsed = None
            try:
                parsed = json.loads(raw_response)
            except json.JSONDecodeError as e:
                logger.warning("LLM JSON parse error (attempt %d): %s", attempt + 1, e)
                # Try to fix truncated JSON
                fixed = _fix_truncated_json(raw_response)
                if fixed:
                    try:
                        parsed = json.loads(fixed)
                        logger.info("Successfully recovered truncated JSON")
                    except json.JSONDecodeError:
                        pass

            if parsed is None:
                logger.error("Failed to parse LLM response after attempts")
                if attempt < retries:
                    time.sleep(1)
                    continue
                return _get_fallback_result()

            validated = validate_llm_output(parsed)

            # Save validated result
            _save_debug("llm_validated_result.json", validated)

            return validated

        except requests.exceptions.ConnectionError as e:
            last_error = e
            if attempt < retries:
                wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                logger.warning("Ollama Connection failed, retrying in %ds (%d/%d)...",
                               wait_time, attempt + 1, retries)
                time.sleep(wait_time)
                continue
            raise Exception("Ollama Service unavailable. Please verify Ollama is started.") from e

        except requests.exceptions.Timeout as e:
            last_error = e
            if attempt < retries:
                wait_time = 2 ** attempt  # Exponential backoff
                logger.warning("Ollama Request timeout, retrying in %ds (%d/%d)...",
                               wait_time, attempt + 1, retries)
                time.sleep(wait_time)
                continue
            raise Exception(f"Ollama Request timeout (>{timeout}s)") from e

        except requests.exceptions.RequestException as e:
            raise Exception(f"Ollama Request failed: {e}") from e

        except json.JSONDecodeError as e:
            logger.warning("LLM returned invalid JSON (attempt %d/%d): %s",
                          attempt + 1, retries + 1, e)
            if attempt < retries:
                time.sleep(1)
                continue
            # Return fallback on final failure
            logger.error("All LLM attempts failed, using fallback result")
            return _get_fallback_result()


# ── Full Match Pipeline ──────────────────────────────────────────────────────

def has_high_confidence(rule_details: dict) -> bool:
    """Check if rule-based results have enough data to be reliable."""
    uncertain_prefixes = (
        "Not provided", "Not specified",
        "未提供", "未明确", "未指定",
    )
    uncertain_dims = [d for d, v in rule_details.items()
                      if v.get("reason", "").startswith(uncertain_prefixes)]
    return len(uncertain_dims) <= 1


def match_resume_to_job(resume_text: str, job_text: str,
                        use_llm: bool = True, model: str = "mistral") -> dict:
    """Full matching pipeline: rules + optional LLM supplement.

    Includes debug output to output/debug/ directory.
    """
    # Save input texts for debugging
    _save_debug("input_resume_text.txt", resume_text, is_json=False)
    _save_debug("input_jd_text.txt", job_text, is_json=False)

    # Preprocess job description
    processed_job = preprocess_job_description(job_text)

    # 1. Rule-based scoring (using preprocessed text)
    tech = score_tech_match(resume_text, processed_job)
    exp = score_experience_match(resume_text, processed_job)
    edu = score_education_match(resume_text, processed_job)
    loc = score_location_match(resume_text, processed_job)
    sal = score_salary_match(resume_text, processed_job)

    rule_scores = {
        "tech": tech["score"],
        "experience": exp["score"],
        "education": edu["score"],
        "location": loc["score"],
        "salary": sal["score"],
    }
    rule_result = calculate_composite_score(rule_scores)

    # Save rule-based results
    _save_debug("rule_based_scores.json", {
        "scores": rule_scores,
        "composite": rule_result,
        "details": {
            "tech": tech,
            "experience": exp,
            "education": edu,
            "location": loc,
            "salary": sal,
        }
    })

    # 2. LLM supplement (when user enables it)
    llm_result = None
    if use_llm:
        try:
            llm_result = call_ollama_scoring(resume_text, job_text, model=model)
        except Exception as e:
            logger.warning("LLM scoring failed, using rule-based results: %s", e)

    # 3. Merge results — LLM takes priority when enabled
    final_scores = rule_scores.copy()
    reasons = {
        "tech": tech["reason"],
        "experience": exp["reason"],
        "education": edu["reason"],
        "location": loc["reason"],
        "salary": sal["reason"],
    }

    # LLM fields to pass through
    overall_reason = ""
    strengths = []
    weaknesses = []
    matched_from_llm = []
    missing_from_llm = []
    must_have_missing = []
    requirements_analysis = []
    overall_confidence = "low"
    overall_risk = []

    if llm_result:
        for dim in ["tech", "experience", "education", "location", "salary"]:
            key = f"{dim}_score"
            reason_key = f"{dim}_reason"
            if key in llm_result:
                llm_score = llm_result[key]
                rule_score = rule_scores[dim]

                # Safety cap: LLM score cannot exceed rule score + 20
                # This prevents LLM from giving 100 when rule-based says 40
                if rule_score < 50:
                    max_allowed = min(llm_score, rule_score + 20)
                    final_scores[dim] = max(llm_score, max_allowed)
                else:
                    final_scores[dim] = llm_score

                reasons[dim] = llm_result.get(reason_key, reasons[dim])
        overall_reason = llm_result.get("overall_reason", "")
        strengths = llm_result.get("strengths", [])
        weaknesses = llm_result.get("weaknesses", [])
        matched_from_llm = llm_result.get("matched_skills", [])
        missing_from_llm = llm_result.get("missing_skills", [])
        must_have_missing = llm_result.get("must_have_missing", [])
        requirements_analysis = llm_result.get("requirements_analysis", [])
        overall_confidence = llm_result.get("overall_confidence", "low")
        overall_risk = llm_result.get("overall_risk", [])

    final = calculate_composite_score(final_scores)

    # Use LLM matched/missing if available, fallback to rule-based
    matched_skills = matched_from_llm if matched_from_llm else tech["matched"]
    missing_skills = missing_from_llm if missing_from_llm else tech["missing"]

    result = {
        "composite_score": final["composite_score"],
        "grade": final["grade"],
        "overall_reason": overall_reason,
        "dimensions": {
            "tech": {"score": final_scores["tech"], "reason": reasons["tech"],
                     "matched": matched_skills, "missing": missing_skills},
            "experience": {"score": final_scores["experience"], "reason": reasons["experience"],
                           "required": exp["required"], "actual": exp["actual"]},
            "education": {"score": final_scores["education"], "reason": reasons["education"]},
            "location": {"score": final_scores["location"], "reason": reasons["location"]},
            "salary": {"score": final_scores["salary"], "reason": reasons["salary"]},
        },
        "missing_skills": missing_skills,
        "matched_skills": matched_skills,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "must_have_missing": must_have_missing,
        "requirements_analysis": requirements_analysis,
        "overall_confidence": overall_confidence,
        "overall_risk": overall_risk,
        "llm_enhanced": llm_result is not None,
    }

    # Save final result
    _save_debug("match_result.json", result)

    return result
