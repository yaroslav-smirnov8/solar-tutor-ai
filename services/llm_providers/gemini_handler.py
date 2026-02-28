import os
import logging
from typing import Optional
import time
import threading
from datetime import datetime, timezone
import requests
import google.generativeai as genai
from models.api_keys import ApiKeyStatus
from models.db import Session
from sqlalchemy import func

logger = logging.getLogger(__name__)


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
        current_time = time.time()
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
        current_time = time.time()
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
                        logger.warning("All models gave 500 error, trying to switch API key")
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

        # Validator worker URL (optional)
        worker_url = os.getenv('VALIDATOR_WORKER_URL') or None
        if not worker_url:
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


# Initialize Gemini handler
gemini_handler = GeminiHandler()