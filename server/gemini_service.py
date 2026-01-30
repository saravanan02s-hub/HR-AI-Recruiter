import os
from dotenv import load_dotenv
import google.generativeai as genai
from google.cloud import texttospeech
import base64
import traceback
from token_tracker import get_tracker
import json
import random

load_dotenv()

# Configure Gemini
genai.configure(api_key=os.getenv('GOOGLE_API_KEY'))

class GeminiService:
    def __init__(self):
        # Use full path for credentials
        creds_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
        if creds_path and not os.path.isabs(creds_path):
            creds_path = os.path.join(os.path.dirname(__file__), creds_path)
            os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = creds_path
            print(f"Credentials path: {creds_path}")

        self.model = genai.GenerativeModel('gemini-2.5-flash')
        try:
            self.tts_client = texttospeech.TextToSpeechClient()
            print("TTS Client initialized successfully")
        except Exception as e:
            print(f"TTS Client init error: {e}")
            traceback.print_exc()
            self.tts_client = None

    def generate_greeting(self, candidate_name, job_title, language="English"):
        """Generate personalized greeting for interview start"""
        greetings = {
            "english": f"Hello {candidate_name}! Congratulations on being selected for the {job_title} position at matrimony.com. I'm excited to conduct your interview today. Let's begin with a few questions to understand your qualifications better.",
            "tamil": f"வணக்கம் {candidate_name}! matrimony.com-ல் {job_title} position-க்கு நீங்க shortlist ஆகிட்டீங்க, வாழ்த்துக்கள்! இன்னைக்கு உங்க interview-ஐ நடத்த போறேன். உங்க qualification-ஐ நல்லா புரிஞ்சுக்க சில questions கேக்கலாம்.",
            "hindi": f"नमस्ते {candidate_name}! matrimony.com में {job_title} position के लिए आपका selection हुआ है, बधाई हो! आज मैं आपका interview लूँगी। चलिए कुछ questions से शुरू करते हैं।",
            "telugu": f"నమస్కారం {candidate_name}! matrimony.com లో {job_title} position కి మీరు select అయ్యారు, అభినందనలు! ఈరోజు మీ interview నేను conduct చేస్తాను. మీ qualifications గురించి కొన్ని questions అడుగుదాం.",
            "kannada": f"ನಮಸ್ಕಾರ {candidate_name}! matrimony.com ನಲ್ಲಿ {job_title} position ಗೆ ನೀವು select ಆಗಿದ್ದೀರಿ, ಅಭಿನಂದನೆಗಳು! ಇಂದು ನಾನು ನಿಮ್ಮ interview ಅನ್ನು conduct ಮಾಡುತ್ತೇನೆ. ನಿಮ್ಮ qualifications ಬಗ್ಗೆ ಕೆಲವು questions ಕೇಳೋಣ.",
            "marathi": f"नमस्कार {candidate_name}! matrimony.com मध्ये {job_title} position साठी तुमची selection झाली आहे, अभिनंदन! आज मी तुमचा interview घेणार आहे. तुमच्या qualifications बद्दल काही questions विचारूया.",
            "bengali": f"নমস্কার {candidate_name}! matrimony.com-এ {job_title} position-এর জন্য আপনার selection হয়েছে, অভিনন্দন! আজ আমি আপনার interview নেব। চলুন আপনার qualifications সম্পর্কে কিছু questions জিজ্ঞাসা করি।",
            "malayalam": f"നമസ്കാരം {candidate_name}! matrimony.com-ൽ {job_title} position-ലേക്ക് നിങ്ങളെ തിരഞ്ഞെടുത്തു, അഭിനന്ദനങ്ങൾ! ഇന്ന് ഞാൻ നിങ്ങളുടെ interview നടത്തും. നിങ്ങളുടെ qualifications മനസ്സിലാക്കാൻ കുറച്ച് questions ചോദിക്കാം.",
            "gujarati": f"નમસ્તે {candidate_name}! matrimony.com માં {job_title} position માટે તમારી selection થઈ છે, અભિનંદન! આજે હું તમારો interview લઈશ. ચાલો તમારી qualifications વિશે કેટલાક questions પૂછીએ.",
        }
        return greetings.get(language.lower(), greetings["english"])
    def generate_question(self, difficulty="Medium", language="English", job_role="Telesales", question_number=1, total_questions=5, question_type="technical", question_generation_type="static"):
        """Generate interview question using Gemini - supports English, Tamil, Hindi, Telugu, Kannada
        question_generation_type: "static" for static questions from JSON, "dynamic" for AI-generated questions
        Fallback order: static -> dynamic -> fallback question"""
        lang_lower = language.lower()
        
        # Fallback questions by language (final fallback)
        fallback_questions = {
            "tamil": {
                1: "உங்களுக்கு telesalesல என்ன மாதிரியான experience இருக்கு?",
                2: "ஒரு customer உங்க serviceஐ நம்பலைன்னா, நீங்க எப்படி handle பண்ணுவீங்க?",
                3: "premium membership வாங்க தயங்கற customerஐ நீங்க எப்படி convince பண்ணுவீங்க?",
                4: "matrimony industryல telesales job ஏன் பண்ண விரும்புறீங்க?",
                5: "நிறைய rejection வந்தாலும் எப்படி motivatedஆ இருப்பீங்க?"
            },
            "hindi": {
                1: "आपको telesales में किस तरह का experience है?",
                2: "अगर कोई customer आपकी service पर भरोसा नहीं करता, तो आप कैसे handle करेंगे?",
                3: "जो customer premium membership लेने में हिचकिचा रहा है, उसे आप कैसे convince करेंगे?",
                4: "आप matrimony industry में telesales job क्यों करना चाहते हैं?",
                5: "बहुत सारे rejection के बाद भी आप कैसे motivated रहेंगे?"
            },
            "telugu": {
                1: "మీకు telesales లో ఎలాంటి experience ఉంది?",
                2: "ఒక customer మీ service ని నమ్మకపోతే, మీరు ఎలా handle చేస్తారు?",
                3: "premium membership కొనడానికి망설ిస్తున్న customer ని మీరు ఎలా convince చేస్తారు?",
                4: "మీరు matrimony industry లో telesales job ఎందుకు చేయాలనుకుంటున్నారు?",
                5: "చాలా rejection లు వచ్చినా మీరు ఎలా motivated గా ఉంటారు?"
            },
            "kannada": {
                1: "ನಿಮಗೆ telesales ನಲ್ಲಿ ಯಾವ ರೀತಿಯ experience ಇದೆ?",
                2: "ಒಬ್ಬ customer ನಿಮ್ಮ service ಅನ್ನು ನಂಬದಿದ್ದರೆ, ನೀವು ಹೇಗೆ handle ಮಾಡುತ್ತೀರಿ?",
                3: "premium membership ತೆಗೆದುಕೊಳ್ಳಲು망설ುತ್ತಿರುವ customer ಅನ್ನು ನೀವು ಹೇಗೆ convince ಮಾಡುತ್ತೀರಿ?",
                4: "ನೀವು matrimony industry ನಲ್ಲಿ telesales job ಏಕೆ ಮಾಡಲು ಬಯಸುತ್ತೀರಿ?",
                5: "ಬಹಳಷ್ಟು rejection ಗಳು ಬಂದರೂ ನೀವು ಹೇಗೆ motivated ಆಗಿ ಇರುತ್ತೀರಿ?"
            },
            "marathi": {
                1: "तुम्हाला telesales मध्ये कोणत्या प्रकारचा experience आहे?",
                2: "जर customer तुमच्या service वर विश्वास ठेवत नसेल, तर तुम्ही कसे handle कराल?",
                3: "premium membership घेण्यास संकोच करणाऱ्या customer ला तुम्ही कसे convince कराल?",
                4: "तुम्ही matrimony industry मध्ये telesales job का करू इच्छिता?",
                5: "खूप rejection आल्यानंतर देखील तुम्ही कसे motivated राहाल?"
            },
            "bengali": {
                1: "আপনার telesales-এ কি ধরনের experience আছে?",
                2: "যদি কোনো customer আপনার service-এ বিশ্বাস না করে, তাহলে আপনি কীভাবে handle করবেন?",
                3: "যে customer premium membership নিতে দ্বিধা করছে, তাকে আপনি কীভাবে convince করবেন?",
                4: "আপনি matrimony industry-তে telesales job কেন করতে চান?",
                5: "অনেক rejection-এর পরেও আপনি কীভাবে motivated থাকবেন?"
            },
            "malayalam": {
                1: "നിങ്ങൾക്ക് telesales-ൽ എന്ത് തരത്തിലുള്ള experience ഉണ്ട്?",
                2: "ഒരു customer നിങ്ങളുടെ service വിശ്വസിക്കുന്നില്ലെങ്കിൽ, നിങ്ങൾ എങ്ങനെ handle ചെയ്യും?",
                3: "premium membership എടുക്കാൻ മടിക്കുന്ന customer-നെ നിങ്ങൾ എങ്ങനെ convince ചെയ്യും?",
                4: "matrimony industry-യിൽ telesales job ചെയ്യാൻ നിങ്ങൾ ആഗ്രഹിക്കുന്നത് എന്തുകൊണ്ട്?",
                5: "ധാരാളം rejection കിട്ടിയാലും നിങ്ങൾ എങ്ങനെ motivated ആയി തുടരും?"
            },
            "gujarati": {
                1: "તમને telesales માં કેવા પ્રકારનો experience છે?",
                2: "જો કોઈ customer તમારી service પર વિશ્વાસ ન કરે, તો તમે કેવી રીતે handle કરશો?",
                3: "premium membership લેવામાં망설ી રહેલા customer ને તમે કેવી રીતે convince કરશો?",
                4: "તમે matrimony industry માં telesales job કેમ કરવા માંગો છો?",
                5: "ઘણા બધા rejection પછી પણ તમે કેવી રીતે motivated રહેશો?"
            },
            "english": {
                1: "What kind of experience do you have in telesales?",
                2: "How would you handle a customer who doesn't trust your service?",
                3: "How would you convince a customer who is hesitant to buy premium membership?",
                4: "Why do you want to work in telesales in the matrimony industry?",
                5: "How do you stay motivated despite facing many rejections?"
            }
        }
        
        # Try static questions first if requested
        if question_generation_type == "static":
            try:
                static_questions_path = os.getenv("STATIC_QUESTIONS_FILE")
                if not static_questions_path:
                    raise ValueError("STATIC_QUESTIONS_FILE not found in env")
                with open(static_questions_path, "r", encoding="utf-8") as f:
                    all_questions = json.load(f)
                
                # Fuzzy matching: Extract core job category from job title
                # Define known job categories that exist in static_questions.json
                known_categories = ["telesales", "sales", "customer_service", "support", "marketing"]
                
                # Normalize job role to lowercase
                job_role_lower = job_role.lower()
                
                # Find matching category by checking if any known category is in the job title
                matched_category = None
                for category in known_categories:
                    if category in job_role_lower or category.replace("_", " ") in job_role_lower:
                        matched_category = category
                        break
                
                # If no match found, try word-by-word matching
                if not matched_category:
                    job_words = job_role_lower.replace("_", " ").split()
                    for word in job_words:
                        if word in known_categories:
                            matched_category = word
                            break
                
                # Default to the first word if still no match
                if not matched_category:
                    matched_category = job_role_lower.replace(" ", "_").split("_")[0]
                
                # Construct the key: category_language (e.g., "telesales_tamil")
                questions_key = f"{matched_category}_{lang_lower}"
                
                print(f"🔍 Job role: '{job_role}' -> Matched category: '{matched_category}'")
                print(f"🔍 Looking for static questions with key: {questions_key}")
                
                # Get questions dictionary for this job role and language
                questions_dict = all_questions.get(questions_key, {})
                
                if not questions_dict or len(questions_dict) == 0:
                    raise ValueError(f"No static questions for key: {questions_key}")

                # Convert dict to list of questions (q1, q2, q3, ...)
                questions_list = [questions_dict[f"q{i}"] for i in range(1, len(questions_dict) + 1) if f"q{i}" in questions_dict]
                
                if not questions_list:
                    raise ValueError(f"No questions found in {questions_key}")

                # Return question by index (cycle through if question_number exceeds available questions)
                index = (question_number - 1) % len(questions_list)
                question_text = questions_list[index]
                print(f"✅ Generated static question #{question_number} in {language}: {question_text[:100]}...")
                return question_text

            except Exception as e:
                print(f"⚠️ Static question error: {e}")
                traceback.print_exc()
                print("🔄 Falling back to dynamic question generation...")
                # Fall through to dynamic generation
        
        # Dynamic question generation (or fallback from static)
        if question_generation_type == "dynamic" or question_generation_type == "static":
            try:
                # Determine difficulty based on question number
                actual_difficulty = "Difficult" if question_number <= 3 else "Normal"

                # Question type specific prompts
                type_prompts = {
                    "resume": "Ask about their past experience, skills, education, or work history mentioned in their resume",
                    "technical": "Ask about technical skills, job-specific knowledge, problem-solving abilities, or industry expertise",
                    "hr": "Ask about their motivation, career goals, cultural fit, work style, or behavioral aspects"
                }

                type_instruction = type_prompts.get(question_type.lower(), type_prompts["resume"])

                # Base prompt for all languages
                base_prompt = f"""You are conducting a job interview for a {job_role} position at matrimony.com.

                Generate interview question #{question_number} of {total_questions}.
                Question Type: {question_type.upper()}
                Difficulty level: {actual_difficulty}

                Job Role: {job_role} at matrimony.com (matchmaking/matrimonial services company)

                Question Requirements:
                - {type_instruction}
                - For DIFFICULT questions: Ask about handling objections, complex scenarios, or challenging situations
                - For NORMAL questions: Ask about basic skills, experience, or motivation
                - Keep questions practical and relevant to {job_role} in the matrimonial industry
                - Questions should be answerable in 30-60 seconds
                - Make it conversational and realistic"""

                # Add language-specific instructions
                if lang_lower == "tamil":
                    prompt = base_prompt + """

                TAMIL LANGUAGE STYLE REQUIREMENTS:
                - Use simple everyday spoken Tamil (NOT too pure Tamil, NOT formal, NOT slang)
                - Prefer natural forms like "உங்களுக்கு", "உங்க", "கொஞ்சம்", "சரி", "பாருங்க"
                - Avoid formal words like "உங்களிடம்", "இத்தகவல்", "எனினும்", "ஆயினும்"
                - You may mix common Tanglish terms (experience, shift, performance, confirm, role, customer, service, etc.)
                - Sound like a friendly, professional HR interviewer (no district slang or buddy tone)
                - Absolutely NO filler sounds or hesitation
                - Keep sentences short, clear, steady
                - Use polite pronouns ("நீங்கள்", "தயவு செய்து") without sounding stiff

                CRITICAL PRONUNCIATION RULES (MUST FOLLOW):
                - NEVER use hyphens between English and Tamil words
                - Instead of "customer-ஐ" write "customerஐ" or "customerஆ" (no hyphen, no space)
                - Instead of "service-ஐ" write "serviceஐ" or "serviceஆ" (no hyphen, no space)
                - Instead of "experience-ல" write "experienceல" (no hyphen, no space)
                - Tamil suffixes should be directly attached to English words WITHOUT any hyphen or space
                - This ensures smooth, natural pronunciation without word breaks

                Examples:
                WRONG: "customer-ஐ", "service-ல", "experience-க்கு"
                CORRECT: "customerஐ", "serviceல", "experienceக்கு"

                Generate ONLY the Tamil question text, no additional formatting or labels."""

                elif lang_lower == "hindi":
                    prompt = base_prompt + """

                HINDI LANGUAGE STYLE REQUIREMENTS:
                - Use simple conversational Hindi (NOT overly formal, NOT pure Sanskrit-heavy Hindi)
                - Mix common English terms naturally (experience, customer, service, sales, target, etc.)
                - Sound like a friendly, professional HR interviewer
                - Use polite forms: "आप", "आपका", "कृपया"
                - Avoid overly formal words like "आपसे निवेदन है", "सादर"
                - Keep sentences clear and natural
                - NO filler sounds or hesitation

                Generate ONLY the Hindi question text, no additional formatting or labels."""

                elif lang_lower == "telugu":
                    prompt = base_prompt + """

                TELUGU LANGUAGE STYLE REQUIREMENTS:
                - Use simple conversational Telugu (NOT overly formal or literary Telugu)
                - Mix common English terms naturally (experience, customer, service, sales, etc.)
                - Sound like a friendly, professional HR interviewer
                - Use polite forms: "మీరు", "మీ", "దయచేసి"
                - Keep sentences clear and natural
                - NO filler sounds or hesitation

                Generate ONLY the Telugu question text, no additional formatting or labels."""

                elif lang_lower == "kannada":
                    prompt = base_prompt + """

                    KANNADA LANGUAGE STYLE REQUIREMENTS:
                    - Use simple conversational Kannada (NOT overly formal or literary Kannada)
                    - Mix common English terms naturally (experience, customer, service, sales, etc.)
                    - Sound like a friendly, professional HR interviewer
                    - Use polite forms: "ನೀವು", "ನಿಮ್ಮ", "ದಯವಿಟ್ಟು"
                    - Keep sentences clear and natural
                    - NO filler sounds or hesitation

                    Generate ONLY the Kannada question text, no additional formatting or labels."""


                elif lang_lower == "marathi":
                    prompt = base_prompt + """

                    MARATHI LANGUAGE STYLE REQUIREMENTS:
                    - Use simple conversational Marathi (NOT overly formal or literary Marathi)
                    - Mix common English terms naturally (experience, customer, service, sales, etc.)
                    - Sound like a friendly, professional HR interviewer
                    - Use polite forms: "तुम्ही", "तुमचा", "कृपया"
                    - Keep sentences clear and natural
                    - NO filler sounds or hesitation

                    Generate ONLY the Marathi question text, no additional formatting or labels."""

                elif lang_lower == "bengali":
                    prompt = base_prompt + """

                    BENGALI LANGUAGE STYLE REQUIREMENTS:
                    - Use simple conversational Bengali (NOT overly formal or literary Bengali)
                    - Mix common English terms naturally (experience, customer, service, sales, etc.)
                    - Sound like a friendly, professional HR interviewer
                    - Use polite forms: "আপনি", "আপনার", "দয়া করে"
                    - Keep sentences clear and natural
                    - NO filler sounds or hesitation

                    Generate ONLY the Bengali question text, no additional formatting or labels."""

                elif lang_lower == "malayalam":
                    prompt = base_prompt + """

                    MALAYALAM LANGUAGE STYLE REQUIREMENTS:
                    - Use simple conversational Malayalam (NOT overly formal or literary Malayalam)
                    - Mix common English terms naturally (experience, customer, service, sales, etc.)
                    - Sound like a friendly, professional HR interviewer
                    - Use polite forms: "നിങ്ങൾ", "നിങ്ങളുടെ", "ദയവായി"
                    - Keep sentences clear and natural
                    - NO filler sounds or hesitation

                    Generate ONLY the Malayalam question text, no additional formatting or labels."""

                elif lang_lower == "gujarati":
                    prompt = base_prompt + """

                    GUJARATI LANGUAGE STYLE REQUIREMENTS:
                    - Use simple conversational Gujarati (NOT overly formal or literary Gujarati)
                    - Mix common English terms naturally (experience, customer, service, sales, etc.)
                    - Sound like a friendly, professional HR interviewer
                    - Use polite forms: "તમે", "તમારું", "કૃપા કરીને"
                    - Keep sentences clear and natural
                    - NO filler sounds or hesitation

                    Generate ONLY the Gujarati question text, no additional formatting or labels."""

                else:  # English
                    prompt = base_prompt + """

                    Language: English
                    Generate ONLY the question text, no additional formatting or labels."""

                # Generate with optimized settings
                generation_config = {
                    'temperature': 0.7,
                    'top_p': 0.9,
                    'top_k': 40
                }

                response = self.model.generate_content(prompt, generation_config=generation_config)
                question_text = response.text.strip().replace('"', '').replace("'", "").strip()

                # Log token usage
                tracker = get_tracker()
                usage = response.usage_metadata
                tracker.log_usage(
                    operation="question_generation",
                    input_tokens=usage.prompt_token_count,
                    output_tokens=usage.candidates_token_count,
                    metadata={
                        'language': language,
                        'difficulty': actual_difficulty,
                        'question_number': question_number,
                        'question_type': question_type
                    }
                )

                print(f" Generated {actual_difficulty} question #{question_number} in {language}: {question_text[:100]}...")

                return question_text

            except Exception as e:
                print(f"❌ Error generating dynamic question: {e}")
                traceback.print_exc()
                print("🔄 Falling back to final fallback question...")
                
                # Final fallback: use hardcoded fallback questions
                lang_fallback = fallback_questions.get(lang_lower, fallback_questions["english"])
                fallback_question = lang_fallback.get(question_number, lang_fallback.get(1, "Tell me about your experience."))
                print(f"✅ Using fallback question #{question_number} in {language}")
                return fallback_question
        
        # If somehow we get here, use fallback
        lang_fallback = fallback_questions.get(lang_lower, fallback_questions["english"])
        return lang_fallback.get(question_number, lang_fallback.get(1, "Tell me about your experience."))

    def preprocess_mixed_language_text(self, text, language='tamil'):
        """Preprocess mixed-language text for better TTS pronunciation"""
        import re

        if language.lower() == 'tamil':
            # Replace common patterns that cause breaks
            # Pattern: English word + Tamil suffix (e.g., "customer-ஐ" -> "customerஐ")
            text = re.sub(r'([a-zA-Z]+)-([அ-ஔ])', r'\1\2', text)

            # Replace specific Tamil suffixes with phonetic equivalents
            replacements = {
                'ஐ': 'ஆ',  # Replace -ai with -aa for smoother pronunciation
                '-ல': 'ல',  # Remove hyphens before Tamil characters
                '-க்கு': 'க்கு',
                '-உம்': 'உம்',
                '-ஆ': 'ஆ'
            }

            for old, new in replacements.items():
                text = text.replace(old, new)

        elif language.lower() == 'hindi':
            # Remove hyphens between English and Hindi
            text = re.sub(r'([a-zA-Z]+)-([अ-ह])', r'\1\2', text)

        elif language.lower() in ['telugu', 'kannada', 'bengali', 'malayalam', 'gujarati']:
            # Remove hyphens between English and regional language
            # Telugu: ఀ-౿, Kannada: ಀ-೿, Bengali: অ-৿, Malayalam: ഀ-ൿ, Gujarati: અ-૿
            text = re.sub(r'([a-zA-Z]+)-([ఀ-౿ಀ-೿অ-৿ഀ-ൿઅ-૿])', r'\1\2', text)

        return text

    def text_to_speech(self, text, language='english'):
        """Convert text to speech using Google Cloud TTS with Chirp 3 HD model"""
        if not self.tts_client:
            print("TTS client not available - skipping audio generation")
            return None

        try:
            # Preprocess text for better mixed-language pronunciation
            processed_text = self.preprocess_mixed_language_text(text, language)
            print(f" Original text: {text}")
            print(f" Processed text: {processed_text}")

            # Map language to voice codes
            voice_map = {
                'tamil': 'ta-IN',
                'hindi': 'hi-IN',
                'english': 'en-US',
                'telugu': 'te-IN',
                'kannada': 'kn-IN',
                'marathi': 'mr-IN',
                'bengali': 'bn-IN',
                'malayalam': 'ml-IN',
                'gujarati': 'gu-IN'
            }

            lang_code = voice_map.get(language.lower(), 'en-US')
            print(f"🔊 Generating TTS for language: {lang_code} using Chirp 3 HD")

            # Use SSML for better control over pronunciation
            ssml_text = f'<speak><prosody rate="0.95">{processed_text}</prosody></speak>'

            synthesis_input = texttospeech.SynthesisInput(ssml=ssml_text)

            # Chirp 3 HD voice names by language
            chirp_voices = {
                'en-US': 'en-US-Chirp3-HD-Aoede',
                'ta-IN': 'ta-IN-Chirp3-HD-Aoede',
                'hi-IN': 'hi-IN-Chirp3-HD-Aoede',
                'te-IN': 'te-IN-Chirp3-HD-Aoede',
                'kn-IN': 'kn-IN-Chirp3-HD-Aoede',
                'mr-IN': 'mr-IN-Chirp3-HD-Aoede',
                'bn-IN': 'bn-IN-Chirp3-HD-Aoede',
                'ml-IN': 'ml-IN-Chirp3-HD-Aoede',
                'gu-IN': 'gu-IN-Chirp3-HD-Aoede'
            }

            voice_name = chirp_voices.get(lang_code, 'en-US-Chirp3-HD-Aoede')

            voice = texttospeech.VoiceSelectionParams(
                language_code=lang_code,
                name=voice_name
            )

            # Audio config for high quality
            audio_config = texttospeech.AudioConfig(
                audio_encoding=texttospeech.AudioEncoding.MP3,
                speaking_rate=1.0,
                pitch=0.0,
                effects_profile_id=['headphone-class-device'],
                sample_rate_hertz=24000
            )

            # Generate speech
            response = self.tts_client.synthesize_speech(
                input=synthesis_input,
                voice=voice,
                audio_config=audio_config
            )

            # Return base64 encoded audio
            audio_base64 = base64.b64encode(response.audio_content).decode('utf-8')
            print(f"Chirp 3 HD TTS generated successfully for {lang_code}")

            # Log TTS usage
            tracker = get_tracker()
            tracker.log_tts_usage(
                operation="tts_synthesis",
                character_count=len(processed_text),
                language=lang_code,
                voice_type="Chirp3-HD",
                metadata={
                    'original_length': len(text),
                    'processed_length': len(processed_text)
                }
            )

            return audio_base64

        except Exception as e:
            print(f" TTS Error: {e}")
            traceback.print_exc()

            # Fallback to standard voices
            try:
                print(" Falling back to standard TTS voices...")

                synthesis_input = texttospeech.SynthesisInput(text=text)

                voice = texttospeech.VoiceSelectionParams(
                    language_code=lang_code,
                    ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL
                )

                audio_config = texttospeech.AudioConfig(
                    audio_encoding=texttospeech.AudioEncoding.MP3,
                    speaking_rate=1.0,
                    pitch=0.0
                )

                response = self.tts_client.synthesize_speech(
                    input=synthesis_input,
                    voice=voice,
                    audio_config=audio_config
                )

                audio_base64 = base64.b64encode(response.audio_content).decode('utf-8')
                print(f" Fallback TTS generated successfully")

                # Log TTS usage (fallback)
                tracker = get_tracker()
                tracker.log_tts_usage(
                    operation="tts_synthesis_fallback",
                    character_count=len(text),
                    language=lang_code,
                    voice_type="Standard",
                    metadata={
                        'fallback': True
                    }
                )

                return audio_base64

            except Exception as fallback_error:
                print(f" Fallback TTS Error: {fallback_error}")
                traceback.print_exc()
                return None



