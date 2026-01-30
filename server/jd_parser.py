"""
Job Description Parser Service
Extracts text from PDF/DOCX files and uses AI to extract structured job data
"""

import os
import json
import traceback
from typing import Dict, Optional
import PyPDF2
from docx import Document
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

# Configure Gemini
genai.configure(api_key=os.getenv('GOOGLE_API_KEY'))


class JDParserService:
    def __init__(self):
        self.model = genai.GenerativeModel('gemini-2.5-flash')
    
    def extract_text_from_pdf(self, file_path: str) -> str:
        """Extract text content from PDF file"""
        try:
            text = ""
            with open(file_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                for page in pdf_reader.pages:
                    text += page.extract_text() + "\n"
            return text.strip()
        except Exception as e:
            print(f"Error extracting text from PDF: {e}")
            traceback.print_exc()
            raise Exception(f"Failed to read PDF file: {str(e)}")
    
    def extract_text_from_docx(self, file_path: str) -> str:
        """Extract text content from DOCX file"""
        try:
            doc = Document(file_path)
            text = "\n".join([paragraph.text for paragraph in doc.paragraphs])
            return text.strip()
        except Exception as e:
            print(f"Error extracting text from DOCX: {e}")
            traceback.print_exc()
            raise Exception(f"Failed to read DOCX file: {str(e)}")
    
    def extract_text(self, file_path: str) -> str:
        """Extract text from JD file (PDF or DOCX)"""
        file_extension = os.path.splitext(file_path)[1].lower()
        
        if file_extension == '.pdf':
            return self.extract_text_from_pdf(file_path)
        elif file_extension in ['.docx', '.doc']:
            return self.extract_text_from_docx(file_path)
        else:
            raise ValueError(f"Unsupported file format: {file_extension}")
    
    def parse_jd(self, jd_text: str) -> Dict:
        """
        Use AI to extract structured data from job description text
        
        Returns:
            dict: {
                'title': str,
                'location': str,
                'job_type': str,
                'experience_required': str,
                'description': str
            }
        """
        try:
            prompt = f"""Extract the following information from this job description text and return it as valid JSON.

Job Description Text:
{jd_text}

Extract:
- title: Job title/position name (e.g., "Software Engineer", "Data Scientist", "Telesales Executive")
- location: Job location (e.g., "Chennai, India", "Remote", "Bangalore")
- job_type: Type of employment (one of: "Full-Time", "Part-Time", "Contract", "Internship")
- experience_required: Required experience (e.g., "2+ Years", "3-5 Years", "Fresher")
- description: Complete job description including responsibilities, requirements, qualifications, and any other relevant details

Return ONLY valid JSON with these exact keys. If information is not found, use empty string for strings.

Example format:
{{
  "title": "Software Engineer",
  "location": "Chennai, India",
  "job_type": "Full-Time",
  "experience_required": "2+ Years",
  "description": "Complete job description text here..."
}}

Important:
- Extract the complete job description text for the 'description' field
- If job_type is not explicitly mentioned, infer from context (default to "Full-Time")
- If location is not mentioned, use "Not Specified"
- If experience is not mentioned, use "Not Specified"
- Return ONLY the JSON object, no additional text or markdown formatting.
"""

            response = self.model.generate_content(prompt)
            response_text = response.text.strip()
            
            # Clean up response - remove markdown code blocks if present
            if response_text.startswith('```json'):
                response_text = response_text[7:]
            if response_text.startswith('```'):
                response_text = response_text[3:]
            if response_text.endswith('```'):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            # Parse JSON
            parsed_data = json.loads(response_text)
            
            # Validate and set defaults
            result = {
                'title': parsed_data.get('title', '').strip() or 'Untitled Position',
                'location': parsed_data.get('location', '').strip() or 'Not Specified',
                'job_type': parsed_data.get('job_type', '').strip() or 'Full-Time',
                'experience_required': parsed_data.get('experience_required', '').strip() or 'Not Specified',
                'description': parsed_data.get('description', '').strip() or jd_text  # Fallback to full text
            }
            
            # Normalize job_type to match expected values
            job_type_lower = result['job_type'].lower()
            if 'full' in job_type_lower or 'fulltime' in job_type_lower:
                result['job_type'] = 'Full-Time'
            elif 'part' in job_type_lower or 'parttime' in job_type_lower:
                result['job_type'] = 'Part-Time'
            elif 'contract' in job_type_lower:
                result['job_type'] = 'Contract'
            elif 'intern' in job_type_lower:
                result['job_type'] = 'Internship'
            else:
                result['job_type'] = 'Full-Time'  # Default
            
            return result
            
        except json.JSONDecodeError as e:
            print(f"Error parsing AI response as JSON: {e}")
            print(f"Response text: {response_text}")
            traceback.print_exc()
            # Fallback: return basic structure with extracted text
            return {
                'title': jd_text.split('\n')[0][:100] if jd_text else 'Untitled Position',
                'location': 'Not Specified',
                'job_type': 'Full-Time',
                'experience_required': 'Not Specified',
                'description': jd_text
            }
        except Exception as e:
            print(f"Error parsing JD with AI: {e}")
            traceback.print_exc()
            # Fallback: return basic structure with extracted text
            return {
                'title': jd_text.split('\n')[0][:100] if jd_text else 'Untitled Position',
                'location': 'Not Specified',
                'job_type': 'Full-Time',
                'experience_required': 'Not Specified',
                'description': jd_text
            }
    
    def parse_jd_file(self, file_path: str) -> Dict:
        """Extract text from file and parse it into structured JD data"""
        try:
            # Extract text from file
            jd_text = self.extract_text(file_path)
            
            if not jd_text or len(jd_text.strip()) < 10:
                raise Exception("Could not extract meaningful text from the file")
            
            # Parse with AI
            parsed_data = self.parse_jd(jd_text)
            
            # Add raw text for reference
            parsed_data['raw_text'] = jd_text
            
            return parsed_data
            
        except Exception as e:
            print(f"Error parsing JD file: {e}")
            traceback.print_exc()
            raise Exception(f"Failed to parse job description file: {str(e)}")

