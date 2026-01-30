# ATS Resume Scoring System - Detailed Flow Documentation

## Overview

This document explains the complete flow of how resumes are extracted, parsed, evaluated by LLM, and scored in the ATS (Applicant Tracking System).

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           RESUME UPLOAD                                      │
│                    (PDF / DOCX file from user)                              │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                    STAGE 1: TEXT EXTRACTION                                  │
│                      (resume_parser.py)                                      │
│  ┌─────────────────┐    ┌─────────────────┐                                 │
│  │   PDF Files     │    │   DOCX Files    │                                 │
│  │   (pdfminer)    │    │   (python-docx) │                                 │
│  └────────┬────────┘    └────────┬────────┘                                 │
│           └──────────┬───────────┘                                          │
│                      ▼                                                       │
│              Raw Text Output                                                 │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                    STAGE 2: LLM PARSING                                      │
│                      (resume_parser.py)                                      │
│                                                                              │
│  Raw Text ──► Gemini LLM ──► Structured JSON                                │
│                                                                              │
│  Extracts: name, email, phone, skills, experience_years,                    │
│            education, work_history, languages, certifications               │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                    STAGE 3: ATS EVALUATION                                   │
│                      (ats_service.py)                                        │
│                                                                              │
│  Resume Data + Job Description ──► Gemini LLM ──► Extraction JSON           │
│                                                                              │
│  Extracts: critical_skills_matched, critical_skills_missing,                │
│            education_match, work_history_relevance, strengths, gaps         │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                    STAGE 4: JSON PARSING                                     │
│                   (ATSResponseParser class)                                  │
│                                                                              │
│  6-Stage Robust Parser with Fallbacks:                                      │
│  Stage 1: Clean markdown ──► Stage 2: Direct parse ──►                      │
│  Stage 3: Repair JSON ──► Stage 4: Aggressive repair ──►                    │
│  Stage 5: Partial extract ──► Stage 6: Safe fallback                        │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                    STAGE 5: SCORE CALCULATION                                │
│                      (ats_service.py)                                        │
│                                                                              │
│  Two Scoring Paths:                                                         │
│  ┌─────────────────────┐    ┌─────────────────────┐                         │
│  │  FRESHER BYPASS     │    │  STANDARD SCORING   │                         │
│  │  (Base 70 + 30)     │    │  (5 components)     │                         │
│  └─────────────────────┘    └─────────────────────┘                         │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                         FINAL OUTPUT                                        │
│                                                                             │
│  { score: 85, explanation: "...", strengths: [...], gaps: [...],            │
│    extraction_details: { score_breakdown: {...} } }                         │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Stage 1: Text Extraction (resume_parser.py)

### Purpose
Extract raw text from uploaded resume files (PDF or DOCX).

### Implementation

#### PDF Extraction (using pdfminer)
```python
def extract_text_from_pdf(self, file_path: str) -> str:
    # Uses pdfminer for deterministic text extraction
    # LAParams configured for optimal text layout
    # Returns cleaned text with proper line breaks
```

#### DOCX Extraction (using python-docx)
```python
def extract_text_from_docx(self, file_path: str) -> str:
    # Extracts text from paragraphs
    # Also extracts text from tables
    # Returns combined text content
```

### Output
Raw text string containing all resume content.

---

## Stage 2: LLM Resume Parsing (resume_parser.py)

### Purpose
Convert raw text into structured JSON data using Gemini LLM.

### LLM Configuration
```python
generation_config = {
    temperature: 0.0,    # Deterministic output
    top_p: 1.0,
    top_k: 1,
    candidate_count: 1
}
```

### Prompt Instructions
The LLM is instructed to:
1. Extract explicit skills from "Skills" section
2. **Extract implicit skills from work experience descriptions**
   - "Handling inbound/outbound calls" → "Telecalling", "Call Handling"
   - "Resolving customer queries" → "Customer Service", "Problem Solving"
   - "Maintaining customer satisfaction" → "Customer Relationship Management"
3. Sort all arrays alphabetically for consistency
4. Return 0 for experience_years if fresher

### Output Structure
```json
{
  "name": "AANCHAL KHANNA",
  "email": "aanchal@gmail.com",
  "phone": "9145514854",
  "skills": [
    "Call Handling",
    "Communication Skills",
    "Customer Service",
    "Inbound/Outbound Calling",
    "Telecalling"
  ],
  "experience_years": 1,
  "education": [
    {"degree": "B.Com", "institution": "", "year": ""}
  ],
  "work_history": [
    {
      "title": "Customer Service Executive",
      "company": "Athena BPO",
      "duration": "1 Year",
      "description": "Handling inbound and outbound customer calls..."
    }
  ],
  "language": [
    {"language": "English", "proficiency": ""},
    {"language": "Hindi", "proficiency": ""}
  ],
  "certifications": [],
  "achievements": []
}
```

---

## Stage 3: ATS Evaluation (ats_service.py)

### Purpose
Compare parsed resume data against job description to extract match information.

### Input
1. **Resume Data** (from Stage 2)
2. **Job Description** (from database)

### Candidate Summary Format
```
Candidate: AANCHAL KHANNA
Email: aanchal@gmail.com
Experience: 1 years
Skills: Call Handling, Communication Skills, Customer Service, Telecalling
Education: - B.Com, () 
Work History: - Customer Service Executive at Athena BPO (1 Year)
Languages: English, Hindi, Marathi
Certifications: []
Achievements: []
```

### ATS Prompt Key Rules (ats_prompt.txt)

#### Language Consolidation Rule
```
❌ WRONG: ["Communication in English", "Communication in Hindi", "Communication in Marathi"]
✅ CORRECT: ["Multilingual communication (English, Hindi, Marathi)"]
```

#### Experience Handling Rule
- If JD says "Fresher can apply" or "0-3 years" → `is_fresher_role: true`
- Experience evidence types: "professional", "projects", "basic", "none"

### LLM Output Structure
```json
{
  "critical_skills_required": [
    "Multilingual communication (English, Hindi, Marathi)",
    "Telesales/Telecalling expertise",
    "Sales skills",
    "Negotiation skills",
    "Interpersonal skills",
    "Target-oriented with ability to work under pressure"
  ],
  "critical_skills_matched": [
    "Multilingual communication (English, Hindi, Marathi)",
    "Telesales/Telecalling expertise",
    "Interpersonal skills"
  ],
  "critical_skills_missing": [
    "Sales skills",
    "Negotiation skills",
    "Target-oriented with ability to work under pressure"
  ],
  "preferred_skills_matched": [],
  "is_fresher_role": true,
  "experience_evidence": "professional",
  "experience_years_required": 0,
  "candidate_experience_years": 1,
  "education_match": "exact",
  "work_history_relevance": "high",
  "strengths": ["..."],
  "gaps": ["..."]
}
```

---

## Stage 4: Robust JSON Parsing (ATSResponseParser)

### Purpose
Guarantee valid JSON input to scoring logic, regardless of LLM output quality.

### 6-Stage Parsing Pipeline

| Stage | Name | Description |
|-------|------|-------------|
| 1 | ATS_LLM_RESPONSE | Remove markdown code fences, extract JSON boundaries |
| 2 | ATS_JSON_PARSE | Direct `json.loads()` attempt |
| 3 | ATS_JSON_REPAIR | Fix trailing commas, control characters, random words |
| 4 | ATS_JSON_AGGRESSIVE_REPAIR | Fix unclosed arrays, missing brackets |
| 5 | ATS_PARTIAL_EXTRACT | Extract individual fields using regex |
| 6 | ATS_FALLBACK | Return safe default structure |

### Common JSON Fixes Applied

```python
# Fix 1: Remove control characters
text = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', text)

# Fix 2: Trailing commas
text = re.sub(r',\s*\]', ']', text)  # [1,2,] → [1,2]
text = re.sub(r',\s*\}', '}', text)  # {"a":1,} → {"a":1}

# Fix 3: Random words after quotes
text = re.sub(r'"([a-zA-Z]+)\]', '"]', text)  # "value"furlough] → "value"]

# Fix 4: Unclosed arrays
# Detect ["item1","item2""next_key": and fix to ["item1","item2"],"next_key":
```

### Fallback Structure
```python
DEFAULT_ATS_RESPONSE = {
    "critical_skills_required": [],
    "critical_skills_matched": [],
    "critical_skills_missing": [],
    "preferred_skills_matched": [],
    "is_fresher_role": False,
    "experience_evidence": "none",
    "experience_years_required": 0,
    "candidate_experience_years": 0,
    "education_match": "mismatch",
    "work_history_relevance": "none",
    "strengths": [],
    "gaps": []
}
```

---

## Stage 5: Score Calculation

### Two Scoring Paths

#### Path A: Fresher Bypass (for eligible freshers/career switchers)

**Eligibility Criteria:**
1. JD allows freshers (`is_fresher_role: true`)
2. Required experience ≤ 3 years
3. Candidate is either:
   - **True Fresher**: 0 years experience
   - **Career Switcher**: Has experience but `work_history_relevance: "none"`

**Scoring Formula:**
```
Total Score = Base Score (70) + Qualification (0-10) + Languages (0-10) + Extra Skills (0-10)
Maximum: 100 points
```

| Component | Max Points | Calculation |
|-----------|------------|-------------|
| Base Score | 70 | Guaranteed for eligible freshers |
| Qualification | 10 | exact=10, related=7, mismatch=3 |
| Languages | 10 | (matched/required) × 10 |
| Extra Skills | 10 | 2 points per skill, max 10 |

#### Path B: Standard Scoring (for experienced candidates)

**Scoring Formula:**
```
Total Score = Critical Skills (0-50) + Experience (0-20) + Education (0-10) 
            + Preferred Skills (0-10) + Work History (0-10)
Maximum: 100 points
```

| Component | Max Points | Calculation |
|-----------|------------|-------------|
| Critical Skills | 50 | (matched/required) × 50 |
| Experience | 20 | Based on years + evidence type |
| Education | 10 | exact=10, related=5, mismatch=0 |
| Preferred Skills | 10 | 2 points per skill, max 10 |
| Work History | 10 | high=10, some=5, none=0 |

### Score Breakdown Example

```json
{
  "critical_skills": {
    "score": 25,
    "max": 50,
    "matched": 3,
    "required": 6
  },
  "experience": {
    "score": 20,
    "max": 20,
    "is_fresher_role": true,
    "evidence": "professional",
    "required_years": 0,
    "candidate_years": 1
  },
  "education": {
    "score": 10,
    "max": 10,
    "match_type": "exact"
  },
  "preferred_skills": {
    "score": 0,
    "max": 10,
    "matched": 0
  },
  "work_history": {
    "score": 10,
    "max": 10,
    "relevance": "high"
  },
  "total": {
    "score": 65,
    "max": 100
  }
}
```

---

## Final Output Structure

```json
{
  "score": 65,
  "explanation": "Matches 3/6 critical skills. Missing: Sales skills, Negotiation skills, Target-oriented. Education matches requirements.",
  "strengths": [
    "Multilingual communication skills (English, Hindi, Marathi)",
    "1 year of professional customer service experience",
    "Strong interpersonal skills"
  ],
  "gaps": [
    "Lacks explicit sales and negotiation skills",
    "No evidence of target-oriented mindset"
  ],
  "extraction_details": {
    "critical_skills_required": ["..."],
    "critical_skills_matched": ["..."],
    "critical_skills_missing": ["..."],
    "preferred_skills_matched": [],
    "is_fresher_role": true,
    "experience_evidence": "professional",
    "education_match": "exact",
    "work_history_relevance": "high",
    "score_breakdown": { "..." },
    "parse_stage": "ATS_JSON_PARSE"
  }
}
```

---

## Error Handling

### Pipeline Never Crashes
- All JSON parsing wrapped in try/except
- Fallback structures always returned
- Errors logged with stage information

### Logging Stages
```
[ATS_PARSER] Stage 1: ATS_LLM_RESPONSE - Cleaning raw response...
[ATS_PARSER] Stage 2: ATS_JSON_PARSE - Attempting direct parse...
[ATS_PARSER] ✅ Stage 2 SUCCESS: Direct JSON parse succeeded
```

### Error Result Structure
```json
{
  "score": 0,
  "explanation": "Unable to evaluate candidate: [error message]",
  "strengths": [],
  "gaps": ["Unable to assess qualifications"],
  "extraction_details": {
    "parse_stage": "ATS_ERROR"
  }
}
```

---

## Files Reference

| File | Purpose |
|------|---------|
| `resume_parser.py` | Text extraction + LLM parsing |
| `ats_service.py` | ATS evaluation + scoring |
| `ats_prompt.txt` | LLM prompt for ATS evaluation |
| `main.py` | API endpoints |

---

## Configuration

### Environment Variables
```
GOOGLE_API_KEY=your_gemini_api_key
RESUME_PARSER_MODEL=gemini-2.5-flash
STATIC_QUESTIONS_FILE=static_questions.json
```

### LLM Settings
```python
temperature=0.0      # Deterministic output
top_p=1.0
top_k=1
candidate_count=1
```
