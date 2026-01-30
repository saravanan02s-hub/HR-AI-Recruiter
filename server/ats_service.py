"""
ATS (Applicant Tracking System) Service
Compares candidate resumes against job descriptions and generates match scores
Uses extraction-based evaluation for consistent, deterministic scoring

Includes robust ATSResponseParser for handling malformed LLM JSON output
"""

import os
import json
import re
import traceback
from typing import Dict, List, Optional, Tuple
import google.generativeai as genai
from dotenv import load_dotenv
from token_tracker import get_tracker

load_dotenv()

# Configure Gemini
genai.configure(api_key=os.getenv('GOOGLE_API_KEY'))


# =============================================================================
# ATSResponseParser - Robust JSON Parser for LLM Output
# =============================================================================

class ATSResponseParser:
    """
    Robust JSON parser that guarantees valid input to ATS scoring logic.
    Handles malformed LLM output with multiple repair strategies.
    """
    
    # Default fallback structure when all parsing fails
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
    
    @classmethod
    def parse(cls, raw_response: str, candidate_name: str = "Unknown") -> Tuple[Dict, bool, str]:
        """
        Parse LLM response with multiple fallback strategies.
        
        Returns:
            Tuple of (parsed_data, success, stage_info)
            - parsed_data: Valid ATS response dict (always valid)
            - success: True if parsing succeeded, False if fallback was used
            - stage_info: Description of which stage succeeded/failed
        """
        print(f"\n{'='*60}")
        print(f"[ATS_PARSER] Starting JSON parse for: {candidate_name}")
        print(f"{'='*60}")
        
        # Stage 1: Clean markdown and basic sanitization
        print("[ATS_PARSER] Stage 1: ATS_LLM_RESPONSE - Cleaning raw response...")
        cleaned = cls._stage1_clean_markdown(raw_response)
        print(f"[ATS_PARSER] Cleaned response length: {len(cleaned)} chars")
        
        # Stage 2: Try direct JSON parse
        print("[ATS_PARSER] Stage 2: ATS_JSON_PARSE - Attempting direct parse...")
        result = cls._try_parse(cleaned)
        if result:
            print("[ATS_PARSER] ✅ Stage 2 SUCCESS: Direct JSON parse succeeded")
            return cls._validate_and_fill(result), True, "ATS_JSON_PARSE"
        
        # Stage 3: Apply JSON repairs
        print("[ATS_PARSER] Stage 3: ATS_JSON_REPAIR - Applying repair strategies...")
        repaired = cls._stage3_repair_json(cleaned)
        result = cls._try_parse(repaired)
        if result:
            print("[ATS_PARSER] ✅ Stage 3 SUCCESS: JSON repair succeeded")
            return cls._validate_and_fill(result), True, "ATS_JSON_REPAIR"
        
        # Stage 4: Aggressive repair
        print("[ATS_PARSER] Stage 4: ATS_JSON_AGGRESSIVE_REPAIR - Aggressive fixes...")
        aggressive_repaired = cls._stage4_aggressive_repair(cleaned)
        result = cls._try_parse(aggressive_repaired)
        if result:
            print("[ATS_PARSER] ✅ Stage 4 SUCCESS: Aggressive repair succeeded")
            return cls._validate_and_fill(result), True, "ATS_JSON_AGGRESSIVE_REPAIR"
        
        # Stage 5: Extract partial data
        print("[ATS_PARSER] Stage 5: ATS_PARTIAL_EXTRACT - Extracting partial data...")
        partial = cls._stage5_extract_partial(cleaned)
        if partial:
            print("[ATS_PARSER] ⚠️ Stage 5 PARTIAL: Extracted some data from malformed JSON")
            return cls._validate_and_fill(partial), False, "ATS_PARTIAL_EXTRACT"
        
        # Stage 6: Complete fallback
        print("[ATS_PARSER] ❌ Stage 6: ATS_FALLBACK - All parsing failed, using defaults")
        print(f"[ATS_PARSER] Raw response preview: {raw_response[:500]}...")
        return cls.DEFAULT_ATS_RESPONSE.copy(), False, "ATS_FALLBACK"
    
    @classmethod
    def _try_parse(cls, text: str) -> Optional[Dict]:
        """Attempt to parse JSON, return None on failure"""
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            print(f"[ATS_PARSER] Parse failed at char {e.pos}: {e.msg}")
            return None
    
    @classmethod
    def _stage1_clean_markdown(cls, text: str) -> str:
        """Remove markdown code fences and basic cleanup"""
        text = text.strip()
        
        # Remove markdown code blocks
        if text.startswith('```json'):
            text = text[7:]
        elif text.startswith('```'):
            text = text[3:]
        
        if text.endswith('```'):
            text = text[:-3]
        
        text = text.strip()
        
        # Remove any BOM or special characters at start
        text = text.lstrip('\ufeff\u200b')
        
        # Ensure we start with { and end with }
        first_brace = text.find('{')
        last_brace = text.rfind('}')
        
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            text = text[first_brace:last_brace + 1]
        
        return text
    
    @classmethod
    def _stage3_repair_json(cls, text: str) -> str:
        """Apply common JSON repair patterns"""
        
        # Remove control characters (common cause of "Invalid control character" errors)
        text = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', text)
        
        # Fix 1: Remove trailing commas before ] or }
        text = re.sub(r',\s*\]', ']', text)
        text = re.sub(r',\s*\}', '}', text)
        
        # Fix 2: Fix ",", pattern (extra comma in arrays)
        text = re.sub(r'",\s*"\s*,', '",', text)
        text = re.sub(r'",\s*,\s*"', '","', text)
        
        # Fix 3: Remove random words between quote and bracket/comma
        # e.g., "value"furlough] -> "value"]
        text = re.sub(r'"([a-zA-Z_]+)\]', '"]', text)
        text = re.sub(r'"([a-zA-Z_]+),', '",', text)
        text = re.sub(r'"([a-zA-Z_]+)\}', '"}', text)
        
        # Fix 4: Fix missing comma between array elements
        # e.g., "value1""value2" -> "value1","value2"
        text = re.sub(r'"\s+"', '","', text)
        
        # Fix 5: Fix broken array to object transition
        # e.g., "]"key" -> ],"key"
        text = re.sub(r'\]\s*"([a-zA-Z_]+)":', r'],"\1":', text)
        
        # Fix 6: Remove duplicate commas
        text = re.sub(r',\s*,+', ',', text)
        
        return text
    
    @classmethod
    def _stage4_aggressive_repair(cls, text: str) -> str:
        """More aggressive repair strategies"""
        
        # Start with stage 3 repairs
        text = cls._stage3_repair_json(text)
        
        # Fix unclosed arrays - detect pattern like ["item1","item2" followed by "key":
        # This indicates array wasn't closed
        
        # Pattern: array content followed by a new key without closing bracket
        # e.g., "skills": ["a","b""next_key": -> "skills": ["a","b"],"next_key":
        text = re.sub(
            r'(\[[^\]]*)"(\s*"[a-zA-Z_]+"\s*:)',
            r'\1],"',
            text
        )
        
        # Fix missing quotes around values
        # e.g., "key": value, -> "key": "value",
        text = re.sub(
            r':\s*([a-zA-Z][a-zA-Z0-9_]*)\s*([,\}])',
            r': "\1"\2',
            text
        )
        
        # Fix boolean values that might be unquoted incorrectly
        text = re.sub(r':\s*True\s*([,\}])', r': true\1', text)
        text = re.sub(r':\s*False\s*([,\}])', r': false\1', text)
        text = re.sub(r':\s*None\s*([,\}])', r': null\1', text)
        
        # Ensure proper closing
        open_braces = text.count('{') - text.count('}')
        open_brackets = text.count('[') - text.count(']')
        
        # Add missing closing brackets/braces
        text = text + (']' * max(0, open_brackets)) + ('}' * max(0, open_braces))
        
        return text
    
    @classmethod
    def _stage5_extract_partial(cls, text: str) -> Optional[Dict]:
        """Extract whatever valid data we can from malformed JSON"""
        result = cls.DEFAULT_ATS_RESPONSE.copy()
        extracted_any = False
        
        # Try to extract each field individually using regex
        field_patterns = {
            'critical_skills_required': r'"critical_skills_required"\s*:\s*\[(.*?)\]',
            'critical_skills_matched': r'"critical_skills_matched"\s*:\s*\[(.*?)\]',
            'critical_skills_missing': r'"critical_skills_missing"\s*:\s*\[(.*?)\]',
            'preferred_skills_matched': r'"preferred_skills_matched"\s*:\s*\[(.*?)\]',
            'strengths': r'"strengths"\s*:\s*\[(.*?)\]',
            'gaps': r'"gaps"\s*:\s*\[(.*?)\]',
        }
        
        for field, pattern in field_patterns.items():
            match = re.search(pattern, text, re.DOTALL)
            if match:
                try:
                    # Extract array content and parse
                    array_content = match.group(1)
                    # Find all quoted strings
                    items = re.findall(r'"([^"]*)"', array_content)
                    if items:
                        result[field] = items
                        extracted_any = True
                except Exception:
                    pass
        
        # Extract boolean fields
        bool_patterns = {
            'is_fresher_role': r'"is_fresher_role"\s*:\s*(true|false)',
        }
        
        for field, pattern in bool_patterns.items():
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                result[field] = match.group(1).lower() == 'true'
                extracted_any = True
        
        # Extract string fields
        string_patterns = {
            'experience_evidence': r'"experience_evidence"\s*:\s*"([^"]*)"',
            'education_match': r'"education_match"\s*:\s*"([^"]*)"',
            'work_history_relevance': r'"work_history_relevance"\s*:\s*"([^"]*)"',
        }
        
        for field, pattern in string_patterns.items():
            match = re.search(pattern, text)
            if match:
                result[field] = match.group(1)
                extracted_any = True
        
        # Extract numeric fields
        num_patterns = {
            'experience_years_required': r'"experience_years_required"\s*:\s*(\d+)',
            'candidate_experience_years': r'"candidate_experience_years"\s*:\s*(\d+)',
        }
        
        for field, pattern in num_patterns.items():
            match = re.search(pattern, text)
            if match:
                result[field] = int(match.group(1))
                extracted_any = True
        
        return result if extracted_any else None
    
    @classmethod
    def _validate_and_fill(cls, data: Dict) -> Dict:
        """Ensure all required fields exist with proper types"""
        result = cls.DEFAULT_ATS_RESPONSE.copy()
        
        # Copy valid fields from parsed data
        for key, default_value in cls.DEFAULT_ATS_RESPONSE.items():
            if key in data:
                value = data[key]
                # Type validation
                if isinstance(default_value, list) and isinstance(value, list):
                    result[key] = value
                elif isinstance(default_value, bool) and isinstance(value, bool):
                    result[key] = value
                elif isinstance(default_value, int) and isinstance(value, (int, float)):
                    result[key] = int(value)
                elif isinstance(default_value, str) and isinstance(value, str):
                    result[key] = value
        
        return result


# =============================================================================
# ATSService - Main ATS Scoring Service
# =============================================================================

class ATSService:
    def __init__(self):
        self.model = genai.GenerativeModel(os.getenv('RESUME_PARSER_MODEL', 'gemini-2.5-flash'))
        self.default_prompt = self._load_default_prompt()
        # Configure generation for deterministic output
        self.generation_config = genai.types.GenerationConfig(
            temperature=0.0,
            top_p=1.0,
            top_k=1,
            candidate_count=1,
        )
    
    def _load_default_prompt(self) -> str:
        """Load the default ATS prompt from external file"""
        try:
            prompt_file = os.path.join(os.path.dirname(__file__), 'ats_prompt.txt')
            with open(prompt_file, 'r', encoding='utf-8') as f:
                return f.read()
        except Exception as e:
            print(f"Warning: Could not load ats_prompt.txt, using fallback prompt: {e}")
            return self._get_fallback_prompt()
    
    def _get_fallback_prompt(self) -> str:
        """Fallback prompt if file is missing"""
        return """You are an ATS evaluating a candidate against a job description.
Extract structured data comparing the candidate to job requirements.

CRITICAL: Return ONLY raw JSON. No markdown, no code fences, no explanation.

JOB DESCRIPTION:
{job_description}

CANDIDATE PROFILE:
{candidate_summary}

Return ONLY this JSON structure (no other text):
{{"critical_skills_required": [], "critical_skills_matched": [], "critical_skills_missing": [], 
"preferred_skills_matched": [], "is_fresher_role": false, "experience_evidence": "none",
"experience_years_required": 0, "candidate_experience_years": 0, "education_match": "mismatch",
"work_history_relevance": "none", "strengths": [], "gaps": []}}"""

    def calculate_match_score(self, resume_data: Dict, job_description: str, custom_prompt: str = None) -> Dict:
        """
        Compare candidate resume against job description and generate match score.
        Uses robust ATSResponseParser to handle malformed LLM output.
        """
        candidate_name = resume_data.get('name', 'Unknown')
        print(f"\n[ATS_SERVICE] Processing candidate: {candidate_name}")
        
        try:
            # Prepare candidate summary
            skills_list = resume_data.get('skills', [])
            if skills_list:
                skills_list = sorted([str(skill).strip() for skill in skills_list if skill])
            
            candidate_summary = f"""
Candidate: {candidate_name}
Email: {resume_data.get('email', 'N/A')}
Experience: {resume_data.get('experience_years', 0)} years
Skills: {', '.join(skills_list)}
Education: {self._format_education(resume_data.get('education', []))}
Work History: {self._format_work_history(resume_data.get('work_history', []))}
Languages: {self._format_languages(resume_data.get('language', []))}
Certifications: {resume_data.get('certifications', [])}
Achievements: {resume_data.get('achievements', [])}
"""
            
            # Select prompt
            prompt_template = custom_prompt if custom_prompt and custom_prompt.strip() else self.default_prompt
            prompt = prompt_template.format(
                job_description=job_description,
                candidate_summary=candidate_summary
            )

            # Call LLM
            print("[ATS_SERVICE] Calling LLM for ATS evaluation...")
            response = self.model.generate_content(
                prompt,
                generation_config=self.generation_config
            )
            response_text = response.text.strip()
            
            # Log token usage
            tracker = get_tracker()
            usage = response.usage_metadata
            tracker.log_usage(
                operation="ats_matching",
                input_tokens=usage.prompt_token_count,
                output_tokens=usage.candidates_token_count,
                metadata={
                    'candidate_name': candidate_name,
                    'candidate_email': resume_data.get('email', 'N/A')
                }
            )
            
            print(f"[ATS_SERVICE] LLM response received ({len(response_text)} chars)")
            
            # Parse response using robust parser
            extracted_data, parse_success, parse_stage = ATSResponseParser.parse(
                response_text, 
                candidate_name
            )
            
            if not parse_success:
                print(f"[ATS_SERVICE] ⚠️ JSON parsing required fallback at stage: {parse_stage}")
            
            # Calculate score
            score, score_breakdown = self._calculate_score_from_extraction(extracted_data)
            
            # Generate explanation
            explanation = self._generate_explanation(extracted_data, score)
            
            # Build result
            result = {
                'score': score,
                'explanation': explanation,
                'strengths': extracted_data.get('strengths', []),
                'gaps': extracted_data.get('gaps', []),
                'extraction_details': {
                    'critical_skills_required': extracted_data.get('critical_skills_required', []),
                    'critical_skills_matched': extracted_data.get('critical_skills_matched', []),
                    'critical_skills_missing': extracted_data.get('critical_skills_missing', []),
                    'preferred_skills_matched': extracted_data.get('preferred_skills_matched', []),
                    'is_fresher_role': extracted_data.get('is_fresher_role', False),
                    'experience_evidence': extracted_data.get('experience_evidence', 'none'),
                    'education_match': extracted_data.get('education_match', 'mismatch'),
                    'work_history_relevance': extracted_data.get('work_history_relevance', 'none'),
                    'score_breakdown': score_breakdown,
                    'parse_stage': parse_stage
                }
            }
            
            print(f"[ATS_SERVICE] ✅ Score calculated: {score}% for {candidate_name}")
            return result
            
        except Exception as e:
            print(f"[ATS_SERVICE] ❌ Error calculating match score: {e}")
            traceback.print_exc()
            return self._get_error_result(f"Unable to evaluate candidate: {str(e)}")

    
    def _calculate_score_from_extraction(self, extracted_data: Dict) -> tuple:
        """
        Calculate a deterministic score based on extracted data.
        
        FRESHER BYPASS: If JD allows freshers and candidate meets criteria:
        1. True fresher: 0 years experience
        2. Career switcher: Has experience but NOT related to the job
        
        They get base score of 70 + additional scores for qualification, languages, extra skills.
        """
        breakdown = {}
        
        # Check for fresher bypass eligibility
        is_fresher_role = extracted_data.get('is_fresher_role', False)
        candidate_exp_years = extracted_data.get('candidate_experience_years', 0)
        exp_years_required = extracted_data.get('experience_years_required', 0)
        work_history_relevance = extracted_data.get('work_history_relevance', 'none')
        
        is_true_fresher = candidate_exp_years == 0
        is_career_switcher = candidate_exp_years > 0 and work_history_relevance == 'none'
        is_fresher_bypass = is_fresher_role and exp_years_required <= 3 and (is_true_fresher or is_career_switcher)
        
        if is_fresher_bypass:
            bypass_type = 'true_fresher' if is_true_fresher else 'career_switcher'
            return self._calculate_fresher_bypass_score(extracted_data, bypass_type)
        
        # Standard scoring
        score = 0
        
        # 1. Critical Skills Score (max 50 points)
        critical_required = extracted_data.get('critical_skills_required', [])
        critical_matched = extracted_data.get('critical_skills_matched', [])
        
        if critical_required:
            critical_match_ratio = len(critical_matched) / len(critical_required)
            critical_score = int(critical_match_ratio * 50)
        else:
            critical_score = 25
        
        breakdown['critical_skills'] = {
            'score': critical_score,
            'max': 50,
            'matched': len(critical_matched),
            'required': len(critical_required)
        }
        score += critical_score
        
        # 2. Experience Score (max 20 points)
        experience_evidence = extracted_data.get('experience_evidence', 'none')
        
        if is_fresher_role:
            exp_scores = {'professional': 20, 'projects': 15, 'basic': 10, 'none': 5}
            exp_score = exp_scores.get(experience_evidence, 5)
        else:
            if candidate_exp_years >= exp_years_required:
                exp_score = 20
            elif candidate_exp_years >= exp_years_required * 0.5:
                exp_score = 10
            else:
                exp_score = 0
            if experience_evidence == 'professional':
                exp_score = min(20, exp_score + 5)
        
        breakdown['experience'] = {
            'score': exp_score,
            'max': 20,
            'is_fresher_role': is_fresher_role,
            'evidence': experience_evidence,
            'required_years': exp_years_required,
            'candidate_years': candidate_exp_years
        }
        score += exp_score
        
        # 3. Education Score (max 10 points)
        education_match = extracted_data.get('education_match', 'mismatch')
        edu_scores = {'exact': 10, 'related': 5, 'mismatch': 0}
        edu_score = edu_scores.get(education_match, 0)
        
        breakdown['education'] = {
            'score': edu_score,
            'max': 10,
            'match_type': education_match
        }
        score += edu_score
        
        # 4. Preferred Skills Score (max 10 points)
        preferred_matched = extracted_data.get('preferred_skills_matched', [])
        preferred_score = min(10, len(preferred_matched) * 2)
        
        breakdown['preferred_skills'] = {
            'score': preferred_score,
            'max': 10,
            'matched': len(preferred_matched)
        }
        score += preferred_score
        
        # 5. Work History Relevance (max 10 points)
        work_relevance = extracted_data.get('work_history_relevance', 'none')
        work_scores = {'high': 10, 'some': 5, 'none': 0}
        work_score = work_scores.get(work_relevance, 0)
        
        breakdown['work_history'] = {
            'score': work_score,
            'max': 10,
            'relevance': work_relevance
        }
        score += work_score
        
        score = max(0, min(100, score))
        breakdown['total'] = {'score': score, 'max': 100}
        
        return score, breakdown
    
    def _calculate_fresher_bypass_score(self, extracted_data: Dict, bypass_type: str = 'true_fresher') -> tuple:
        """Calculate score for fresher/career switcher candidates."""
        breakdown = {}
        base_score = 70
        
        bypass_note = 'Fresher bypass - base score for fresher-eligible role'
        if bypass_type == 'career_switcher':
            bypass_note = 'Career switcher bypass - experience not related to this role'
        
        breakdown['fresher_base'] = {
            'score': base_score,
            'max': 70,
            'bypass_type': bypass_type,
            'note': bypass_note
        }
        
        # Qualification Score (0-10)
        education_match = extracted_data.get('education_match', 'mismatch')
        qualification_scores = {'exact': 10, 'related': 7, 'mismatch': 3}
        qualification_score = qualification_scores.get(education_match, 3)
        
        breakdown['qualification'] = {
            'score': qualification_score,
            'max': 10,
            'match_type': education_match
        }
        
        # Language Score (0-10)
        critical_skills_matched = extracted_data.get('critical_skills_matched', [])
        critical_skills_required = extracted_data.get('critical_skills_required', [])
        
        language_keywords = ['communication', 'english', 'hindi', 'tamil', 'telugu', 'kannada', 
                           'marathi', 'multilingual', 'language', 'fluent', 'proficiency']
        
        language_skills_matched = sum(1 for skill in critical_skills_matched 
                                      if any(kw in skill.lower() for kw in language_keywords))
        language_skills_required = sum(1 for skill in critical_skills_required 
                                       if any(kw in skill.lower() for kw in language_keywords))
        
        if language_skills_required > 0:
            language_score = int((language_skills_matched / language_skills_required) * 10)
        else:
            has_communication = any('communication' in skill.lower() for skill in critical_skills_matched)
            language_score = 10 if has_communication else 5
        
        breakdown['languages'] = {
            'score': language_score,
            'max': 10,
            'matched': language_skills_matched,
            'required': language_skills_required
        }
        
        # Extra Skills Score (0-10)
        preferred_matched = extracted_data.get('preferred_skills_matched', [])
        non_language_matched = sum(1 for skill in critical_skills_matched 
                                   if not any(kw in skill.lower() for kw in language_keywords))
        extra_skills_count = non_language_matched + len(preferred_matched)
        extra_skills_score = min(10, extra_skills_count * 2)
        
        breakdown['extra_skills'] = {
            'score': extra_skills_score,
            'max': 10,
            'count': extra_skills_count
        }
        
        total_score = min(100, base_score + qualification_score + language_score + extra_skills_score)
        
        breakdown['total'] = {
            'score': total_score,
            'max': 100,
            'is_fresher_bypass': True,
            'bypass_type': bypass_type
        }
        
        # Compatibility fields
        candidate_exp_years = extracted_data.get('candidate_experience_years', 0)
        breakdown['critical_skills'] = {'score': 0, 'max': 0, 'matched': len(critical_skills_matched), 'required': len(critical_skills_required)}
        breakdown['experience'] = {'score': 0, 'max': 0, 'is_fresher_role': True, 'evidence': 'none' if bypass_type == 'true_fresher' else 'unrelated', 'required_years': 0, 'candidate_years': candidate_exp_years}
        breakdown['education'] = {'score': qualification_score, 'max': 10, 'match_type': education_match}
        breakdown['preferred_skills'] = {'score': 0, 'max': 0, 'matched': len(preferred_matched)}
        breakdown['work_history'] = {'score': 0, 'max': 0, 'relevance': 'none'}
        
        print(f"🎓 FRESHER BYPASS: Base={base_score}, Qual={qualification_score}, Lang={language_score}, Extra={extra_skills_score}, Total={total_score}")
        
        return total_score, breakdown
    
    def _generate_explanation(self, extracted_data: Dict, score: int) -> str:
        """Generate human-readable explanation from extracted data."""
        parts = []
        
        is_fresher_role = extracted_data.get('is_fresher_role', False)
        candidate_exp_years = extracted_data.get('candidate_experience_years', 0)
        exp_years_required = extracted_data.get('experience_years_required', 0)
        work_history_relevance = extracted_data.get('work_history_relevance', 'none')
        
        is_true_fresher = candidate_exp_years == 0
        is_career_switcher = candidate_exp_years > 0 and work_history_relevance == 'none'
        is_fresher_bypass = is_fresher_role and exp_years_required <= 3 and (is_true_fresher or is_career_switcher)
        
        if is_fresher_bypass:
            if is_true_fresher:
                parts.append("Fresher candidate eligible for fresher role - base score applied")
            else:
                parts.append(f"Career switcher ({candidate_exp_years} years unrelated experience) - treated as fresher")
            
            edu_match = extracted_data.get('education_match', 'mismatch')
            if edu_match == 'exact':
                parts.append("Education matches requirements perfectly")
            elif edu_match == 'related':
                parts.append("Education is related to requirements")
            else:
                parts.append("Has graduation qualification")
            
            return '. '.join(parts) + '.'
        
        # Standard explanation
        critical_matched = extracted_data.get('critical_skills_matched', [])
        critical_required = extracted_data.get('critical_skills_required', [])
        critical_missing = extracted_data.get('critical_skills_missing', [])
        
        if critical_required:
            parts.append(f"Matches {len(critical_matched)}/{len(critical_required)} critical skills")
            if critical_missing:
                missing_str = ', '.join(critical_missing[:3])
                if len(critical_missing) > 3:
                    missing_str += f" and {len(critical_missing) - 3} more"
                parts.append(f"Missing: {missing_str}")
        
        edu_match = extracted_data.get('education_match', 'mismatch')
        if edu_match == 'exact':
            parts.append("Education matches requirements")
        elif edu_match == 'related':
            parts.append("Education is related to requirements")
        
        return '. '.join(parts) + '.' if parts else "Evaluation completed."
    
    def _get_error_result(self, message: str) -> Dict:
        """Return a safe error result that won't crash the pipeline."""
        return {
            'score': 0,
            'explanation': message,
            'strengths': [],
            'gaps': ["Unable to assess qualifications"],
            'extraction_details': {
                'critical_skills_required': [],
                'critical_skills_matched': [],
                'critical_skills_missing': [],
                'preferred_skills_matched': [],
                'is_fresher_role': False,
                'experience_evidence': 'none',
                'education_match': 'mismatch',
                'work_history_relevance': 'none',
                'score_breakdown': {},
                'parse_stage': 'ATS_ERROR'
            }
        }
    
    def _format_education(self, education_list) -> str:
        """Format education list for display."""
        if not education_list:
            return "Not specified"
        
        formatted = []
        for edu in education_list:
            if isinstance(edu, dict):
                degree = edu.get('degree', 'Degree')
                institution = edu.get('institution', '')
                year = edu.get('year', '')
                formatted.append(f"- {degree}, {institution} ({year})")
            else:
                formatted.append(f"- {edu}")
        
        return '\n'.join(formatted) if formatted else "Not specified"
    
    def _format_work_history(self, work_history_list) -> str:
        """Format work history for display."""
        if not work_history_list:
            return "Not specified"
        
        formatted = []
        for work in work_history_list:
            if isinstance(work, dict):
                title = work.get('title', 'Position')
                company = work.get('company', 'Company')
                duration = work.get('duration', '')
                description = work.get('description', '')
                formatted.append(f"- {title} at {company} ({duration})")
                if description:
                    if isinstance(description, list):
                        formatted.append(f"  {'; '.join(description)}")
                    else:
                        formatted.append(f"  {description}")
            else:
                formatted.append(f"- {work}")
        
        return '\n'.join(formatted) if formatted else "Not specified"
    
    def _format_languages(self, languages) -> str:
        """Format languages for display."""
        if not languages:
            return "Not specified"
        
        if isinstance(languages, list):
            formatted = []
            for lang in languages:
                if isinstance(lang, dict):
                    name = lang.get('language', 'Unknown')
                    proficiency = lang.get('proficiency', '')
                    formatted.append(f"{name} ({proficiency})" if proficiency else name)
                else:
                    formatted.append(str(lang))
            return ', '.join(formatted)
        
        return str(languages)


# Test function
if __name__ == "__main__":
    # Test the ATSResponseParser with malformed JSON
    test_cases = [
        # Case 1: Valid JSON
        '{"critical_skills_required": ["skill1"], "is_fresher_role": true}',
        # Case 2: Trailing comma
        '{"critical_skills_required": ["skill1",], "is_fresher_role": true}',
        # Case 3: Random word after quote
        '{"critical_skills_required": ["skill1"furlough], "is_fresher_role": true}',
        # Case 4: Unclosed array
        '{"critical_skills_required": ["skill1","skill2""is_fresher_role": true}',
    ]
    
    for i, test in enumerate(test_cases):
        print(f"\n{'='*60}")
        print(f"Test Case {i+1}")
        print(f"{'='*60}")
        result, success, stage = ATSResponseParser.parse(test, f"TestCandidate{i+1}")
        print(f"Success: {success}, Stage: {stage}")
        print(f"Result: {json.dumps(result, indent=2)}")
