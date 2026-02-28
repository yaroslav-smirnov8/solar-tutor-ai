import os
import logging
from typing import Optional
from models.user import User
from datetime import datetime
import requests

logger = logging.getLogger(__name__)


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

        import requests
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


# Initialize LLM7 handler
llm7_handler = LLM7Handler()