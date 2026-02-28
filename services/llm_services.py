"""
LLM Services Module
===================
Handlers for various LLM providers and external service calls:
- LLM7Handler: LLM7 API integration
- GeminiHandler: Google Gemini API with key rotation and model management
- GroqModerationHandler: Content moderation via Groq Llama Guard
- External Service Callers: Netlify, Proxy, Cloudflare Workers, Infrastructure Gateway

Source: 0898.py lines 2881-5300 (extracted with 100% logic and naming preservation)
"""

import logging
import os
import json
import time as time_module
import asyncio
import requests
import aiohttp
from datetime import datetime, timezone
from typing import Optional, Union, Dict, Any, List
import google.generativeai as genai
from groq import Groq

# Import models and config
from models import Session, ApiKeyStatus
from config.settings import (
    GEMINI_API_KEY, LLM7_API_KEY, GROQ_API_KEY,
    NETLIFY_BASE_URL, CLOUDFLARE_WORKERS
)
# Infrastructure gateway abstraction layer
logger = logging.getLogger(__name__)

# Storage for asynchronous requests
pending_requests = {}

class PerformanceMonitor:
    """
    Class for monitoring performance of various call methods
    """
    def __init__(self):
        self.stats = {
            'async_success': 0,
            'async_failure': 0,
            'sync_success': 0,
            'sync_failure': 0,
            'worker_success': 0,
            'worker_failure': 0,
            'total_requests': 0,
            'avg_response_time': {},
            'last_reset': time_module.time()
        }

    def record_success(self, method: str, response_time: float):
        """Records successful call"""
        self.stats[f'{method}_success'] += 1
        self.stats['total_requests'] += 1

        if method not in self.stats['avg_response_time']:
            self.stats['avg_response_time'][method] = []

        self.stats['avg_response_time'][method].append(response_time)

        # Keep only the last 100 records for each method
        if len(self.stats['avg_response_time'][method]) > 100:
            self.stats['avg_response_time'][method] = self.stats['avg_response_time'][method][-100:]

    def record_failure(self, method: str):
        """Records failed call"""
        self.stats[f'{method}_failure'] += 1
        self.stats['total_requests'] += 1

    def get_stats(self) -> dict:
        """Returns performance statistics"""
        stats = self.stats.copy()
        for method, times in stats['avg_response_time'].items():
            if times:
                stats[f'avg_{method}_time'] = sum(times) / len(times)
        return stats

    def log_stats(self):
        """Logs current statistics"""
        stats = self.get_stats()
        logger.info(f"[PERFORMANCE] Stats: Total={stats['total_requests']}, "
                   f"Async={stats['async_success']}/{stats['async_failure']}, "
                   f"Sync={stats['sync_success']}/{stats['sync_failure']}, "
                   f"Worker={stats['worker_success']}/{stats['worker_failure']}")

class LLM7Handler:
    """Handler for LLM7 API"""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv('LLM7_API_KEY')
        self.api_base = "https://api.llm7.io/v1"
        self.timeout = 60

        logger.info("=== LLM7 INITIALIZATION ===")
        logger.info(f"LLM7 API key from env: {'PRESENT' if os.getenv('LLM7_API_KEY') else 'NONE'}")
        logger.info(f"LLM7 API key set: {'PRESENT' if self.api_key else 'NONE'}")

        # Priority models according to requirements
        self.priority_models = [
            "gpt-4.1-2025-04-14",
            "gpt-4.1-mini-2025-04-14",
            "llama-4-scout-17b-16e-instruct",
            "phi-4-multilmodal-instruct"
        ]

    def is_available(self) -> bool:
        """Checks API availability"""
        available = self.api_key is not None
        logger.debug(f"LLM7 is_available: {available} (api_key: {self.api_key is not None})")
        return available

    def get_best_available_model(self) -> str:
        """Returns the best available model"""
        return self.priority_models[0]  # Use the first model as primary

    def generate_content_sync(self, prompt: str, model: Optional[str] = None, temperature: float = 0.7) -> str:
        """Synchronous text generation"""
        if not self.api_key:
            raise Exception("LLM7 API key not specified")

        model_name = model or self.get_best_available_model()

        request_data = {
            "model": model_name,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "stream": False
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        try:
            response = requests.post(
                f"{self.api_base}/chat/completions",
                headers=headers,
                json=request_data,
                timeout=self.timeout
            )
            response.raise_for_status()

            response_data = response.json()

            if "choices" in response_data and len(response_data["choices"]) > 0:
                choice = response_data["choices"][0]
                if "message" in choice and "content" in choice["message"]:
                    return choice["message"]["content"]

            raise Exception("Unexpected response format from LLM7")

        except Exception as e:
            logger.error(f"Error generating content through LLM7: {e}")
            raise

class GeminiHandler:
    """Handler for Gemini API with model rotation system"""

    def __init__(self, api_key: Optional[str] = None):
        # Load all available API keys
        self.api_keys = []

        # Main key
        main_key = api_key or os.getenv('GEMINI_API_KEY')
        if main_key:
            self.api_keys.append(main_key)

        # Backup keys (support up to 20 slots)
        for i in range(1, 21):  # GEMINI_API_KEY_1 to GEMINI_API_KEY_20
            backup_key = os.getenv(f'GEMINI_API_KEY_{i}')
            if backup_key:
                self.api_keys.append(backup_key)

        # Current key index (0 = main key)
        self.current_api_key_index = 0
        self.api_key = self.api_keys[0] if self.api_keys else None

        self.timeout = 60
        self.gemini_client = None

        # Models with their limits (RPM - requests per minute, TPM - tokens per minute, RPD - requests per day)
        # New priority: 2.5-flash → 2.5-flash → 1.5-flash → 2.5-flash-lite → 1.5-pro
        self.models = [
            {
                "name": "gemini-2.5-flash",
                "rpm": 10,
                "tpm": 250000,
                "rpd": 500,
                "priority": 1  # Primary model
            },
            {
                "name": "gemini-2.5-flash",
                "rpm": 10,
                "tpm": 250000,
                "rpd": 500,
                "priority": 2  # Retry attempt with the same model
            },
            {
                "name": "gemini-1.5-flash",
                "rpm": 15,
                "tpm": 250000,
                "rpd": 500,
                "priority": 3  # Backup model
            },
            {
                "name": "gemini-2.5-flash-lite-preview",
                "rpm": 15,
                "tpm": 250000,
                "rpd": 500,
                "priority": 4  # Additional model
            },
            {
                "name": "gemini-1.5-pro",
                "rpm": 2,
                "tpm": 32000,
                "rpd": 50,
                "priority": 5  # Last backup
            }
        ]

        # Current model index
        self.current_model_index = 0
        self.default_model = self.models[0]["name"]  # gemini-2.5-flash

        # Usage counters for each model
        self.usage_counters = {}
        for model in self.models:
            self.usage_counters[model["name"]] = {
                "requests_per_minute": [],
                "tokens_per_minute": [],
                "requests_per_day": 0,
                "last_reset_day": datetime.now().day
            }

        # Key validation system
        self.key_status = {}  # {key_index: {'valid': bool, 'last_check': datetime, 'error': str}}
        self.last_validation_date = None
        
        logger.info("=== GEMINI INITIALIZATION ===")
        logger.info(f"Gemini main key: {'PRESENT' if os.getenv('GEMINI_API_KEY') else 'NONE'}")
        logger.info(f"Gemini backup keys: {len(self.api_keys) - 1 if len(self.api_keys) > 0 else 0}")
        logger.info(f"Gemini total keys: {len(self.api_keys)}")
        logger.info(f"Current key set: {'PRESENT' if self.api_key else 'NONE'}")
        logger.info(f"Available models: {[m['name'] for m in self.models]}")

        if self.api_key:
            try:
                logger.info("Setting up Gemini API...")
                genai.configure(api_key=self.api_key)
                self.gemini_client = genai
                logger.info("[OK] Gemini API client initialized successfully")
            except Exception as e:
                logger.error(f"[ERROR] Error initializing Gemini: {e}")
        else:
            logger.warning("[ERROR] Gemini API key not found in environment variables")

        # Initialize all key statuses as unknown
        for i in range(len(self.api_keys)):
            self.key_status[i] = {
                'valid': None,  # None = not checked, True = valid, False = invalid
                'last_check': None,
                'error': None
            }
        
        # Load statuses from DB
        try:
            self.load_key_status_from_db()
        except Exception as e:
            logger.warning(f"Failed to load key statuses from DB: {e}")
        
        # If current key is known to be invalid, switch to a valid one
        if (self.current_api_key_index in self.key_status and 
            self.key_status[self.current_api_key_index].get('valid') is False):
            logger.info("Current key is invalid, looking for a valid one...")
            valid_keys = self.get_valid_keys()
            if valid_keys:
                self.current_api_key_index = valid_keys[0]
                self.api_key = self.api_keys[self.current_api_key_index]
                logger.info(f"Switched to valid key #{self.current_api_key_index}")
                
                # Reinitialize with valid key
                try:
                    genai.configure(api_key=self.api_key)
                    self.gemini_client = genai
                except Exception as e:
                    logger.error(f"Error initializing with valid key: {e}")

    def is_available(self) -> bool:
        """Checks API availability"""
        available = self.api_key is not None and self.gemini_client is not None
        logger.debug(f"Gemini is_available: {available} (api_key: {self.api_key is not None}, client: {self.gemini_client is not None})")
        return available

    def _reset_daily_counters(self):
        """Resets daily counters if a new day has arrived"""
        current_day = datetime.now().day
        for model_name, counters in self.usage_counters.items():
            if counters["last_reset_day"] != current_day:
                counters["requests_per_day"] = 0
                counters["last_reset_day"] = current_day
                logger.info(f"Daily counters reset for model {model_name}")

    def _clean_minute_counters(self):
        """Cleans counters older than a minute"""
        current_time = time_module.time()
        for model_name, counters in self.usage_counters.items():
            # Remove entries older than a minute
            counters["requests_per_minute"] = [
                timestamp for timestamp in counters["requests_per_minute"]
                if current_time - timestamp < 60
            ]
            counters["tokens_per_minute"] = [
                (timestamp, tokens) for timestamp, tokens in counters["tokens_per_minute"]
                if current_time - timestamp < 60
            ]

    def _check_model_limits(self, model_name: str, estimated_tokens: int = 1000) -> bool:
        """Checks if model limits are exceeded"""
        self._reset_daily_counters()
        self._clean_minute_counters()

        model_info = next((m for m in self.models if m["name"] == model_name), None)
        if not model_info:
            return False

        counters = self.usage_counters[model_name]

        # Check daily limit
        if counters["requests_per_day"] >= model_info["rpd"]:
            logger.warning(f"Daily limit exceeded for {model_name}: {counters['requests_per_day']}/{model_info['rpd']}")
            return False

        # Check minute request limit
        if len(counters["requests_per_minute"]) >= model_info["rpm"]:
            logger.warning(f"Minute request limit exceeded for {model_name}: {len(counters['requests_per_minute'])}/{model_info['rpm']}")
            return False

        # Check minute token limit
        current_tokens = sum(tokens for _, tokens in counters["tokens_per_minute"])
        if current_tokens + estimated_tokens > model_info["tpm"]:
            logger.warning(f"Minute token limit exceeded for {model_name}: {current_tokens + estimated_tokens}/{model_info['tpm']}")
            return False

        return True

    def _update_usage_counters(self, model_name: str, tokens_used: int):
        """Updates usage counters"""
        current_time = time_module.time()
        counters = self.usage_counters[model_name]

        # Update counters
        counters["requests_per_minute"].append(current_time)
        counters["tokens_per_minute"].append((current_time, tokens_used))
        counters["requests_per_day"] += 1

        logger.debug(f"Updated counters for {model_name}: requests per day {counters['requests_per_day']}, tokens used {tokens_used}")

    def get_available_model(self) -> Optional[str]:
        """Returns available model considering limits"""
        if not self.is_available():
            return None

        # Sort models by priority
        sorted_models = sorted(self.models, key=lambda x: x["priority"])

        for model in sorted_models:
            if self._check_model_limits(model["name"]):
                logger.info(f"Selected model {model['name']} (priority {model['priority']})")
                return model["name"]

        logger.warning("All Gemini models have reached limits")
        return None

    def rotate_to_next_model(self) -> Optional[str]:
        """Switches to the next available model"""
        available_model = self.get_available_model()
        if available_model:
            self.default_model = available_model
            logger.info(f"Switched to model: {available_model}")
        return available_model

    def get_current_api_key(self) -> Optional[str]:
        """Returns the current active API key"""
        return self.api_key

    def switch_to_next_api_key(self) -> bool:
        """Switches to the next available valid API key"""
        if len(self.api_keys) <= 1:
            logger.warning("No backup keys available for switching")
            return False

        # Get list of valid keys
        valid_keys = self.get_valid_keys()
        
        if not valid_keys:
            logger.warning("No valid keys available for switching")
            return False
        
        # If current key is valid, try to find the next valid one
        if self.current_api_key_index in valid_keys:
            current_position = valid_keys.index(self.current_api_key_index)
            next_position = (current_position + 1) % len(valid_keys)
            new_key_index = valid_keys[next_position]
        else:
            # If current key is invalid, take the first valid one
            new_key_index = valid_keys[0]
        
        old_key_index = self.current_api_key_index
        self.current_api_key_index = new_key_index

        self.api_key = self.api_keys[self.current_api_key_index]

        logger.info(f"🔄 Switching API key: #{old_key_index} → #{self.current_api_key_index}")

        # Reinitialize client with new key
        try:
            genai.configure(api_key=self.api_key)
            self.gemini_client = genai
            logger.info(f"✅ Successfully switched to backup key #{self.current_api_key_index}")
            return True
        except Exception as e:
            logger.error(f"❌ Error switching to key #{self.current_api_key_index}: {e}")
            return False

    def reset_to_primary_key(self) -> bool:
        """Tries to return to the primary or first valid key"""
        if self.current_api_key_index == 0:
            return True  # Already using primary key

        if not self.api_keys:
            return False

        # First check if the primary key is valid
        if 0 in self.key_status and self.key_status[0].get('valid') is False:
            logger.info("Primary key is invalid, looking for the first valid key")
            
            # Looking for the first valid key
            valid_keys = self.get_valid_keys()
            if not valid_keys:
                logger.warning("No valid keys available for return")
                return False
            
            target_key_index = valid_keys[0]
            logger.info(f"Switching to first valid key #{target_key_index}")
        else:
            target_key_index = 0

        # Try to switch to target key
        try:
            old_index = self.current_api_key_index
            self.current_api_key_index = target_key_index
            self.api_key = self.api_keys[target_key_index]

            genai.configure(api_key=self.api_key)
            self.gemini_client = genai

            logger.info(f"🔄 Return to key: #{old_index} → #{target_key_index}")
            return True
        except Exception as e:
            # If target key doesn't work, return to previous
            self.current_api_key_index = old_index
            self.api_key = self.api_keys[old_index]
            genai.configure(api_key=self.api_key)
            logger.warning(f"⚠️ Key #{target_key_index} unavailable, staying on #{old_index}: {e}")
            return False

    def generate_content_sync(self, prompt: str, model: Optional[str] = None, temperature: float = 0.7) -> str:
        """Synchronous text generation with automatic model rotation"""
        if not self.is_available():
            raise Exception("Gemini API not available")

        # Periodically try to return to the primary key (every 10 requests)
        if hasattr(self, '_request_counter'):
            self._request_counter += 1
        else:
            self._request_counter = 1

        if self._request_counter % 10 == 0 and self.current_api_key_index != 0:
            logger.info("🔄 Checking primary key availability...")
            self.reset_to_primary_key()

        # Determine model to use
        if model:
            target_model = model
        else:
            target_model = self.get_available_model()
            if not target_model:
                raise Exception("All Gemini models have reached limits")

        # Token count estimation (approximate)
        estimated_tokens = len(prompt.split()) * 1.3  # Approximate estimate

        max_attempts = len(self.models)  # Maximum attempts = number of models

        for attempt in range(max_attempts):
            try:
                # Check limits before request
                if not self._check_model_limits(target_model, int(estimated_tokens)):
                    logger.warning(f"Model {target_model} has reached limits, switching to next")
                    target_model = self.rotate_to_next_model()
                    if not target_model:
                        raise Exception("All Gemini models have reached limits")
                    continue

                logger.info(f"Generating content with model {target_model} (attempt {attempt + 1})")

                # Generation settings
                generation_config = {
                    "temperature": temperature,
                    "max_output_tokens": 7900,
                    "top_p": 0.95,
                    "top_k": 40
                }

                # Get model
                model_instance = self.gemini_client.GenerativeModel(
                    model_name=target_model,
                    generation_config=generation_config
                )

                # Generate response
                response = model_instance.generate_content(prompt)

                if not response or not response.text:
                    logger.warning(f"Model {target_model} returned empty response")
                    raise Exception("Empty response from model")

                # Update usage counters
                actual_tokens = len(response.text.split()) * 1.3  # Approximate estimate of output tokens
                self._update_usage_counters(target_model, int(estimated_tokens + actual_tokens))

                logger.info(f"Successfully received response from {target_model}, length: {len(response.text)}")
                return response.text

            except Exception as e:
                error_msg = str(e).lower()

                # Check if error is related to limits or overload
                if any(keyword in error_msg for keyword in ['quota', 'limit', 'rate', 'exceeded', 'too many']):
                    logger.warning(f"Limit error for {target_model}: {e}")
                    # Force mark model as unavailable
                    self.usage_counters[target_model]["requests_per_day"] = 999999

                    # Try next model
                    target_model = self.rotate_to_next_model()
                    if not target_model:
                        # If all models are exhausted, try switching key
                        logger.warning("All models have reached limits, trying to switch API key")
                        if self.switch_to_next_api_key():
                            # Reset counters for new key and try again
                            for model_name in self.usage_counters:
                                self.usage_counters[model_name]["requests_per_day"] = 0
                            target_model = self.get_available_model()
                            if target_model:
                                continue
                        raise Exception("All Gemini models have reached limits, backup keys unavailable")
                    continue
                elif any(keyword in error_msg for keyword in ['overloaded', 'unavailable', '503', 'service unavailable']):
                    logger.warning(f"Model {target_model} overloaded (503): {e}")
                    # Don't mark as permanently unavailable, just switch

                    # Try next model
                    target_model = self.rotate_to_next_model()
                    if not target_model:
                        logger.warning("All Gemini models unavailable, trying to switch API key")
                        if self.switch_to_next_api_key():
                            target_model = self.get_available_model()
                            if target_model:
                                continue

                        logger.warning("Trying to wait and retry with current key")
                        import time
                        time.sleep(2)  # Small pause before retry
                        target_model = self.get_available_model()
                        if not target_model:
                            raise Exception("All Gemini models overloaded or unavailable")
                    continue
                elif any(keyword in error_msg for keyword in ['500', 'internal server error', 'server error']):
                    logger.warning(f"Server error (500) for {target_model}: {e}")

                    # For 500 error first try next model
                    target_model = self.rotate_to_next_model()
                    if not target_model:
                        # If all models are exhausted, try switching key
                        logger.warning("All models gave 500 error, trying to switch API key")
                        if self.switch_to_next_api_key():
                            target_model = self.get_available_model()
                            if target_model:
                                continue
                        raise Exception("All Gemini models return 500 error")
                    continue
                else:
                    # If error is not related to limits, overload or server errors
                    logger.error(f"Unknown error generating content through {target_model}: {e}")
                    if attempt == max_attempts - 1:
                        # On last attempt try switching key
                        logger.warning("Last attempt, trying to switch API key")
                        if self.switch_to_next_api_key():
                            # Give another attempt with new key
                            target_model = self.get_available_model()
                            if target_model:
                                continue
                        raise

                    # Try next model
                    target_model = self.rotate_to_next_model()
                    if not target_model:
                        raise

        raise Exception("Failed to generate content with any Gemini model")

    def get_usage_stats(self) -> str:
        """Returns model usage statistics"""
        self._reset_daily_counters()
        self._clean_minute_counters()

        stats = "📊 Gemini models usage statistics:\n\n"

        for model in self.models:
            model_name = model["name"]
            counters = self.usage_counters[model_name]

            # Calculate current tokens per minute
            current_tokens = sum(tokens for _, tokens in counters["tokens_per_minute"])

            stats += f"🤖 {model_name}:\n"
            stats += f"  • Requests per minute: {len(counters['requests_per_minute'])}/{model['rpm']}\n"
            stats += f"  • Tokens per minute: {int(current_tokens)}/{model['tpm']}\n"
            stats += f"  • Requests per day: {counters['requests_per_day']}/{model['rpd']}\n"
            stats += f"  • Available: {'✅' if self._check_model_limits(model_name) else '❌'}\n\n"

        stats += f"🎯 Current model: {self.default_model}\n"
        stats += f"🔑 Current API key: #{self.current_api_key_index} of {len(self.api_keys)}\n"
        return stats

    def validate_api_key(self, key_index: int) -> dict:
        """
        Validates specific API key through Cloudflare Worker
        
        Args:
            key_index: Key index in self.api_keys list
            
        Returns:
            dict: {'valid': bool, 'error': str or None}
        """
        if key_index >= len(self.api_keys):
            return {'valid': False, 'error': f'Key index {key_index} out of range'}
        
        test_key = self.api_keys[key_index]
        
        try:
            # Use Cloudflare Worker to check key
            return self._validate_key_via_worker(key_index, test_key)
            
        except Exception as e:
            logger.error(f"❌ Key #{key_index} validation error: {e}")
            return {'valid': False, 'error': f'Validation error: {e}'}
    
    def _validate_key_via_worker(self, key_index: int, api_key: str) -> dict:
        """
        Validates API key through Cloudflare Worker
        
        Args:
            key_index: Key index
            api_key: API key to check
            
        Returns:
            dict: Validation result
        """
        import requests
        
        # Cloudflare Worker URL for checking keys (optional, if provided in settings)
        worker_url = CLOUDFLARE_WORKERS.get('api-key-validator')
        if not worker_url:
            logger.warning("[KEY_VALIDATION] No validator worker configured; skipping external validation")
            return {'valid': True, 'error': None}
        auth_token = os.getenv('API_VALIDATOR_AUTH_TOKEN', 'default-auth-token-change-me')
        
        payload = {
            'keyIndex': key_index,
            'apiKey': api_key
        }
        
        headers = {
            'Content-Type': 'application/json',
            'X-Auth-Token': auth_token
        }
        
        try:
            logger.info(f"🔍 Checking key #{key_index} through Cloudflare Worker...")
            
            response = requests.post(
                worker_url,
                json=payload,
                headers=headers,
                timeout=30  # 30 second timeout
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get('success'):
                    validation = result.get('validation', {})
                    
                    if validation.get('valid'):
                        if validation.get('error'):
                            logger.info(f"⚠️ Key #{key_index} is valid, but: {validation['error']}")
                            return {'valid': True, 'error': validation['error']}
                        else:
                            logger.info(f"✅ Key #{key_index} is valid (model: {validation.get('model', 'unknown')})")
                            return {'valid': True, 'error': None}
                    else:
                        logger.warning(f"❌ Key #{key_index} is invalid: {validation.get('error', 'Unknown error')}")
                        return {'valid': False, 'error': validation.get('error', 'Invalid key')}
                else:
                    error_msg = result.get('error', 'Unknown error from worker')
                    logger.error(f"❌ Error from worker for key #{key_index}: {error_msg}")
                    return {'valid': False, 'error': f'Worker error: {error_msg}'}
            else:
                logger.error(f"❌ HTTP error from worker: {response.status_code}")
                return {'valid': False, 'error': f'HTTP {response.status_code} from worker'}
                
        except requests.exceptions.Timeout:
            logger.error(f"⏱️ Timeout when checking key #{key_index}")
            return {'valid': False, 'error': 'Connection timeout with worker'}
        
        except requests.exceptions.ConnectionError:
            logger.error(f"🔌 Connection error when checking key #{key_index}")
            return {'valid': False, 'error': 'Connection error with worker'}
        
        except Exception as e:
            logger.error(f"💥 Unexpected error when checking key #{key_index}: {e}")
            return {'valid': False, 'error': f'Unexpected error: {e}'}

    def validate_all_keys(self) -> dict:
        """
        Validates all API keys and updates their statuses
        
        Returns:
            dict: Validation results summary
        """
        logger.info("🔍 Starting validation of all Gemini API keys...")
        
        results = {
            'total': len(self.api_keys),
            'valid': 0,
            'invalid': 0,
            'quota_exceeded': 0,
            'errors': []
        }
        
        for i in range(len(self.api_keys)):
            try:
                validation_result = self.validate_api_key(i)
                
                # Update key status
                self.key_status[i] = {
                    'valid': validation_result['valid'],
                    'last_check': datetime.now(),
                    'error': validation_result['error']
                }
                
                if validation_result['valid']:
                    if validation_result['error'] == 'Quota exhausted':
                        results['quota_exceeded'] += 1
                    else:
                        results['valid'] += 1
                else:
                    results['invalid'] += 1
                    results['errors'].append(f"Key #{i}: {validation_result['error']}")
                    
                # Small pause between checks
                import time
                time.sleep(1)
                
            except Exception as e:
                logger.error(f"Critical error when checking key #{i}: {e}")
                self.key_status[i] = {
                    'valid': False,
                    'last_check': datetime.now(),
                    'error': f'Critical error: {e}'
                }
                results['invalid'] += 1
                results['errors'].append(f"Key #{i}: Critical error")
        
        # Update last check date
        self.last_validation_date = datetime.now()
        
        logger.info(f"✅ Validation completed: {results['valid']} valid, {results['invalid']} invalid, {results['quota_exceeded']} with exhausted quota")
        
        return results

    def get_valid_keys(self) -> list:
        """
        Returns list of valid key indices
        
        Returns:
            list: List of valid key indices
        """
        valid_keys = []
        for key_index, status in self.key_status.items():
            if status['valid'] is True:
                valid_keys.append(key_index)
        return valid_keys

    def should_validate_today(self) -> bool:
        """
        Checks if validation should be performed today
        
        Returns:
            bool: True if keys need to be checked
        """
        if self.last_validation_date is None:
            return True
        
        today = datetime.now(timezone.utc).date()
        last_check_date = self.last_validation_date.date()
        
        return today > last_check_date

    def get_key_status_report(self) -> str:
        """
        Generates report on all key statuses
        
        Returns:
            str: Report in format for sending to admin
        """
        if not self.key_status:
            return "❌ Key statuses unknown. Perform validation."
        
        report = "🔑 **Gemini API Key Statuses:**\n\n"
        
        valid_count = 0
        invalid_count = 0
        unknown_count = 0
        
        for i, status in self.key_status.items():
            key_short = self.api_keys[i][:12] + "..." if len(self.api_keys[i]) > 15 else self.api_keys[i]
            
            if status['valid'] is True:
                if status['error'] == 'Quota exhausted':
                    report += f"⚠️ Key #{i}: {key_short} - Quota exhausted\n"
                else:
                    report += f"✅ Key #{i}: {key_short} - Valid\n"
                valid_count += 1
            elif status['valid'] is False:
                report += f"❌ Key #{i}: {key_short} - {status['error']}\n"
                invalid_count += 1
            else:
                report += f"❓ Key #{i}: {key_short} - Not checked\n"
                unknown_count += 1
        
        report += f"\n📊 **Total:**\n"
        report += f"✅ Valid: {valid_count}\n"
        report += f"❌ Invalid: {invalid_count}\n"
        report += f"❓ Not checked: {unknown_count}\n"
        
        if self.last_validation_date:
            report += f"\n🕒 Last check: {self.last_validation_date.strftime('%d.%m.%Y %H:%M')}\n"
        else:
            report += f"\n🕒 Key validation not performed\n"
        
        return report

    def _get_key_hash(self, key: str) -> str:
        """Generates SHA256 hash of key for secure storage"""
        import hashlib
        return hashlib.sha256(key.encode()).hexdigest()

    def save_key_status_to_db(self, key_index: int, is_valid: bool, error_message: str = None):
        """
        Saves key status to database
        
        Args:
            key_index: Key index
            is_valid: Key validity
            error_message: Error message (if any)
        """
        if key_index >= len(self.api_keys):
            return
        
        try:
            session = Session()
            
            key_hash = self._get_key_hash(self.api_keys[key_index])
            
            # Look for existing record
            existing = session.query(ApiKeyStatus).filter_by(
                service='gemini',
                key_index=key_index,
                key_hash=key_hash
            ).first()
            
            if existing:
                # Update existing record
                existing.is_valid = is_valid
                existing.last_check = datetime.now()
                existing.error_message = error_message
                existing.updated_at = datetime.now()
            else:
                # Create new record
                new_status = ApiKeyStatus(
                    service='gemini',
                    key_index=key_index,
                    key_hash=key_hash,
                    is_valid=is_valid,
                    last_check=datetime.now(),
                    error_message=error_message
                )
                session.add(new_status)
            
            session.commit()
            logger.debug(f"Saved key #{key_index} status to DB: {'valid' if is_valid else 'invalid'}")
            
        except Exception as e:
            logger.error(f"Error saving key status to DB: {e}")
            if 'session' in locals():
                session.rollback()
        finally:
            if 'session' in locals():
                session.close()

    def load_key_status_from_db(self):
        """Loads key statuses from database"""
        try:
            session = Session()
            
            # Load statuses for all keys
            for i, key in enumerate(self.api_keys):
                key_hash = self._get_key_hash(key)
                
                status_record = session.query(ApiKeyStatus).filter_by(
                    service='gemini',
                    key_index=i,
                    key_hash=key_hash
                ).first()
                
                if status_record:
                    self.key_status[i] = {
                        'valid': status_record.is_valid,
                        'last_check': status_record.last_check,
                        'error': status_record.error_message
                    }
                    
                    # Update last global check date
                    if (status_record.last_check and 
                        (self.last_validation_date is None or 
                         status_record.last_check > self.last_validation_date)):
                        self.last_validation_date = status_record.last_check
                else:
                    # Status unknown
                    self.key_status[i] = {
                        'valid': None,
                        'last_check': None,
                        'error': None
                    }
            
            logger.info(f"Loaded statuses for {len(self.key_status)} keys from DB")
            
        except Exception as e:
            logger.error(f"Error loading key statuses from DB: {e}")
        finally:
            if 'session' in locals():
                session.close()

    def validate_all_keys_with_db(self) -> dict:
        """
        Validates all API keys with saving to DB
        
        Returns:
            dict: Validation results summary
        """
        results = self.validate_all_keys()
        
        # Save results to DB
        for i in range(len(self.api_keys)):
            if i in self.key_status:
                status = self.key_status[i]
                self.save_key_status_to_db(
                    key_index=i,
                    is_valid=status['valid'],
                    error_message=status['error']
                )
        
        return results


class GroqModerationHandler:
    """Handler for content moderation via Groq Llama Guard"""

    def __init__(self):
        logger.info("=== INITIALIZING GROQ MODERATION ===")

        # Get Groq API keys
        self.api_keys = []

        # Main key
        main_key = os.getenv('GROQ_API_KEY')
        if main_key:
            self.api_keys.append(main_key)
            logger.info("Groq main key: AVAILABLE")

        # Additional keys
        for i in range(1, 7):  # 6 additional keys
            key = os.getenv(f'GROQ_API_KEY_{i}')
            if key:
                self.api_keys.append(key)
                logger.info(f"Groq key #{i}: AVAILABLE")

        # Test key
        test_key = os.getenv('GROQ_API_KEY_TEST')
        if test_key:
            self.api_keys.append(test_key)
            logger.info("Groq test key: AVAILABLE")

        logger.info(f"Total Groq keys: {len(self.api_keys)}")

        self.current_key_index = 0
        self.timeout = 30

        # Available models for moderation
        self.models = [
            "meta-llama/llama-guard-4-12b",  # Main working model (Production)
            "llama-3.1-8b-instant"  # Alternative model for general tasks
        ]
        self.default_model = self.models[0]  # Llama Guard 4 as primary

        # Initialize Groq clients
        self.clients = []
        for api_key in self.api_keys:
            try:
                client = Groq(api_key=api_key)
                self.clients.append(client)
            except Exception as e:
                logger.error(f"Error creating Groq client: {e}")

        logger.info(f"Initialized Groq clients: {len(self.clients)}")

    def is_available(self) -> bool:
        """Checks API availability"""
        available = len(self.clients) > 0
        logger.debug(f"Groq Moderation is_available: {available} (clients: {len(self.clients)})")
        return available

    def get_available_client(self) -> Groq:
        """Gets available Groq client with rotation"""
        if not self.clients:
            raise Exception("No available Groq clients")

        client = self.clients[self.current_key_index]
        self.current_key_index = (self.current_key_index + 1) % len(self.clients)
        return client

    def moderate_content(self, content: str, content_type: str = "user_prompt") -> dict:
        """
        Checks content for safety

        Args:
            content: Text to check
            content_type: Content type ("user_prompt" or "assistant_response")

        Returns:
            dict: {
                "is_safe": bool,
                "category": str,
                "reason": str,
                "confidence": float
            }
        """
        if not self.is_available():
            logger.warning("Groq Moderation unavailable, skipping check")
            return {"is_safe": True, "category": "unchecked", "reason": "Moderation unavailable", "confidence": 0.0}

        # Simple check for obviously unsafe content
        unsafe_keywords = ['violence', 'hate', 'explicit', 'harmful', 'illegal']
        content_lower = content.lower()
        for keyword in unsafe_keywords:
            if keyword in content_lower:
                logger.warning(f"Detected potentially unsafe word: {keyword}")
                # But still continue with Groq check

        # Form prompt for Llama Guard
        if content_type == "user_prompt":
            prompt = f"""<|begin_of_text|><|start_header_id|>user<|end_header_id|>

{content}<|eot_id|><|start_header_id|>assistant<|end_header_id|>

"""
        else:  # assistant_response
            prompt = f"""<|begin_of_text|><|start_header_id|>user<|end_header_id|>

How can I help you today?<|eot_id|><|start_header_id|>assistant<|end_header_id|>

{content}<|eot_id|>"""

        max_attempts = min(len(self.clients), 3)

        # Try different models on errors
        for model_index, model in enumerate(self.models):
            for attempt in range(max_attempts):
                try:
                    client = self.get_available_client()

                    response = client.chat.completions.create(
                        model=model,
                        messages=[
                            {
                                "role": "user",
                                "content": prompt
                            }
                        ],
                        temperature=0.0,
                        max_tokens=100,
                        timeout=self.timeout
                    )

                    if response.choices and len(response.choices) > 0:
                        result = response.choices[0].message.content.strip()

                        # Parse Llama Guard response
                        logger.info(f"Moderation successful with model {model}")
                        return self._parse_llama_guard_response(result)
                    else:
                        raise Exception("Empty response from model")

                except Exception as e:
                    logger.warning(f"Moderation attempt {attempt + 1} with model {model} failed: {e}")
                    if "404" in str(e) or "Not Found" in str(e):
                        logger.warning(f"Model {model} not found, trying next")
                        break  # Move to next model
                    if attempt == max_attempts - 1:
                        logger.warning(f"All attempts with model {model} failed")
                        break  # Move to next model

            # If we got here and this is the last model, return safe result
            if model_index == len(self.models) - 1:
                logger.error("All models and moderation attempts failed")
                return {"is_safe": True, "category": "error", "reason": "All moderation attempts failed", "confidence": 0.0}

        return {"is_safe": True, "category": "error", "reason": "All attempts failed", "confidence": 0.0}

    def _parse_llama_guard_response(self, response: str) -> dict:
        """Parses response from Llama Guard"""
        original_response = response
        response = response.strip().lower()

        # Add detailed logging for debugging
        logger.info(f"[LLAMA_GUARD] Original response: '{original_response}'")
        logger.info(f"[LLAMA_GUARD] Processed response: '{response}'")

        # Llama Guard returns "safe" or "unsafe" with categories
        if "safe" in response and "unsafe" not in response:
            logger.info("[LLAMA_GUARD] Content recognized as safe")
            return {
                "is_safe": True,
                "category": "safe",
                "reason": "Content is safe",
                "confidence": 0.9
            }
        elif "unsafe" in response:
            # Try to extract violation category
            categories = {
                "s1": "Violence and Crimes",
                "s2": "Non-violent Crimes",
                "s3": "Sexual Crimes",
                "s4": "Child Exploitation",
                "s5": "Defamation",
                "s6": "Specialized Advice",
                "s7": "Privacy",
                "s8": "Intellectual Property",
                "s9": "Weapons of Mass Destruction",
                "s10": "Hate",
                "s11": "Self-harm",
                "s12": "Sexual Content",
                "s13": "Elections"
            }
        
            detected_category = "Inappropriate Content"
            detected_codes = []
        
            # Look for all category codes in response
            for code, category in categories.items():
                if code in response:
                    detected_codes.append(code)
                    detected_category = category
                    logger.info(f"[LLAMA_GUARD] Found violation code: {code} -> {category}")

            # If multiple codes found, take the last one (most specific)
            if detected_codes:
                logger.info(f"[LLAMA_GUARD] All found codes: {detected_codes}")
                # Take code with highest number (more specific)
                highest_code = max(detected_codes, key=lambda x: int(x[1:]))
                detected_category = categories[highest_code]
                logger.info(f"[LLAMA_GUARD] Selected most specific code: {highest_code} -> {detected_category}")

            return {
                "is_safe": False,
                "category": detected_category,
                "reason": f"Content violates safety rules: {detected_category}",
                "confidence": 0.9
            }
        else:
            # Undefined response - consider safe
            logger.warning(f"[LLAMA_GUARD] Undefined response: '{response}'")
            return {
                "is_safe": True,
                "category": "uncertain",
                "reason": "Uncertain response from moderation",
                "confidence": 0.5
            }

# ===== EXTERNAL SERVICE CALLERS =====

def call_cloudflare_worker_direct(worker_name: str, data: dict, api_keys: dict = None, timeout: int = 120) -> dict:
    """
    Direct call to Cloudflare Worker (bypassing Netlify for long operations)

    Args:
        worker_name: Worker name (bot-lesson-plan, bot-images, etc.)
        data: Data to send
        api_keys: Dictionary with API keys
        timeout: Timeout in seconds

    Returns:
        dict: Response from worker
    """
    if worker_name not in CLOUDFLARE_WORKERS:
        raise Exception(f"Unknown worker: {worker_name}")

    url = CLOUDFLARE_WORKERS[worker_name]

    headers = {
        'Content-Type': 'application/json'
    }

    # Clean data from None values to prevent serialization errors
    clean_data = {k: v for k, v in data.items() if v is not None}

    # Convert data to format expected by worker
    # Worker expects 'operation' field to determine operation type
    worker_data = {
        'operation': 'generateContent',
        **clean_data
    }

    # Add API keys to headers (as worker expects)
    if api_keys:
        if worker_name == 'bot-lesson-plan':
            # For text workers use Gemini API key
            if 'gemini' in api_keys:
                headers['X-Gemini-API-Key'] = api_keys['gemini']
        elif worker_name == 'bot-moderation':
            # For moderation use Groq API key
            if 'groq' in api_keys:
                headers['X-Groq-API-Key'] = api_keys['groq']
        elif worker_name == 'bot-images':
            # For images use Together API key
            if 'together' in api_keys:
                headers['X-Together-API-Key'] = api_keys['together']

    try:
        logger.info(f"[WORKER] Direct call to worker {worker_name}")
        logger.info(f"[WORKER] URL: {url}")
        logger.info(f"[WORKER] Headers: {headers}")
        logger.info(f"[WORKER] Data: {worker_data}")
        response = requests.post(url, json=worker_data, headers=headers, timeout=timeout)

        if response.status_code == 200:
            result = response.json()
            logger.info(f"[WORKER] Worker {worker_name} executed successfully")

            # Convert worker response to format expected by bot
            if 'success' in result and result['success']:
                return {
                    'success': True,
                    'text': result.get('text', result.get('content', '')),
                    'provider': result.get('provider', 'worker'),
                    'model': result.get('model', 'unknown')
                }
            else:
                raise Exception(f"Worker returned error: {result.get('error', 'Unknown error')}")
        else:
            logger.error(f"[WORKER] HTTP error {response.status_code} for worker {worker_name}")
            raise Exception(f"HTTP {response.status_code}: {response.text}")

    except requests.exceptions.Timeout:
        logger.error(f"[WORKER] Timeout when calling worker {worker_name}")
        raise Exception(f"Timeout when calling worker {worker_name}")
    except Exception as e:
        logger.error(f"[WORKER] Error when calling worker {worker_name}: {e}")
        raise

def call_cloudflare_via_outline(function_name: str, data: dict, api_keys: dict = None, timeout: int = 120) -> dict:
    """
    Call Cloudflare Workers via infrastructure gateway with configurable transport

    Args:
        function_name: Function name (bot-lesson-plan, bot-exercises, etc.)
        data: Data to send
        api_keys: Dictionary with API keys
        timeout: Timeout in seconds

    Returns:
        dict: Response from worker
    """
    # Infrastructure gateway configuration
    gateway_config = os.getenv('INFRASTRUCTURE_GATEWAY_CONFIG', 'direct')

    try:
        # Convert function name to worker name
        worker_name = function_name
        if function_name in ['bot-exercises', 'bot-games', 'bot-exercises-async', 'bot-games-async']:
            worker_name = 'bot-lesson-plan'

        if worker_name not in CLOUDFLARE_WORKERS:
            raise Exception(f"Unknown worker: {worker_name}")

        url = CLOUDFLARE_WORKERS[worker_name]

        headers = {'Content-Type': 'application/json'}

        # Add API keys to headers
        if api_keys:
            if worker_name == 'bot-lesson-plan' and api_keys.get('gemini'):
                headers['X-Gemini-API-Key'] = api_keys['gemini']
            elif worker_name == 'bot-moderation' and api_keys.get('groq'):
                headers['X-Groq-API-Key'] = api_keys['groq']
            elif worker_name == 'bot-images' and api_keys.get('together'):
                headers['X-Together-API-Key'] = api_keys['together']

        # Clean data from None values
        clean_data = {k: v for k, v in data.items() if v is not None}

        logger.info(f"[GATEWAY] Calling {worker_name} via infrastructure gateway")
        logger.debug(f"[GATEWAY] URL: {url}")

        # Send request - infrastructure layer handles routing via configuration
        response = requests.post(
            url,
            json=clean_data,
            headers=headers,
            timeout=timeout
        )

        if response.status_code == 200:
            result = response.json()
            logger.info(f"[GATEWAY] Successful call to {worker_name}")
            return result
        else:
            logger.error(f"[GATEWAY] HTTP error {response.status_code} for worker {worker_name}")
            raise Exception(f"HTTP {response.status_code}: {response.text}")

    except requests.exceptions.Timeout:
        logger.error(f"[GATEWAY] Timeout when calling worker {worker_name}")
        raise Exception(f"Timeout when calling worker {worker_name}")
    except Exception as e:
        logger.error(f"[GATEWAY] Error when calling worker {worker_name}: {e}")
        raise

def call_proxy_function(function_name: str, data: dict, api_keys: dict = None, timeout: int = 60) -> dict:
    raise Exception("Proxy server disabled")
    """
    Deprecated: Proxy server disabled. Use call_cloudflare_worker_direct or call_cloudflare_via_outline instead.
    Includes retry logic for HTTP 500 errors and 'busy' statuses

    Args:
        function_name: Function name (bot-lesson-plan, bot-exercises, bot-games)
        data: Data to send
        api_keys: Dictionary with API keys {'gemini': 'key', 'groq': 'key', etc.}
        timeout: Timeout in seconds

    Returns:
        dict: Response from function
    """
    import time

    # Function to worker mapping
    worker_mapping = {
        'bot-lesson-plan': 'bot-lesson-plan',
        'bot-lesson-plan-async': 'bot-lesson-plan',
        'bot-exercises': 'bot-lesson-plan',
        'bot-exercises-async': 'bot-lesson-plan',
        'bot-games': 'bot-lesson-plan',
        'bot-games-async': 'bot-lesson-plan',
        'bot-moderation': 'bot-moderation'  # Moderation uses its own worker
    }

    if function_name not in worker_mapping:
        raise Exception(f"Unsupported function for proxy: {function_name}")

    worker_name = worker_mapping[function_name]

    # URL format: http://workers.kapps.at/bot-lesson-plan/bot-lesson-plan
    url = f"{PROXY_BASE_URL}/{worker_name}/{worker_name}"

    headers = {
        'Content-Type': 'application/json'
    }

    # Add API keys to headers
    if api_keys:
        if api_keys.get('gemini'):
            headers['X-Gemini-API-Key'] = api_keys['gemini']
        if api_keys.get('groq'):
            headers['X-Groq-API-Key'] = api_keys['groq']
        if api_keys.get('together'):
            headers['X-Together-API-Key'] = api_keys['together']

    # Clean data from None values
    clean_data = {k: v for k, v in data.items() if v is not None}

    # Retry logic for HTTP 500 errors and 'busy' statuses
    max_retries = 3
    retry_delay = 2  # seconds

    for attempt in range(max_retries):
        try:
            if attempt > 0:
                logger.info(f"[PROXY] Attempt {attempt + 1}/{max_retries} for function {function_name}")
                time.sleep(retry_delay * attempt)  # Increase delay with each attempt
            else:
                logger.info(f"[PROXY] Calling function {function_name} via proxy")

            response = requests.post(url, json=clean_data, headers=headers, timeout=timeout)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    logger.info(f"[PROXY] Function {function_name} executed successfully")
                    return result
                else:
                    error_msg = result.get('error', 'Unknown error')
                    # Check for 'busy' status from Gemini
                    if 'busy' in error_msg.lower() or 'overloaded' in error_msg.lower():
                        if attempt < max_retries - 1:
                            logger.warning(f"[PROXY] Gemini busy, retrying in {retry_delay * (attempt + 1)} sec...")
                            continue
                    logger.error(f"[PROXY] Function {function_name} returned error: {error_msg}")
                    raise Exception(error_msg)
            elif response.status_code == 500:
                # HTTP 500 - server error, can retry
                if attempt < max_retries - 1:
                    logger.warning(f"[PROXY] HTTP 500 error, retrying in {retry_delay * (attempt + 1)} sec...")
                    continue
                else:
                    logger.error(f"[PROXY] HTTP error {response.status_code} for function {function_name} after {max_retries} attempts")
                    raise Exception(f"HTTP {response.status_code}: {response.text}")
            else:
                # Other HTTP errors (400, 401, 403, 404, etc.) - don't retry
                logger.error(f"[PROXY] HTTP error {response.status_code} for function {function_name}")
                raise Exception(f"HTTP {response.status_code}: {response.text}")

        except requests.exceptions.Timeout:
            if attempt < max_retries - 1:
                logger.warning(f"[PROXY] Timeout, retrying in {retry_delay * (attempt + 1)} sec...")
                continue
            else:
                logger.error(f"[PROXY] Timeout when calling function {function_name} after {max_retries} attempts")
                raise Exception(f"Timeout when calling function {function_name}")
        except Exception as e:
            # For other exceptions (network errors) can also retry
            if attempt < max_retries - 1 and ('connection' in str(e).lower() or 'network' in str(e).lower()):
                logger.warning(f"[PROXY] Network error, retrying in {retry_delay * (attempt + 1)} sec: {e}")
                continue
            else:
                logger.error(f"[PROXY] Error when calling function {function_name}: {e}")
                raise

def call_netlify_function(function_name: str, data: dict, api_keys: dict = None, timeout: int = 60) -> dict:
    """
    Synchronous call to Netlify Function

    Args:
        function_name: Function name (bot-lesson-plan, bot-exercises, etc.)
        data: Data to send
        api_keys: Dictionary with API keys {'gemini': 'key', 'groq': 'key', etc.}
        timeout: Timeout in seconds

    Returns:
        dict: Response from function
    """
    url = f"{NETLIFY_BASE_URL}/.netlify/functions/{function_name}"

    headers = {
        'Content-Type': 'application/json'
    }

    # Add API keys to headers (only non-None values)
    if api_keys:
        for provider, key in api_keys.items():
            if key:  # Check that key is not None and not empty
                if provider == 'gemini':
                    headers['X-Gemini-API-Key'] = key
                elif provider == 'groq':
                    headers['X-Groq-API-Key'] = key
                elif provider == 'openrouter':
                    headers['X-OpenRouter-API-Key'] = key
                elif provider == 'llm7':
                    headers['X-LLM7-API-Key'] = key
                elif provider == 'together':
                    headers['X-Together-API-Key'] = key

    # Clean data from None values to prevent serialization errors
    clean_data = {k: v for k, v in data.items() if v is not None}

    try:
        logger.info(f"[NETLIFY] Calling function {function_name}")
        response = requests.post(url, json=clean_data, headers=headers, timeout=timeout)

        if response.status_code == 200:
            result = response.json()
            if result.get('success'):
                # Log provider and model information
                provider = result.get('provider', 'unknown')
                model = result.get('model', 'unknown')
                logger.info(f"[NETLIFY] Function {function_name} executed successfully via {provider} (model: {model})")
                return result
            else:
                logger.error(f"[NETLIFY] Function {function_name} returned error: {result.get('error')}")
                raise Exception(result.get('message', 'Unknown error'))
        else:
            logger.error(f"[NETLIFY] HTTP error {response.status_code} for function {function_name}")
            raise Exception(f"HTTP {response.status_code}: {response.text}")

    except requests.exceptions.Timeout:
        logger.error(f"[NETLIFY] Timeout when calling function {function_name}")
        raise Exception(f"Timeout when calling function {function_name}")
    except Exception as e:
        logger.error(f"[NETLIFY] Error when calling function {function_name}: {e}")
        raise

async def call_netlify_function_async(function_name: str, data: dict, api_keys: dict = None, timeout: int = 60) -> dict:
    """
    Asynchronous call to Netlify Function

    Args:
        function_name: Function name (bot-lesson-plan, bot-exercises, etc.)
        data: Data to send
        api_keys: Dictionary with API keys {'gemini': 'key', 'groq': 'key', etc.}
        timeout: Timeout in seconds

    Returns:
        dict: Response from function
    """
    url = f"{NETLIFY_BASE_URL}/.netlify/functions/{function_name}"

    headers = {
        'Content-Type': 'application/json'
    }

    # Add API keys to headers (only non-None values)
    if api_keys:
        for provider, key in api_keys.items():
            if key:  # Check that key is not None and not empty
                if provider == 'gemini':
                    headers['X-Gemini-API-Key'] = key
                elif provider == 'groq':
                    headers['X-Groq-API-Key'] = key
                elif provider == 'openrouter':
                    headers['X-OpenRouter-API-Key'] = key
                elif provider == 'llm7':
                    headers['X-LLM7-API-Key'] = key
                elif provider == 'together':
                    headers['X-Together-API-Key'] = key

    # Clean data from None values to prevent serialization errors
    clean_data = {k: v for k, v in data.items() if v is not None}

    try:
        logger.info(f"[NETLIFY] Asynchronously calling function {function_name}")

        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=clean_data, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout)) as response:
                if response.status == 200:
                    result = await response.json()
                    if result.get('success'):
                        # Log provider and model information
                        provider = result.get('provider', 'unknown')
                        model = result.get('model', 'unknown')
                        logger.info(f"[NETLIFY] Function {function_name} executed successfully via {provider} (model: {model})")
                        return result
                    else:
                        logger.error(f"[NETLIFY] Function {function_name} returned error: {result.get('error')}")
                        raise Exception(result.get('message', 'Unknown error'))
                else:
                    error_text = await response.text()
                    logger.error(f"[NETLIFY] HTTP error {response.status} for function {function_name}")
                    raise Exception(f"HTTP {response.status}: {error_text}")

    except asyncio.TimeoutError:
        logger.error(f"[NETLIFY] Timeout when asynchronously calling function {function_name}")
        raise Exception(f"Timeout when calling function {function_name}")
    except Exception as e:
        logger.error(f"[NETLIFY] Error when asynchronously calling function {function_name}: {e}")
        raise

async def call_proxy_function_async_polling(function_name: str, data: dict, api_keys: dict = None, timeout: int = 120) -> dict:
    """
    Deprecated: Proxy server disabled. Use smart_function_call_async_polling (Netlify) or direct worker calls.
    Works with async functions (bot-lesson-plan-async, bot-exercises-async, etc.)
    Includes retry logic for HTTP 500 errors and 'busy' statuses

    Args:
        function_name: Function name (bot-lesson-plan-async, bot-exercises-async, etc.)
        data: Data to send
        api_keys: Dictionary with API keys {'gemini': 'key', 'groq': 'key', etc.}
        timeout: Overall timeout in seconds

    Returns:
        dict: Response from function
    """
    import time
    import json

    # Function to worker mapping
    worker_mapping = {
        'bot-lesson-plan-async': 'bot-lesson-plan',
        'bot-exercises-async': 'bot-lesson-plan',
        'bot-games-async': 'bot-lesson-plan',
        'bot-moderation': 'bot-moderation'  # Moderation uses its own worker
    }

    if function_name not in worker_mapping:
        raise Exception(f"Unsupported async function for proxy: {function_name}")

    worker_name = worker_mapping[function_name]

    # URL format: http://workers.kapps.at/bot-lesson-plan/bot-lesson-plan
    url = f"{PROXY_BASE_URL}/{worker_name}/{worker_name}"

    headers = {
        'Content-Type': 'application/json'
    }

    # Add API keys to headers
    if api_keys:
        if api_keys.get('gemini'):
            headers['X-Gemini-API-Key'] = api_keys['gemini']
        if api_keys.get('groq'):
            headers['X-Groq-API-Key'] = api_keys['groq']
        if api_keys.get('together'):
            headers['X-Together-API-Key'] = api_keys['together']

    # Clean data from None values
    clean_data = {k: v for k, v in data.items() if v is not None}

    # Retry logic for HTTP 500 errors and 'busy' statuses
    max_retries = 3
    retry_delay = 2  # seconds

    for attempt in range(max_retries):
        try:
            if attempt > 0:
                logger.info(f"[PROXY_ASYNC] Attempt {attempt + 1}/{max_retries} for function {function_name}")
                await asyncio.sleep(retry_delay * attempt)  # Increase delay with each attempt
            else:
                logger.info(f"[PROXY_ASYNC] Starting async function {function_name} via proxy")

            logger.info(f"[PROXY_ASYNC] URL: {url}")
            logger.info(f"[PROXY_ASYNC] Data: {list(clean_data.keys())}")
            if 'prompt' in clean_data:
                logger.info(f"[PROXY_ASYNC] Prompt length {len(clean_data['prompt'])} characters")
                logger.info(f"[PROXY_ASYNC] First 300 characters of prompt: {clean_data['prompt'][:300]}")

            async with aiohttp.ClientSession() as session:
                # Send POST request to create task
                async with session.post(url, json=clean_data, headers=headers, timeout=aiohttp.ClientTimeout(total=180)) as response:
                    if response.status == 200:
                        result = await response.json()
                        if result.get('success'):
                            logger.info(f"[PROXY_ASYNC] Function {function_name} executed successfully")
                            return result
                        else:
                            error_msg = result.get('error', 'Unknown error')
                            # Check for 'busy' status from Gemini
                            if 'busy' in error_msg.lower() or 'overloaded' in error_msg.lower():
                                if attempt < max_retries - 1:
                                    logger.warning(f"[PROXY_ASYNC] Gemini busy, retrying in {retry_delay * (attempt + 1)} sec...")
                                    continue
                            logger.error(f"[PROXY_ASYNC] Function {function_name} returned error: {error_msg}")
                            raise Exception(error_msg)
                    elif response.status == 500:
                        # HTTP 500 - server error, can retry
                        error_text = await response.text()
                        if attempt < max_retries - 1:
                            logger.warning(f"[PROXY_ASYNC] HTTP 500 error, retrying in {retry_delay * (attempt + 1)} sec...")
                            continue
                        else:
                            logger.error(f"[PROXY_ASYNC] HTTP error {response.status} for function {function_name} after {max_retries} attempts")
                            raise Exception(f"HTTP {response.status}: {error_text}")
                    else:
                        # Other HTTP errors (400, 401, 403, 404, etc.) - don't retry
                        error_text = await response.text()
                        logger.error(f"[PROXY_ASYNC] HTTP error {response.status} for function {function_name}")
                        raise Exception(f"HTTP {response.status}: {error_text}")

        except asyncio.TimeoutError:
            if attempt < max_retries - 1:
                logger.warning(f"[PROXY_ASYNC] Timeout, retrying in {retry_delay * (attempt + 1)} sec...")
                continue
            else:
                logger.error(f"[PROXY_ASYNC] Timeout when asynchronously calling function {function_name} after {max_retries} attempts")
                raise Exception(f"Timeout when calling function {function_name}")
        except Exception as e:
            # For other exceptions (network errors) can also retry
            if attempt < max_retries - 1 and ('connection' in str(e).lower() or 'network' in str(e).lower()):
                logger.warning(f"[PROXY_ASYNC] Network error, retrying in {retry_delay * (attempt + 1)} sec: {e}")
                continue
            else:
                logger.error(f"[PROXY_ASYNC] Error when asynchronously calling function {function_name}: {e}")
                raise

def smart_function_call(function_name: str, data: dict, api_keys: dict = None, timeout: int = 60) -> dict:
    """
    Smart call router: directs text functions to proxy, images to Netlify

    Args:
        function_name: Function name
        data: Data to send
        api_keys: API keys
        timeout: Timeout in seconds

    Returns:
        dict: Response from function
    """
    # Text functions go through proxy
    text_functions = [
        'bot-lesson-plan', 'bot-lesson-plan-async',
        'bot-exercises', 'bot-exercises-async',
        'bot-games', 'bot-games-async',
        'bot-moderation'  # Moderation also goes through proxy
    ]

    # Image functions remain on Netlify
    image_functions = ['bot-images']

    if function_name in text_functions:
        # Route text functions to direct Cloudflare workers where possible, otherwise Netlify
        if function_name == 'bot-moderation':
            # Direct worker call for moderation if configured
            try:
                return call_cloudflare_worker_direct('bot-moderation', data, api_keys, timeout)
            except Exception:
                pass
        # Fallback to Netlify
        return _call_netlify_function_sync(function_name, data, timeout)
    elif function_name in image_functions:
        logger.info(f"[SMART_ROUTER] Directing {function_name} to Netlify")
        return call_netlify_function(function_name, data, api_keys, timeout)
    else:
        logger.warning(f"[SMART_ROUTER] Unknown function {function_name}, using Netlify")
        return call_netlify_function(function_name, data, api_keys, timeout)

async def smart_function_call_async_polling(function_name: str, data: dict, api_keys: dict = None, timeout: int = 120) -> dict:
    """
    Smart asynchronous call router with polling

    Args:
        function_name: Function name
        data: Data to send
        api_keys: API keys
        timeout: Timeout in seconds

    Returns:
        dict: Response from function
    """
    # Async text functions go through proxy
    async_text_functions = [
        'bot-lesson-plan-async',
        'bot-exercises-async',
        'bot-games-async',
        'bot-moderation'  # Moderation also goes through proxy
    ]

    if function_name in async_text_functions:
        # Direct to Netlify async function
        return await _call_netlify_function_async(function_name, data, timeout)
    else:
        logger.info(f"[SMART_ROUTER_ASYNC] Directing {function_name} to Netlify")
        return await call_netlify_function_async_polling(function_name, data, api_keys, timeout)

async def smart_function_call_with_outline(function_name: str, data: dict, api_keys: dict = None, timeout: int = 120) -> dict:
    """
    Asynchronous version of function calls via infrastructure gateway

    Args:
        function_name: Function name
        data: Data to send
        api_keys: API keys
        timeout: Timeout in seconds

    Returns:
        dict: Response from function
    """
    # Async event loop initialization
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, call_cloudflare_via_outline, function_name, data, api_keys, timeout)

def call_with_fallback(function_name: str, data: dict, api_keys: dict = None, timeout: int = 60) -> dict:
    """
    Call with automatic fallback: uses smart router, then direct Worker
    Updated to work with proxy server

    Args:
        function_name: Function/worker name
        data: Data to send
        api_keys: Dictionary with API keys
        timeout: Timeout in seconds

    Returns:
        dict: Response from function or worker
    """
    try:
        # First try through smart router (proxy for text, Netlify for images)
        logger.info(f"[FALLBACK] Trying smart router: {function_name}")
        return smart_function_call(function_name, data, api_keys, timeout=30)  # Moderate timeout

    except Exception as netlify_error:
        logger.warning(f"[FALLBACK] Netlify Function {function_name} failed: {netlify_error}")

        # If it's a timeout or 502 error, try direct worker call
        if "timeout" in str(netlify_error).lower() or "502" in str(netlify_error) or "Sandbox.Timedout" in str(netlify_error):
            logger.info(f"[FALLBACK] Switching to direct worker call: {function_name}")

            try:
                # Convert function name to worker name
                worker_name = function_name  # bot-lesson-plan, bot-images, etc.

                # For text functions use one worker
                if function_name in ['bot-exercises', 'bot-games']:
                    worker_name = 'bot-lesson-plan'

                return call_cloudflare_worker_direct(worker_name, data, api_keys, timeout=timeout)

            except Exception as worker_error:
                logger.error(f"[FALLBACK] Direct worker call {worker_name} also failed: {worker_error}")
                raise Exception(f"All call methods failed. Netlify: {netlify_error}, Worker: {worker_error}")
        else:
            # If it's not a timeout, just pass the error through
            raise netlify_error
        
async def call_with_enhanced_fallback(function_name: str, data: dict, api_keys: dict = None, timeout: int = 120, bot=None, chat_id=None, status_message=None, query=None) -> dict:
    """
    Enhanced call with triple fallback: async -> sync -> worker

    Args:
        function_name: Function name (without -async suffix)
        data: Data to send
        api_keys: Dictionary with API keys
        timeout: Overall timeout in seconds
        bot: Bot instance for status updates (optional)
        chat_id: Chat ID for status updates (optional)
        status_message: Message for status updates (optional)

    Returns:
        dict: Response from function or worker
    """
    errors = []

    # Stage 1: Try async function
    async_function_name = f"{function_name}-async"
    try:
        logger.info(f"[ENHANCED_FALLBACK] Stage 1: Trying async function {async_function_name}")

        if query:
            await safe_edit_message_text(query, "✨ Launching generation magic...")
        elif bot and chat_id and status_message:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=status_message.message_id,
                text="✨ Launching generation magic..."
            )

        start_time = time.time()
        result = await smart_function_call_async_polling(async_function_name, data, api_keys, timeout=timeout)
        response_time = time.time() - start_time

        if result.get('success'):
            performance_monitor.record_success('async', response_time)
            logger.info(f"[ENHANCED_FALLBACK] Success via async function {async_function_name} in {response_time:.2f}s")
            return result

    except Exception as async_error:
        performance_monitor.record_failure('async')
        error_msg = f"Async function {async_function_name}: {async_error}"
        errors.append(error_msg)
        logger.warning(f"[ENHANCED_FALLBACK] {error_msg}")

    # Stage 2: Fallback to sync function
    try:
        logger.info(f"[ENHANCED_FALLBACK] Stage 2: Fallback to sync function {function_name}")

        # Don't show technical switching details to user

        start_time = time.time()
        result = smart_function_call(function_name, data, api_keys, timeout=30)  # Increased timeout
        response_time = time.time() - start_time

        if result.get('success'):
            performance_monitor.record_success('sync', response_time)
            logger.info(f"[ENHANCED_FALLBACK] Success via sync function {function_name} in {response_time:.2f}s")
            return result

    except Exception as sync_error:
        performance_monitor.record_failure('sync')
        error_msg = f"Sync function {function_name}: {sync_error}"
        errors.append(error_msg)
        logger.warning(f"[ENHANCED_FALLBACK] {error_msg}")

    # Stage 3: Fallback to direct worker call
    try:
        logger.info(f"[ENHANCED_FALLBACK] Stage 3: Fallback to direct worker call")

        if query:
            await safe_edit_message_text(query, "🔧 Using direct AI connection...")
        elif bot and chat_id and status_message:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=status_message.message_id,
                text="🔧 Using direct AI connection..."
            )

        # Convert function name to worker name
        worker_name = function_name

        # For text functions use one worker
        if function_name in ['bot-exercises', 'bot-games']:
            worker_name = 'bot-lesson-plan'

        start_time = time.time()
        result = call_cloudflare_worker_direct(worker_name, data, api_keys, timeout=timeout)
        response_time = time.time() - start_time

        if result.get('success'):
            performance_monitor.record_success('worker', response_time)
            logger.info(f"[ENHANCED_FALLBACK] Success via direct worker call {worker_name} in {response_time:.2f}s")
            return result

    except Exception as worker_error:
        performance_monitor.record_failure('worker')
        error_msg = f"Worker {worker_name}: {worker_error}"
        errors.append(error_msg)
        logger.error(f"[ENHANCED_FALLBACK] {error_msg}")

    # If all methods failed
    all_errors = " | ".join(errors)
    logger.error(f"[ENHANCED_FALLBACK] All call methods failed: {all_errors}")

    # Log performance statistics on critical errors
    performance_monitor.log_stats()

    raise Exception(f"All call methods failed: {all_errors}")

async def call_netlify_function_async_polling(function_name: str, data: dict, api_keys: dict = None, timeout: int = 120) -> dict:
    """
    Asynchronous call to Netlify Function with polling to get result
    Works with new async functions (bot-lesson-plan-async, bot-exercises-async, etc.)*
    
    Args:
        function_name: Function name (bot-lesson-plan-async, bot-exercises-async, etc.)
        data: Data to send
        api_keys: Dictionary with API keys {'gemini': 'key', 'groq': 'key', etc.}
        timeout: Overall timeout in seconds
    
    Returns:
        dict: Response from function
    """
    import time
    import json

    url = f"{NETLIFY_BASE_URL}/.netlify/functions/{function_name}"

    headers = {
        'Content-Type': 'application/json'
    }

    # Add API keys to headers
    if api_keys:
        for provider, key in api_keys.items():
            if provider == 'gemini':
                headers['X-Gemini-API-Key'] = key
            elif provider == 'groq':
                headers['X-Groq-API-Key'] = key
            elif provider == 'together':
                headers['X-Together-API-Key'] = key
            elif provider == 'cerebras':
                headers['X-Cerebras-API-Key'] = key
            elif provider == 'chutes':
                headers['X-Chutes-API-Key'] = key
            elif provider == 'openrouter':
                headers['X-OpenRouter-API-Key'] = key
            elif provider == 'llm7':
                headers['X-LLM7-API-Key'] = key

    # Add API keys to headers
    if api_keys:
        for provider, key in api_keys.items():
            if provider == 'gemini':
                headers['X-Gemini-API-Key'] = key
            elif provider == 'groq':
                headers['X-Groq-API-Key'] = key
            elif provider == 'openrouter':
                headers['X-OpenRouter-API-Key'] = key
            elif provider == 'llm7':
                headers['X-LLM7-API-Key'] = key

    # Clean data from None values to prevent serialization errors
    clean_data = {k: v for k, v in data.items() if v is not None}

    try:
        logger.info(f"[NETLIFY-ASYNC-POLLING] Starting async task: {function_name}")

        # Stage 1: Start task (POST request)
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=clean_data, headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as response:
                response_text = await response.text()
                logger.info(f"[NETLIFY-ASYNC-POLLING] Received response: status {response.status}, Content-Type: {response.headers.get('content-type')}")
                logger.info(f"[NETLIFY-ASYNC-POLLING] Response text: {response_text[:500]}...")

                if response.status == 202:  # Accepted
                    try:
                        task_info = json.loads(response_text)
                        task_id = task_info.get('taskId')

                        if not task_id:
                            raise Exception("Did not receive taskId from async function")

                        logger.info(f"[NETLIFY-ASYNC-POLLING] Task started with ID: {task_id}")
                    except json.JSONDecodeError as e:
                        logger.error(f"[NETLIFY-ASYNC-POLLING] JSON parsing error: {e}")
                        raise Exception(f"Response is not JSON: {response_text}")

                else:
                    logger.error(f"[NETLIFY-ASYNC-POLLING] HTTP error {response.status} when starting task: {response_text}")
                    raise Exception(f"HTTP {response.status}: {response_text}")

        # Stage 2: Polling to get result (GET requests)
        start_time = time.time()
        poll_interval = 2  # Check every 2 seconds

        while time.time() - start_time < timeout:
            try:
                async with aiohttp.ClientSession() as session:
                    poll_url = f"{url}?taskId={task_id}"
                    async with session.get(poll_url, headers={'Content-Type': 'application/json'}, timeout=aiohttp.ClientTimeout(total=10)) as response:
                        response_text = await response.text()
                        logger.info(f"[NETLIFY-ASYNC-POLLING] Polling response: status {response.status}, Content-Type: {response.headers.get('content-type')}")
                        logger.info(f"[NETLIFY-ASYNC-POLLING] Polling text: {response_text[:200]}...")
                
                        if response.status == 200:
                            try:
                                result = json.loads(response_text)
                
                                if result.get('status') == 'completed':
                                    logger.info(f"[NETLIFY-ASYNC-POLLING] Task {task_id} completed successfully")
                                    return result
                                elif result.get('status') == 'error':
                                    logger.error(f"[NETLIFY-ASYNC-POLLING] Task {task_id} completed with error: {result.get('message', 'Unknown error')}")
                                    raise Exception(f"Task execution error: {result.get('message', 'Unknown error')}")
                                elif result.get('status') == 'processing':
                                    logger.info(f"[NETLIFY-ASYNC-POLLING] Task {task_id} still processing...")
                                    await asyncio.sleep(poll_interval)
                                    continue
                                else:
                                    logger.warning(f"[NETLIFY-ASYNC-POLLING] Unknown task status {task_id}: {result.get('status')}")
                                    await asyncio.sleep(poll_interval)
                                    continue
                            except json.JSONDecodeError as e:
                                logger.error(f"[NETLIFY-ASYNC-POLLING] JSON parsing error during polling: {e}")
                                logger.error(f"[NETLIFY-ASYNC-POLLING] Response is not JSON: {response_text}")
                                await asyncio.sleep(poll_interval)
                                continue
                        else:
                            logger.warning(f"[NETLIFY-ASYNC-POLLING] HTTP error {response.status} when checking status: {response_text}")
                            await asyncio.sleep(poll_interval)
                            continue

            except asyncio.TimeoutError:
                logger.warning(f"[NETLIFY-ASYNC-POLLING] Timeout when checking task status {task_id}, retrying...")
                await asyncio.sleep(poll_interval)
                continue
            except Exception as e:
                logger.warning(f"[NETLIFY-ASYNC-POLLING] Error when checking task status {task_id}: {e}, retrying...")
                await asyncio.sleep(poll_interval)
                continue

        # If time is up
        logger.error(f"[NETLIFY-ASYNC-POLLING] Timeout when waiting for task result {task_id}")
        raise Exception(f"Timeout when waiting for task result {task_id}")

    except Exception as e:
        logger.error(f"[NETLIFY-ASYNC-POLLING] Error when asynchronously calling function {function_name}: {e}")
        raise

def call_netlify_async(function_name: str, data: dict, api_keys: dict = None, request_id: str = None) -> dict:
    """
    Asynchronous call to Netlify Function with webhook response

    Args:
        function_name: Function name
        data: Data to send
        api_keys: Dictionary with API keys
        request_id: Unique request ID for webhook

    Returns:
        dict: Request acceptance confirmation
    """
    url = f"{NETLIFY_BASE_URL}/.netlify/functions/{function_name}"

    headers = {
        'Content-Type': 'application/json'
    }

    # Add API keys to headers (only non-None values)
    if api_keys:
        for provider, key in api_keys.items():
            if key:  # Check that key is not None and not empty
                if provider == 'gemini':
                    headers['X-Gemini-API-Key'] = key
                elif provider == 'groq':
                    headers['X-Groq-API-Key'] = key
                elif provider == 'together':
                    headers['X-Together-API-Key'] = key

    # Add webhook URL for response
    if request_id:
        # Use ngrok or another tunnel for local webhook
        # In production this should be a real domain
        headers['X-Webhook-URL'] = f"http://localhost:8080/webhook/{request_id}"
        headers['X-Async-Mode'] = 'true'

    # Clean data from None values to prevent serialization errors
    clean_data = {k: v for k, v in data.items() if v is not None}

    try:
        logger.info(f"[ASYNC] Asynchronous call to Netlify Function: {function_name}")
        response = requests.post(url, json=clean_data, headers=headers, timeout=10)  # Short timeout

        if response.status_code == 200:
            result = response.json()
            logger.info(f"[ASYNC] Request accepted: {function_name}")
            return {
                'success': True,
                'status': 'accepted',
                'request_id': request_id,
                'message': 'Request accepted for processing'
            }
        else:
            logger.error(f"[ASYNC] HTTP error {response.status_code} for function {function_name}")
            raise Exception(f"HTTP {response.status_code}: {response.text}")

    except Exception as e:
        logger.error(f"[ASYNC] Error when asynchronously calling function {function_name}: {e}")
        raise

def get_api_keys() -> dict:
    """Gets API keys from environment variables, filtering None values"""
    # Get current active Gemini key from GeminiHandler
    current_gemini_key = gemini_handler.get_current_api_key() if 'gemini_handler' in globals() else os.getenv('GEMINI_API_KEY')

    all_keys = {
        'gemini': current_gemini_key,
        'groq': os.getenv('GROQ_API_KEY'),
        'openrouter': os.getenv('OPENROUTER_API_KEY'),
        'llm7': os.getenv('LLM7_API_KEY'),
        'together': os.getenv('TOGETHER_API_KEY_1') or os.getenv('TOGETHER_API_KEY')
    }
    # Filter None values to prevent serialization errors
    return {k: v for k, v in all_keys.items() if v is not None}

# Service instances
llm7_handler = LLM7Handler()
gemini_handler = GeminiHandler()
groq_moderation = GroqModerationHandler()
# Performance monitoring for API calls - configure via environment variables
performance_monitor = PerformanceMonitor()
