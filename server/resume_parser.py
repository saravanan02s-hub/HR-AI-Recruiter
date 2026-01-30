"""
Resume Parser Service
Uses pdfminer for text extraction and AI for structured data parsing
"""

import os
import re
import json
import traceback
from typing import Dict
from io import StringIO
from docx import Document
import google.generativeai as genai
from dotenv import load_dotenv

# pdfminer imports for PDF text extraction
from pdfminer.high_level import extract_text_to_fp
from pdfminer.layout import LAParams
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfinterp import PDFResourceManager, PDFPageInterpreter
from pdfminer.converter import TextConverter

load_dotenv()

# Configure Gemini
genai.configure(api_key=os.getenv('GOOGLE_API_KEY'))


class ResumeParserService:
    def __init__(self):
        self.model = genai.GenerativeModel('gemini-2.5-flash')
        # Configure generation for deterministic output
        self.generation_config = genai.types.GenerationConfig(
            temperature=0.0,  # Deterministic output
            top_p=1.0,
            top_k=1,
            candidate_count=1,
        )

    def extract_text_from_pdf(self, file_path: str) -> str:
        """
        Extract text from PDF using pdfminer (deterministic extraction)
        """
        try:
            output_string = StringIO()
            
            with open(file_path, 'rb') as file:
                # Create PDF resource manager
                resource_manager = PDFResourceManager()
                
                # Set layout parameters for better text extraction
                laparams = LAParams(
                    line_margin=0.5,
                    word_margin=0.1,
                    char_margin=2.0,
                    boxes_flow=0.5,
                    detect_vertical=False,
                    all_texts=True
                )
                
                # Create text converter
                device = TextConverter(
                    resource_manager, 
                    output_string, 
                    laparams=laparams
                )
                
                # Create PDF interpreter
                interpreter = PDFPageInterpreter(resource_manager, device)
                
                # Process each page
                for page in PDFPage.get_pages(file, check_extractable=True):
                    interpreter.process_page(page)
                
                device.close()
            
            text = output_string.getvalue()
            output_string.close()
            
            # Clean up the extracted text
            text = self._clean_extracted_text(text)
            
            print(f"[PDFMiner] Extracted {len(text)} characters from PDF")
            return text
            
        except Exception as e:
            print(f"Error extracting text from PDF with pdfminer: {e}")
            traceback.print_exc()
            raise Exception(f"Failed to read PDF file: {str(e)}")

    def _clean_extracted_text(self, text: str) -> str:
        """Clean up extracted text for better parsing"""
        if not text:
            return ""
        
        # Remove excessive whitespace while preserving structure
        lines = text.split('\n')
        cleaned_lines = []
        
        for line in lines:
            # Strip whitespace from each line
            line = line.strip()
            # Skip empty lines but keep non-empty ones
            if line:
                cleaned_lines.append(line)
        
        # Join with single newlines
        cleaned_text = '\n'.join(cleaned_lines)
        
        # Remove multiple consecutive newlines
        while '\n\n\n' in cleaned_text:
            cleaned_text = cleaned_text.replace('\n\n\n', '\n\n')
        
        return cleaned_text.strip()

    def extract_text_from_docx(self, file_path: str) -> str:
        """Extract text content from DOCX file"""
        try:
            doc = Document(file_path)
            paragraphs = []
            
            for paragraph in doc.paragraphs:
                text = paragraph.text.strip()
                if text:
                    paragraphs.append(text)
            
            # Also extract text from tables
            for table in doc.tables:
                for row in table.rows:
                    row_text = []
                    for cell in row.cells:
                        cell_text = cell.text.strip()
                        if cell_text:
                            row_text.append(cell_text)
                    if row_text:
                        paragraphs.append(' | '.join(row_text))
            
            text = '\n'.join(paragraphs)
            print(f"[DOCX] Extracted {len(text)} characters from DOCX")
            return text
            
        except Exception as e:
            print(f"Error extracting text from DOCX: {e}")
            traceback.print_exc()
            raise Exception(f"Failed to read DOCX file: {str(e)}")

    def extract_text(self, file_path: str) -> str:
        """Extract text from resume file (PDF or DOCX) using pdfminer"""
        file_extension = os.path.splitext(file_path)[1].lower()

        if file_extension == '.pdf':
            return self.extract_text_from_pdf(file_path)
        elif file_extension in ['.docx', '.doc']:
            return self.extract_text_from_docx(file_path)
        else:
            raise ValueError(f"Unsupported file format: {file_extension}")

    def parse_resume(self, resume_text: str) -> Dict:
        """
        Use AI to extract structured data from resume text
        Text is already extracted by pdfminer, AI only structures it
        """
        try:
            print(f"[LLM] Parsing {len(resume_text)} characters of resume text")
            
            prompt = f"""You are an expert resume parser. The resume text has been extracted from a PDF.
Your task is to structure this text into a JSON format.

**EXTRACTED RESUME TEXT:**
{resume_text}

**EXTRACT THE FOLLOWING FIELDS:**
- name: Full name of the candidate
- email: Email address
- phone: Phone number (if available)
- skills: Array of ALL skills (IMPORTANT: Extract from BOTH explicit skills section AND work experience descriptions)
- experience_years: Total years of professional experience (integer, calculate from work history)
- education: Array of education entries, each with {{degree, institution, year}}
- work_history: Array of work entries, each with {{title, company, duration, description}}
- language: Array of languages with proficiency levels, sorted alphabetically by language name
- certifications: Array of certifications/licenses (SORTED ALPHABETICALLY)
- achievements: Array of achievements/awards (SORTED ALPHABETICALLY)

**CRITICAL SKILL EXTRACTION RULES:**
1. Extract skills from the explicit "Skills" section
2. ALSO extract skills from work experience descriptions. For example:
   - "Handling inbound and outbound customer calls" → Extract: "Inbound/Outbound Calling", "Customer Handling"
   - "Resolving customer queries and complaints" → Extract: "Customer Query Resolution", "Complaint Handling"
   - "Providing accurate information about products and services" → Extract: "Product Knowledge", "Customer Service"
   - "Maintaining high levels of customer satisfaction" → Extract: "Customer Satisfaction", "Customer Relationship Management"
   - "Updating customer records" → Extract: "CRM", "Data Entry"
3. For telesales/customer service related experience, extract these implicit skills:
   - Call handling → "Telecalling", "Call Handling"
   - Customer interaction → "Customer Service", "Communication Skills"
   - Sales activities → "Sales", "Lead Conversion"
   - Query resolution → "Problem Solving", "Query Resolution"
   - Record keeping → "Documentation", "CRM"
4. SORT all skills alphabetically for consistency
5. Remove duplicates

**OTHER RULES:**
1. Extract ONLY information that is EXPLICITLY present in the text
2. DO NOT invent or assume any information not derivable from the text
3. SORT all arrays alphabetically for consistency
4. If information is not found, use empty array [] or empty string ""
5. For experience_years, return 0 if candidate is a fresher

**RETURN FORMAT:**
Return ONLY valid JSON with these exact keys:
{{
  "name": "string",
  "email": "string",
  "phone": "string",
  "skills": ["skill1", "skill2"],
  "experience_years": 0,
  "education": [{{"degree": "", "institution": "", "year": ""}}],
  "work_history": [{{"title": "", "company": "", "duration": "", "description": ""}}],
  "language": [{{"language": "", "proficiency": ""}}],
  "certifications": [],
  "achievements": []
}}

Return ONLY the JSON, no markdown, no explanation."""

            response = self.model.generate_content(
                prompt,
                generation_config=self.generation_config
            )
            response_text = response.text.strip()
            
            print(f"[LLM] Response preview: {response_text[:200]}...")
            print(f"Printing response_text before cleaningggggggggggggg", response_text)
            # Clean up response - remove markdown code blocks if present
            response_text = self._clean_json_response(response_text)
            
            # Parse JSON
            print(f"Printing parsed data after cleaninnggggg", response_text)
            parsed_data = json.loads(response_text)
            
            # Validate and normalize the parsed data
            parsed_data = self._normalize_parsed_data(parsed_data)
            
            print(f"[LLM] Successfully parsed resume for: {parsed_data.get('name', 'Unknown')}")
            return parsed_data

        except json.JSONDecodeError as e:
            print(f"JSON parsing error: {e}")
            print(f"Response text: {response_text}")
            return self._get_empty_result()
            
        except Exception as e:
            print(f"Error parsing resume with AI: {e}")
            traceback.print_exc()
            raise Exception(f"Failed to parse resume: {str(e)}")

    def _clean_json_response(self, response_text: str) -> str:
        """Clean up AI response to extract valid JSON"""
        if response_text.startswith('```json'):
            response_text = response_text[7:]
        if response_text.startswith('```'):
            response_text = response_text[3:]
        if response_text.endswith('```'):
            response_text = response_text[:-3]
        return response_text.strip()

    def _normalize_parsed_data(self, parsed_data: Dict) -> Dict:
        """Normalize and sort all fields for consistency"""
        
        # Ensure all required fields exist
        defaults = {
            'name': '',
            'email': '',
            'phone': '',
            'skills': [],
            'experience_years': 0,
            'education': [],
            'work_history': [],
            'language': [],
            'certifications': [],
            'achievements': []
        }
        
        for key, default_value in defaults.items():
            if key not in parsed_data or parsed_data[key] is None:
                parsed_data[key] = default_value
        
        # Normalize phone number - extract first valid phone if multiple present
        if parsed_data.get('phone'):
            phone = str(parsed_data['phone']).strip()
            # If phone contains multiple numbers (separated by /, comma, or "or"), take the first one
            if '/' in phone or ',' in phone or ' or ' in phone.lower():
                # Split by common separators and take first valid number
                # Extract all phone-like patterns (10+ digits)
                phone_patterns = re.findall(r'\d[\d\s\-\(\)]{8,}', phone)
                if phone_patterns:
                    # Take the first phone number and clean it
                    phone = phone_patterns[0].strip()
                    # Remove extra spaces and formatting
                    phone = re.sub(r'\s+', ' ', phone)
            # Truncate to 100 characters max (database limit)
            parsed_data['phone'] = phone[:100] if phone else ''
        
        # Sort skills alphabetically (CRITICAL for consistency)
        if parsed_data.get('skills'):
            parsed_data['skills'] = sorted([
                str(s).strip() for s in parsed_data['skills'] if s and str(s).strip()
            ])
        
        # Sort certifications alphabetically
        if parsed_data.get('certifications'):
            parsed_data['certifications'] = sorted([
                str(c).strip() for c in parsed_data['certifications'] if c and str(c).strip()
            ])
        
        # Sort achievements alphabetically
        if parsed_data.get('achievements'):
            parsed_data['achievements'] = sorted([
                str(a).strip() for a in parsed_data['achievements'] if a and str(a).strip()
            ])
        
        # Sort languages by language name
        if parsed_data.get('language'):
            parsed_data['language'] = sorted(
                [l for l in parsed_data['language'] if isinstance(l, dict)],
                key=lambda x: x.get('language', '').lower()
            )
        
        # Ensure experience_years is an integer
        try:
            parsed_data['experience_years'] = int(parsed_data.get('experience_years', 0))
        except (ValueError, TypeError):
            parsed_data['experience_years'] = 0
        
        return parsed_data

    def _get_empty_result(self) -> Dict:
        """Return empty result structure"""
        return {
            'name': '',
            'email': '',
            'phone': '',
            'skills': [],
            'experience_years': 0,
            'education': [],
            'work_history': [],
            'language': [],
            'certifications': [],
            'achievements': []
        }

    def parse_resume_file(self, file_path: str) -> Dict:
        """
        Complete pipeline:
        1. Extract text from file using pdfminer (deterministic)
        2. Parse into structured data using LLM
        """
        # Step 1: Extract text using pdfminer (deterministic)
        print(f"[ResumeParser] Step 1: Extracting text from {file_path}")
        resume_text = self.extract_text(file_path)

        if not resume_text or len(resume_text) < 50:
            raise Exception("Resume file appears to be empty or too short")

        print(f"[ResumeParser] Extracted text preview: {resume_text[:300]}...")
        
        # Step 2: Parse with AI (deterministic with temperature=0)
        print(f"[ResumeParser] Step 2: Parsing text with LLM")
        parsed_data = self.parse_resume(resume_text)

        # Store original text for reference
        parsed_data['resume_text'] = resume_text
        
        return parsed_data


# Test function
if __name__ == "__main__":
    import sys
    
    parser = ResumeParserService()
    
    if len(sys.argv) > 1:
        # Test with provided file
        file_path = sys.argv[1]
        print(f"Testing with file: {file_path}")
        result = parser.parse_resume_file(file_path)
        print("\n" + "="*50)
        print("PARSED RESULT:")
        print("="*50)
        print(json.dumps(result, indent=2, default=str))
    else:
        # Test with sample text
        sample_text = """
        SHRUTIKA YOGESH DHODIYA
        Phone: +91 76780 21322
        Email: shrutikadhodiya76@gmail.com
        
        EDUCATION
        • SSC Passed
        • HSC Passed
        • B.COM
        • MSCIT Certified
        
        SKILLS
        • Active Listening
        • Rapport Building
        • Teamwork
        • Time Management
        • Adaptability
        
        LANGUAGES KNOWN
        • Hindi (Fluent)
        • Marathi (Fluent)
        • English (Fluent)
        """
        
        result = parser.parse_resume(sample_text)
        print(json.dumps(result, indent=2))
