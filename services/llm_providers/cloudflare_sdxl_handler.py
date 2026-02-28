import os
import logging
import base64
from typing import Optional
import requests
from datetime import datetime
from config.settings import CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_KEY

logger = logging.getLogger(__name__)


class CloudflareSDXLHandler:
    """Handler for AI image generation using Cloudflare Workers AI (SDXL)"""

    def __init__(self):
        logger.info("=== INITIALIZING CLOUDFLARE AI SDXL ===")

        self.account_id = CLOUDFLARE_ACCOUNT_ID
        self.api_key = CLOUDFLARE_API_KEY
        self.api_base = f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}/ai/run/@cf/stabilityai/stable-diffusion-xl-base-1.0"
        self.timeout = 120

        availability = self.is_available()
        logger.info(f"Cloudflare AI SDXL available: {availability}")
        logger.info(f"Account ID: {'SET' if self.account_id else 'NOT SET'}")
        logger.info(f"API Key: {'SET' if self.api_key else 'NOT SET'}")

    def is_available(self) -> bool:
        """Checks API availability"""
        available = bool(self.account_id and self.api_key)
        logger.debug(f"Cloudflare SDXL is_available: {available}")
        return available

    def translate_prompt_to_english(self, prompt: str) -> str:
        """Translates prompt to English using available LLM handler"""
        # Simple check for English language
        if self._is_english(prompt):
            return prompt

        try:
            from .llm7_handler import llm7_handler
            if llm7_handler.is_available():
                translation_prompt = f"""You are a professional translator specializing in image generation prompts.
Translate the following text to English, preserving the artistic and descriptive intent for image generation.
Keep technical terms, artistic styles, and descriptive elements intact.
Return ONLY the translated text without any additional comments or explanations.

Text to translate: {prompt}"""

                translated = llm7_handler.generate_content_sync(
                    translation_prompt,
                    model="gpt-4.1-2025-04-14",
                    temperature=0.3
                )

                if translated and translated.strip():
                    logger.info(f"Translated prompt: {prompt[:50]}... -> {translated[:50]}...")
                    return translated

            logger.warning("LLM7 unavailable for translation, using original prompt")
            return prompt

        except Exception as e:
            logger.error(f"Error translating prompt: {e}")
            return prompt

    def _is_english(self, text: str) -> bool:
        """Simple check for English language"""
        if not text:
            return True

        # Check for Cyrillic or other non-Latin characters
        non_latin_chars = sum(1 for char in text if ord(char) > 127)
        return non_latin_chars / len(text) < 0.1  # Less than 10% non-Latin characters

    def enhance_prompt_for_quality(self, prompt: str) -> str:
        """
        Enhances prompt for better SDXL image quality.
        Adds quality descriptors for better results.
        """
        # Quality descriptors for SDXL
        quality_enhancers = [
            "high quality",
            "detailed",
            "sharp focus",
            "professional",
            "well composed",
            "clear",
            "realistic proportions",
            "good lighting"
        ]

        # Check if quality descriptors are already present
        prompt_lower = prompt.lower()
        has_quality_terms = any(term in prompt_lower for term in ["high quality", "detailed", "sharp", "professional", "realistic", "clear"])

        if not has_quality_terms:
            # Add quality descriptors to the end of the prompt
            enhanced_prompt = f"{prompt}, {', '.join(quality_enhancers[:4])}"
            logger.info(f"Prompt enhanced for quality: {enhanced_prompt[:100]}...")
            return enhanced_prompt

        return prompt

    async def generate_image(self, prompt: str, width: int = 1024, height: int = 1024) -> str:
        """Generates image via Cloudflare AI SDXL"""
        if not self.is_available():
            raise Exception("Cloudflare AI SDXL unavailable - missing API credentials")

        # Translate prompt to English
        english_prompt = self.translate_prompt_to_english(prompt)

        # Enhance prompt for better quality
        enhanced_prompt = self.enhance_prompt_for_quality(english_prompt)
        logger.info(f"Generating image with Cloudflare SDXL: {enhanced_prompt[:100]}...")

        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }

            # Cloudflare SDXL request format
            # SDXL works best with square images and specific dimensions
            response = requests.post(
                self.api_base,
                headers=headers,
                json={
                    "prompt": enhanced_prompt,
                    "num_steps": 20,
                    "width": width,
                    "height": height,
                    "guidance_scale": 7.5
                },
                timeout=self.timeout
            )

            logger.info(f"Cloudflare API Response Status: {response.status_code}")
            logger.debug(f"Cloudflare API Response Headers: {dict(response.headers)}")
            
            if response.status_code == 200:
                import io
                from PIL import Image as PILImage
                
                # Cloudflare may return either:
                # 1. Direct binary image data (PNG)
                # 2. JSON with base64-encoded image
                try:
                    result = response.json()
                    # JSON response format
                    if result.get("success") and result.get("result"):
                        image_data = result["result"]["image"]
                        image_bytes = base64.b64decode(image_data)
                    else:
                        error_msg = result.get("errors", [{"message": "Unknown error"}])[0].get("message", "Unknown error")
                        raise Exception(f"Cloudflare AI error: {error_msg}")
                except Exception:
                    # Try to parse as binary image data
                    content_type = response.headers.get('Content-Type', '')
                    if 'image' in content_type or response.content.startswith(b'\x89PNG'):
                        logger.info("Received direct binary image from Cloudflare AI")
                        image_bytes = response.content
                    else:
                        raise Exception(f"Unexpected response format. Content-Type: {content_type}")
                
                # Open and save the image
                image = PILImage.open(io.BytesIO(image_bytes))
                
                # Save to images folder
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"image_{timestamp}.png"
                filepath = os.path.join("images", filename)
                image.save(filepath)
                
                logger.info(f"Successfully generated image via Cloudflare SDXL: {filepath}")
                return filepath
            else:
                error_text = response.text
                logger.error(f"Cloudflare AI error: {response.status_code} {error_text}")
                raise Exception(f"Cloudflare AI error: {response.status_code} {error_text}")

        except Exception as e:
            logger.error(f"Error generating image with Cloudflare SDXL: {e}")
            raise


# Initialize Cloudflare SDXL handler
cloudflare_sdxl_handler = CloudflareSDXLHandler()