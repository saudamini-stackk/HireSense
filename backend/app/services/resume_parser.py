"""Deterministic local resume parser for HireSense.

Extracts plain text from PDF, DOCX, and TXT resumes without external APIs or ML models,
normalizes candidate contact details, technical skills, location, and experience years,
and computes a rule-based parsing confidence score (0.00 to 1.00).
"""

import io
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from zipfile import BadZipFile

from docx import Document
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {"pdf", "docx", "txt"}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

# Canonical skill catalog + common shorthand aliases for deterministic matching.
SKILL_ALIASES = {
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "py": "Python",
    "python": "Python",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "sql": "SQL",
    "sqlite": "SQLite",
    "postgresql": "PostgreSQL",
    "postgres": "PostgreSQL",
    "mysql": "MySQL",
    "mongodb": "MongoDB",
    "html": "HTML",
    "css": "CSS",
    "a11y": "Accessibility",
    "accessibility": "Accessibility",
    "wcag": "Accessibility",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "k8s": "Kubernetes",
    "aws": "AWS",
    "git": "Git",
    "ci/cd": "CI/CD",
    "linux": "Linux",
    "pytest": "Pytest",
    "playwright": "Playwright",
    "statistics": "Statistics",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "power bi": "Power BI",
    "tableau": "Tableau",
    "excel": "Excel",
    "data structures": "Data Structures",
    "algorithms": "Algorithms",
    "rest api": "REST APIs",
    "rest apis": "REST APIs",
    "graphql": "GraphQL",
    "api testing": "API Testing",
    "java": "Java",
    "c++": "C++",
    "tailwind": "Tailwind CSS",
}

KNOWN_LOCATIONS = [
    ("bengaluru", "Bengaluru, IN"),
    ("bangalore", "Bengaluru, IN"),
    ("hyderabad", "Hyderabad, IN"),
    ("pune", "Pune, IN"),
    ("chennai", "Chennai, IN"),
    ("mumbai", "Mumbai, IN"),
    ("delhi", "Delhi, IN"),
    ("new delhi", "Delhi, IN"),
    ("noida", "Noida, IN"),
    ("gurugram", "Gurugram, IN"),
    ("gurgaon", "Gurugram, IN"),
    ("kolkata", "Kolkata, IN"),
    ("remote", "Remote"),
]

NON_NAME_KEYWORDS = {
    "resume",
    "curriculum",
    "vitae",
    "cv",
    "profile",
    "summary",
    "objective",
    "skills",
    "experience",
    "education",
    "contact",
    "email",
    "phone",
    "location",
    "address",
    "projects",
}

MONTH_PATTERN = (
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)"
    r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?"
)


@dataclass
class ParsedResumeResult:
    extracted_text: str
    full_name: str | None
    email: str | None
    phone: str | None
    skills: list[str]
    experience_years: float | None
    location: str | None
    parsing_confidence: float
    parsing_status: str  # "parsed" | "low_confidence" | "failed"
    parsing_reasons: list[str]


def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    printable = sum(1 for ch in text if ch.isprintable() or ch in "\n\r\t")
    return printable / len(text)


def extract_raw_text(content: bytes, file_type: str) -> tuple[str, list[str]]:
    """Extract plain text from PDF, DOCX, or TXT bytes without external APIs."""
    reasons: list[str] = []
    if not content:
        return "", ["Uploaded file is empty."]

    ext = file_type.lower()
    if ext == "txt":
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("latin-1", errors="replace")
            reasons.append("Non-UTF8 encoding detected; fallback decoding used.")
        if _printable_ratio(text) < 0.85 or "\x00" in text:
            return "", ["File appears corrupted or contains non-text binary bytes."]
        return text.strip(), reasons

    if ext == "pdf":
        try:
            reader = PdfReader(io.BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages]
            text = "\n".join(pages).strip()
        except Exception:
            return "", ["Corrupted or unreadable PDF file."]
        if not text:
            return "", ["PDF contains no extractable text (possibly scanned or empty)."]
        return text, reasons

    if ext == "docx":
        try:
            doc = Document(io.BytesIO(content))
            parts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                    if row_text:
                        parts.append(row_text)
            text = "\n".join(parts).strip()
        except (BadZipFile, Exception):
            return "", ["Corrupted or unreadable DOCX document."]
        if not text:
            return "", ["DOCX document contains no extractable text."]
        return text, reasons

    return "", [f"Unsupported file format: .{ext}"]


def _extract_email(text: str) -> str | None:
    match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    return match.group(0).lower() if match else None


def _extract_phone(text: str) -> str | None:
    labeled = re.search(
        r"(?:phone|mobile|tel|contact)\s*[:\-]\s*([+\d][\d\s().-]{7,18}\d)",
        text,
        re.IGNORECASE,
    )
    if labeled:
        digits = re.sub(r"\D", "", labeled.group(1))
        if 10 <= len(digits) <= 13:
            return labeled.group(1).strip()

    for match in re.finditer(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3,5}\)?[\s.-]?)\d{3,5}[\s.-]?\d{4,5}", text):
        candidate = match.group(0).strip()
        digits = re.sub(r"\D", "", candidate)
        # Exclude 8-digit year ranges like 2021-2025
        if 10 <= len(digits) <= 13:
            return candidate
    return None


def _extract_name(text: str) -> str | None:
    labeled = re.search(
        r"^(?:name|candidate(?:\s+name)?)\s*[:\-]\s*([A-Za-z][A-Za-z .'-]{2,60})$",
        text,
        re.IGNORECASE | re.MULTILINE,
    )
    if labeled:
        return " ".join(labeled.group(1).strip().split())

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines[:6]:
        lowered = line.lower()
        if any(k in lowered for k in NON_NAME_KEYWORDS):
            continue
        if "@" in line or any(ch.isdigit() for ch in line) or "|" in line or "," in line:
            continue
        words = line.split()
        if 2 <= len(words) <= 4 and all(re.match(r"^[A-Za-z.'-]+$", w) for w in words):
            return " ".join(words)
    return None


def _extract_location(text: str) -> str | None:
    labeled = re.search(
        r"^(?:location|city|address)\s*[:\-]\s*([^\n\r]{2,60})$",
        text,
        re.IGNORECASE | re.MULTILINE,
    )
    if labeled:
        raw = labeled.group(1).strip()
        raw_lower = raw.lower()
        for token, canonical in KNOWN_LOCATIONS:
            if token in raw_lower:
                return canonical
        return raw

    text_lower = text.lower()
    for token, canonical in KNOWN_LOCATIONS:
        if re.search(rf"\b{re.escape(token)}\b", text_lower):
            return canonical
    return None


def _extract_skills(text: str, extra_known_skills: list[str] | None = None) -> list[str]:
    found: list[str] = []
    seen_lower: set[str] = set()

    def add_skill(label: str) -> None:
        key = label.strip().lower()
        if key and key not in seen_lower:
            seen_lower.add(key)
            found.append(label.strip())

    vocabulary: dict[str, str] = dict(SKILL_ALIASES)
    for custom in extra_known_skills or []:
        cleaned = custom.strip()
        if cleaned:
            vocabulary.setdefault(cleaned.lower(), cleaned)

    text_lower = text.lower()
    for token, canonical in vocabulary.items():
        pattern = rf"(?<![A-Za-z0-9]){re.escape(token)}(?![A-Za-z0-9])"
        if re.search(pattern, text_lower):
            add_skill(canonical)

    # Also capture explicit "Skills:" / "Technical Skills:" section items
    for match in re.finditer(
        r"^(?:technical\s+)?skills\s*[:\-]\s*(.+)$",
        text,
        re.IGNORECASE | re.MULTILINE,
    ):
        raw_items = re.split(r"[,|•;/]+", match.group(1))
        for raw in raw_items:
            cleaned = raw.strip(" .-")
            if not cleaned or len(cleaned) > 36:
                continue
            canonical = vocabulary.get(cleaned.lower(), cleaned)
            add_skill(canonical)

    return found


def _extract_experience_years(text: str) -> float | None:
    explicit_patterns = [
        r"(?:total\s+)?(?:work\s+)?experience\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)",
        r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:work\s+|industry\s+|software\s+)?experience",
        r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+in\s+[A-Za-z]",
    ]
    for pat in explicit_patterns:
        match = re.search(pat, text, re.IGNORECASE)
        if match:
            years = float(match.group(1))
            if 0.0 <= years <= 50.0:
                return round(years, 1)

    # Fallback: sum year ranges in non-education lines
    current_year = datetime.now(timezone.utc).year
    total_years = 0.0
    matched_ranges = 0
    for line in text.splitlines():
        lowered = line.lower()
        if any(edu in lowered for edu in ("btech", "b.tech", "university", "college", "school", "degree")):
            continue
        for m in re.finditer(
            rf"(?:{MONTH_PATTERN}\s+)?(19\d{{2}}|20\d{{2}})\s*[–\-to]+\s*(?:{MONTH_PATTERN}\s+)?(19\d{{2}}|20\d{{2}}|present|current)",
            line,
            re.IGNORECASE,
        ):
            start_yr = int(m.group(1))
            end_raw = m.group(2).lower()
            end_yr = current_year if end_raw in ("present", "current") else int(end_raw)
            if 1980 <= start_yr <= end_yr <= current_year + 1:
                total_years += max(0.5, float(end_yr - start_yr))
                matched_ranges += 1

    if matched_ranges > 0:
        return round(min(total_years, 50.0), 1)
    return None


def compute_parsing_confidence(
    extracted_text: str,
    full_name: str | None,
    email: str | None,
    phone: str | None,
    skills: list[str],
    experience_years: float | None,
    location: str | None,
) -> tuple[float, list[str]]:
    """
    Transparent, rule-based parsing confidence score between 0.00 and 1.00:
      +0.20 : Readable text extracted (>= 80 non-whitespace chars, >= 85% printable)
      +0.15 : Candidate name extracted
      +0.10 : Valid email extracted
      +0.05 : Valid phone number extracted
      +0.20 : Technical skills extracted (>= 2 skills -> +0.20; 1 skill -> +0.10)
      +0.20 : Experience duration extracted (years is not None)
      +0.10 : Location extracted
    """
    score = 0.0
    reasons: list[str] = []

    # Check that extracted text is long enough and mostly printable characters.
    compact_len = len(re.sub(r"\s+", "", extracted_text))
    if compact_len >= 80 and _printable_ratio(extracted_text) >= 0.85:
        score += 0.20
    else:
        reasons.append("Extracted text is too short or poorly formatted")

    if full_name:
        score += 0.15
    else:
        reasons.append("Candidate name not reliably detected")

    if email:
        score += 0.10
    else:
        reasons.append("Email address not found")

    if phone:
        score += 0.05

    if len(skills) >= 2:
        score += 0.20
    elif len(skills) == 1:
        score += 0.10
        reasons.append("Only one skill detected")
    else:
        reasons.append("No technical skills detected")

    if experience_years is not None:
        score += 0.20
    else:
        reasons.append("Total experience duration could not be extracted")

    if location:
        score += 0.10
    else:
        reasons.append("Candidate location not detected")

    confidence = round(max(0.0, min(1.0, score)), 2)
    return confidence, reasons


def parse_resume_bytes(
    content: bytes,
    file_type: str,
    extra_known_skills: list[str] | None = None,
) -> ParsedResumeResult:
    """Parse resume bytes deterministically and compute parsing confidence."""
    text, extraction_errors = extract_raw_text(content, file_type)
    if not text:
        return ParsedResumeResult(
            extracted_text="",
            full_name=None,
            email=None,
            phone=None,
            skills=[],
            experience_years=None,
            location=None,
            parsing_confidence=0.0,
            parsing_status="failed",
            parsing_reasons=extraction_errors or ["Unable to extract readable text."],
        )

    full_name = _extract_name(text)
    email = _extract_email(text)
    phone = _extract_phone(text)
    skills = _extract_skills(text, extra_known_skills=extra_known_skills)
    experience_years = _extract_experience_years(text)
    location = _extract_location(text)

    confidence, reasons = compute_parsing_confidence(
        extracted_text=text,
        full_name=full_name,
        email=email,
        phone=phone,
        skills=skills,
        experience_years=experience_years,
        location=location,
    )
    # Score confidence below 0.60 triggers Manual review instead of automatic rejection.
    all_reasons = extraction_errors + reasons
    status = "parsed" if confidence >= 0.6 else "low_confidence"

    return ParsedResumeResult(
        extracted_text=text,
        full_name=full_name,
        email=email,
        phone=phone,
        skills=skills,
        experience_years=experience_years,
        location=location,
        parsing_confidence=confidence,
        parsing_status=status,
        parsing_reasons=all_reasons,
    )
