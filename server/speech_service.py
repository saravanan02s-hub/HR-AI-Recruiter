import os
import asyncio
import json
from google.cloud.speech_v2 import SpeechClient
from google.cloud.speech_v2.types import cloud_speech
from dotenv import load_dotenv

load_dotenv()

class GoogleCloudSTTService:
    """Google Cloud Speech-to-Text service using Chirp 3 model"""
    
    def __init__(self):
        # Set up credentials - use existing voicebot credentials
        creds_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
        
        # If not in env, look for the credentials file in the server directory
        if not creds_path:
            # Check for existing credentials file
            server_dir = os.path.dirname(__file__)
            possible_creds = [
                'voicebot-my-project-75138-004a5ee87934.json',
                'credentials.json',
                'service-account.json'
            ]
            
            for cred_file in possible_creds:
                test_path = os.path.join(server_dir, cred_file)
                if os.path.exists(test_path):
                    creds_path = test_path
                    print(f"✓ Found credentials: {cred_file}")
                    break
        
        if creds_path and not os.path.isabs(creds_path):
            creds_path = os.path.join(os.path.dirname(__file__), creds_path)
        
        if creds_path:
            os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = creds_path
            print(f"✓ Using credentials: {os.path.basename(creds_path)}")
            
            # Extract project ID from credentials file
            try:
                with open(creds_path, 'r') as f:
                    cred_data = json.load(f)
                    self.project_id = cred_data.get('project_id', 'voicebot-my-project-75138')
                    print(f"✓ Project ID from credentials: {self.project_id}")
            except Exception as e:
                print(f"⚠️ Could not read project ID from credentials: {e}")
                self.project_id = os.getenv('GOOGLE_CLOUD_PROJECT_ID', 'voicebot-my-project-75138')
        else:
            self.project_id = os.getenv('GOOGLE_CLOUD_PROJECT_ID', 'voicebot-my-project-75138')
            print(f"⚠️ No credentials file found, using default project: {self.project_id}")
            
        print(f"🎙️ Initializing Google Cloud STT with chirp_3 model (v2 API)")
        print(f"📍 Project ID: {self.project_id}")
        print(f"📍 Region: asia-south1 (India)")
        
    def get_language_code(self, language):
        """Map language names to BCP-47 language codes"""
        lang_map = {
            'tamil': 'ta-IN',
            'hindi': 'hi-IN',
            'english': 'en-US',
            'telugu': 'te-IN',
            'kannada': 'kn-IN',
            'marathi': 'mr-IN',
            'malayalam': 'ml-IN',
            'bengali': 'bn-IN',
            'gujarati': 'gu-IN'
        }
        return lang_map.get(language.lower(), 'en-US')
    
    def recognize_audio(self, audio_content, language='english'):
        """
        Recognize audio using Google Cloud STT v2 with Chirp 3 model (Batch mode)
        
        Args:
            audio_content: Audio bytes
            language: Language for recognition
            
        Returns:
            Transcription text
        """
        try:
            # Chirp 3 region for India (Tamil Nadu)
            chirp_region = "asia-south1"
            
            # Instantiates a client with regional endpoint (like TTS does)
            client_options = {"api_endpoint": f"{chirp_region}-speech.googleapis.com"}
            client = SpeechClient(client_options=client_options)
            
            language_code = self.get_language_code(language)
            print(f"🌍 STT Language: {language_code}")
            print(f"🎙️ Using Google Cloud Speech-to-Text v2 API with chirp_3 model (region: {chirp_region})")
            
            # Configure recognition - explicitly specify audio encoding (PCM 16kHz mono from browser)
            # Enhanced config for better accuracy with Indian languages
            config = cloud_speech.RecognitionConfig(
                explicit_decoding_config=cloud_speech.ExplicitDecodingConfig(
                    encoding=cloud_speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                    sample_rate_hertz=16000,
                    audio_channel_count=1,  # Mono audio from browser
                ),
                language_codes=[language_code],
                model="chirp_3",
            )
            
            request = cloud_speech.RecognizeRequest(
                recognizer=f"projects/{self.project_id}/locations/{chirp_region}/recognizers/_",
                config=config,
                content=audio_content,
            )
            
            # Transcribes the audio into text
            response = client.recognize(request=request)
            
            transcripts = []
            for result in response.results:
                if result.alternatives:
                    transcript = result.alternatives[0].transcript
                    print(f"✓ Transcript: {transcript}")
                    transcripts.append(transcript)
            
            return ' '.join(transcripts)
            
        except Exception as e:
            print(f"❌ STT Error: {e}")
            import traceback
            traceback.print_exc()
            return ""
    
    def streaming_recognize_sync(self, audio_generator, language='english'):
        """
        Streaming recognition by accumulating audio chunks and processing in batches
        Optimized for Indian languages with larger chunks and overlapping windows
        
        Args:
            audio_generator: Generator yielding audio chunks
            language: Language for recognition
            
        Yields:
            Transcript results
        """
        try:
            language_code = self.get_language_code(language)
            print(f"🌍 STT Language: {language_code}")
            print(f"🎙️ Using optimized batch processing for better accuracy")
            
            # Accumulate audio chunks
            audio_buffer = bytearray()
            # Larger chunk size for better context (5 seconds at 16kHz mono = 160000 bytes)
            # Indian languages need more context for accurate recognition
            chunk_size = 160000  # ~5 seconds of audio at 16kHz
            overlap_size = 32000  # 1 second overlap to avoid cutting words
            
            for audio_chunk in audio_generator:
                if audio_chunk is None:
                    break
                
                audio_buffer.extend(audio_chunk)
                
                # Process when we have enough audio
                if len(audio_buffer) >= chunk_size:
                    # Extract chunk to process
                    chunk_to_process = bytes(audio_buffer[:chunk_size])
                    # Keep overlap for next chunk to avoid cutting words
                    audio_buffer = audio_buffer[chunk_size - overlap_size:]
                    
                    # Recognize this chunk
                    transcript = self.recognize_audio(chunk_to_process, language)
                    
                    if transcript:
                        yield {
                            'text': transcript,
                            'is_final': True,
                            'confidence': 0.9,
                            'language': language_code
                        }
            
            # Process remaining audio (at least 1 second worth)
            if len(audio_buffer) >= 32000:  # At least 1 second
                transcript = self.recognize_audio(bytes(audio_buffer), language)
                if transcript:
                    yield {
                        'text': transcript,
                        'is_final': True,
                        'confidence': 0.9,
                        'language': language_code
                    }
                    
        except Exception as e:
            print(f"❌ STT Error: {e}")
            import traceback
            traceback.print_exc()
    
    def recognize_sync(self, audio_content, language='english'):
        """
        Synchronous recognition for audio files
        
        Args:
            audio_content: Audio bytes
            language: Language for recognition
            
        Returns:
            Transcription text
        """
        try:
            client = speech_v2.SpeechClient()
            
            language_code = self.get_language_code(language)
            
            config = cloud_speech.RecognitionConfig(
                auto_decoding_config=cloud_speech.AutoDetectDecodingConfig(),
                language_codes=[language_code],
                model="chirp_3",
                features=cloud_speech.RecognitionFeatures(
                    enable_automatic_punctuation=True,
                ),
            )
            
            request = cloud_speech.RecognizeRequest(
                recognizer=f"projects/{self.project_id}/locations/global/recognizers/_",
                config=config,
                content=audio_content,
            )
            
            response = client.recognize(request=request)
            
            # Combine all transcripts
            transcripts = []
            for result in response.results:
                if result.alternatives:
                    transcripts.append(result.alternatives[0].transcript)
            
            return ' '.join(transcripts)
            
        except Exception as e:
            print(f"❌ Sync STT Error: {e}")
            import traceback
            traceback.print_exc()
            return ""


