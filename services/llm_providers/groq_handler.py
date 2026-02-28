import os
import logging
from typing import Optional
from groq import Groq
from models.user import User
from datetime import datetime

logger = logging.getLogger(__name__)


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
                # Take code with highest number (most specific)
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


# Initialize Groq Moderation handler
groq_moderation = GroqModerationHandler()