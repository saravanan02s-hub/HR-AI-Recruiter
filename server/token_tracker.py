"""
Token Usage Tracker for Gemini API
Logs and tracks token usage across all API calls
"""

import json
import os
from datetime import datetime
from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)


class TokenTracker:
    def __init__(self, log_file: str = "data/token_usage.jsonl"):
        self.log_file = log_file
        self.session_stats = {
            'input_tokens': 0,
            'output_tokens': 0,
            'total_tokens': 0,
            'api_calls': 0,
            'tts_characters': 0,
            'tts_requests': 0,
            'session_start': datetime.now().isoformat()
        }
        
        # Ensure log directory exists
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        
        # Initialize log file if it doesn't exist
        if not os.path.exists(log_file):
            with open(log_file, 'w') as f:
                pass
    
    def log_usage(self, 
                  operation: str,
                  input_tokens: int,
                  output_tokens: int,
                  model: str = "gemini-2.5-flash",
                  metadata: Optional[Dict] = None):
        """
        Log token usage for a single API call
        
        Args:
            operation: Name of the operation (e.g., "ats_matching", "question_generation")
            input_tokens: Number of input tokens used
            output_tokens: Number of output tokens used
            model: Model name used
            metadata: Additional metadata (interview_id, candidate_id, etc.)
        """
        total_tokens = input_tokens + output_tokens
        
        # Update session stats
        self.session_stats['input_tokens'] += input_tokens
        self.session_stats['output_tokens'] += output_tokens
        self.session_stats['total_tokens'] += total_tokens
        self.session_stats['api_calls'] += 1
        
        # Calculate cost (Gemini 2.5 Flash pricing)
        input_cost = (input_tokens / 1_000_000) * 0.30
        output_cost = (output_tokens / 1_000_000) * 2.50
        total_cost = input_cost + output_cost
        
        # Create log entry
        log_entry = {
            'timestamp': datetime.now().isoformat(),
            'operation': operation,
            'model': model,
            'tokens': {
                'input': input_tokens,
                'output': output_tokens,
                'total': total_tokens
            },
            'cost': {
                'input': round(input_cost, 6),
                'output': round(output_cost, 6),
                'total': round(total_cost, 6)
            },
            'metadata': metadata or {}
        }
        
        # Write to log file (JSONL format)
        try:
            with open(self.log_file, 'a') as f:
                f.write(json.dumps(log_entry) + '\n')
        except Exception as e:
            logger.error(f"Failed to write token usage log: {e}")
        
        # Console log
        logger.info(
            f"🔢 Token Usage | {operation} | "
            f"In: {input_tokens} | Out: {output_tokens} | Total: {total_tokens} | "
            f"Cost: ${total_cost:.6f}"
        )
        
        return log_entry
    
    def log_tts_usage(self,
                      operation: str,
                      character_count: int,
                      language: str = "en-US",
                      voice_type: str = "Chirp3-HD",
                      metadata: Optional[Dict] = None):
        """
        Log TTS (Text-to-Speech) usage
        
        Args:
            operation: Name of the operation (e.g., "greeting_tts", "question_tts")
            character_count: Number of characters synthesized
            language: Language code used
            voice_type: Voice type (Standard, WaveNet, Neural2, Chirp3-HD)
            metadata: Additional metadata
        """
        # Update session stats
        self.session_stats['tts_characters'] += character_count
        self.session_stats['tts_requests'] += 1
        
        # Calculate cost based on voice type
        # Chirp 3 HD pricing: $0.00003 per character ($30 per 1M characters)
        # Standard: $0.000004, WaveNet: $0.000016, Neural2: $0.000016
        cost_per_char = {
            'Standard': 0.000004,
            'WaveNet': 0.000016,
            'Neural2': 0.000016,
            'Chirp3-HD': 0.00003
        }
        
        char_cost = cost_per_char.get(voice_type, 0.00003)
        total_cost = character_count * char_cost
        
        # Create log entry
        log_entry = {
            'timestamp': datetime.now().isoformat(),
            'operation': operation,
            'service': 'google_tts',
            'voice_type': voice_type,
            'language': language,
            'characters': character_count,
            'cost': round(total_cost, 6),
            'metadata': metadata or {}
        }
        
        # Write to log file
        try:
            with open(self.log_file, 'a') as f:
                f.write(json.dumps(log_entry) + '\n')
        except Exception as e:
            logger.error(f"Failed to write TTS usage log: {e}")
        
        # Console log
        logger.info(
            f"🔊 TTS Usage | {operation} | "
            f"Chars: {character_count} | Lang: {language} | "
            f"Cost: ${total_cost:.6f}"
        )
        
        return log_entry
    
    def get_session_stats(self) -> Dict:
        """Get current session statistics"""
        input_cost = (self.session_stats['input_tokens'] / 1_000_000) * 0.30
        output_cost = (self.session_stats['output_tokens'] / 1_000_000) * 2.50
        tts_cost = (self.session_stats['tts_characters'] * 0.00003)  # Chirp3-HD pricing
        
        return {
            **self.session_stats,
            'cost': {
                'input': round(input_cost, 6),
                'output': round(output_cost, 6),
                'tts': round(tts_cost, 6),
                'total': round(input_cost + output_cost + tts_cost, 6)
            }
        }
    
    def get_usage_by_operation(self, operation: Optional[str] = None) -> Dict:
        """
        Get aggregated usage statistics by operation
        
        Args:
            operation: Filter by specific operation, or None for all operations
        """
        stats = {}
        
        try:
            with open(self.log_file, 'r') as f:
                for line in f:
                    if not line.strip():
                        continue
                    
                    entry = json.loads(line)
                    op = entry['operation']
                    
                    # Filter if operation specified
                    if operation and op != operation:
                        continue
                    
                    if op not in stats:
                        stats[op] = {
                            'calls': 0,
                            'input_tokens': 0,
                            'output_tokens': 0,
                            'total_tokens': 0,
                            'total_cost': 0.0
                        }
                    
                    stats[op]['calls'] += 1
                    
                    # Handle both Gemini API logs (with tokens) and TTS logs (with characters)
                    if 'tokens' in entry:
                        stats[op]['input_tokens'] += entry['tokens']['input']
                        stats[op]['output_tokens'] += entry['tokens']['output']
                        stats[op]['total_tokens'] += entry['tokens']['total']
                    elif 'characters' in entry:
                        # For TTS, we don't have input/output tokens, just characters
                        # Store characters in total_tokens for display purposes
                        stats[op]['total_tokens'] += entry['characters']
                    
                    # Cost is always present
                    if isinstance(entry['cost'], dict):
                        stats[op]['total_cost'] += entry['cost'].get('total', entry['cost'])
                    else:
                        stats[op]['total_cost'] += entry['cost']
        
        except FileNotFoundError:
            pass
        except Exception as e:
            logger.error(f"Error reading token usage log: {e}")
        
        return stats
    
    def get_usage_by_interview(self, interview_id: int) -> Dict:
        """Get token usage for a specific interview"""
        total_input = 0
        total_output = 0
        operations = []
        
        try:
            with open(self.log_file, 'r') as f:
                for line in f:
                    if not line.strip():
                        continue
                    
                    entry = json.loads(line)
                    
                    # Check if this entry is for the specified interview
                    if entry.get('metadata', {}).get('interview_id') == interview_id:
                        # Handle both Gemini API logs (with tokens) and TTS logs (with characters)
                        if 'tokens' in entry:
                            total_input += entry['tokens']['input']
                            total_output += entry['tokens']['output']
                            operations.append({
                                'operation': entry['operation'],
                                'timestamp': entry['timestamp'],
                                'tokens': entry['tokens'],
                                'cost': entry['cost']
                            })
                        elif 'characters' in entry:
                            # TTS log entry
                            operations.append({
                                'operation': entry['operation'],
                                'timestamp': entry['timestamp'],
                                'characters': entry['characters'],
                                'cost': entry['cost']
                            })
        
        except FileNotFoundError:
            pass
        except Exception as e:
            logger.error(f"Error reading token usage log: {e}")
        
        total_tokens = total_input + total_output
        input_cost = (total_input / 1_000_000) * 0.30
        output_cost = (total_output / 1_000_000) * 2.50
        
        return {
            'interview_id': interview_id,
            'total_input_tokens': total_input,
            'total_output_tokens': total_output,
            'total_tokens': total_tokens,
            'total_cost': round(input_cost + output_cost, 6),
            'operations': operations
        }
    
    def get_recent_logs(self, limit: int = 50) -> list:
        """Get recent token usage logs"""
        logs = []
        
        try:
            with open(self.log_file, 'r') as f:
                lines = f.readlines()
                
            # Get last N lines
            for line in lines[-limit:]:
                if line.strip():
                    logs.append(json.loads(line))
        
        except FileNotFoundError:
            pass
        except Exception as e:
            logger.error(f"Error reading token usage log: {e}")
        
        return logs
    
    def reset_session_stats(self):
        """Reset session statistics"""
        self.session_stats = {
            'input_tokens': 0,
            'output_tokens': 0,
            'total_tokens': 0,
            'api_calls': 0,
            'tts_characters': 0,
            'tts_requests': 0,
            'session_start': datetime.now().isoformat()
        }


# Global tracker instance
_tracker = None

def get_tracker() -> TokenTracker:
    """Get or create global token tracker instance"""
    global _tracker
    if _tracker is None:
        _tracker = TokenTracker()
    return _tracker
