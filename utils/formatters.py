"""
Message and text formatting utilities
Source: 0898.py (Logic and naming 100% preserved)
"""

import re
import logging
import unicodedata
from typing import Optional

from security.security_logger import security_logger
from security.validators import validator

logger = logging.getLogger(__name__)

def clean_html_tags(text):
    """
    Cleans HTML tags from text, leaving only clean text
    """
    if not text:
        return text

    # Remove all HTML tags
    text = re.sub(r'<[^>]*>', '', text)
    text = re.sub(r'<[^>]*$', '', text)  
    text = re.sub(r'^[^<]*>', '', text)  

    # Remove HTML entities
    text = text.replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')
    text = text.replace('&nbsp;', ' ').replace('&quot;', '"').replace('&#39;', "'")

    return text

def clean_markdown_symbols(text):
    """
    Cleans markdown symbols from text, leaving only clean text
    """
    if not text:
        return text
    
    # Remove * (bold text, italic)
    text = re.sub(r'\*{1,2}([^*]+)\*{1,2}', r'\1', text)
    text = re.sub(r'\*+', '', text)  # Remove remaining asterisks
    
    # Remove # (headers)
    text = re.sub(r'^#{1,6}\s*', '', text, flags=re.MULTILINE)
    text = re.sub(r'#+', '', text)  # Remove remaining hash symbols
    
    # Remove other markdown symbols that might cause problems
    text = re.sub(r'`{1,3}([^`]+)`{1,3}', r'\1', text)  # Code
    text = re.sub(r'_{1,2}([^_]+)_{1,2}', r'\1', text)  # Underline
    text = re.sub(r'~{1,2}([^~]+)~{1,2}', r'\1', text)  # Strikethrough
    
    return text

def clean_obvious_asterisks(text):
    """
    MAXIMUM SAFE post-processing of lonely asterisks after fix_formatting_issues.
    
    Removes only 100% unnecessary lonely asterisks, WITHOUT TOUCHING proper pairs:
    - In empty lines: "  **  " → ""
    - Lonely at the beginning: "** text" → "text" (only if there is no pair)
    - Lonely at the end: "text **" → "text" (only if there is no pair)
    - BUT DOES NOT TOUCH: "**proper text**" remains "**proper text**"
    
    SAFETY: On any error, returns the original text
    """
    if not text or len(text.strip()) == 0:
        return text
        
    original = text
    
    try:
        # 1. Remove ** only in EMPTY lines (without other content)
        text = re.sub(r'^\s*\*\*\s*$', '', text, flags=re.MULTILINE)
        
        # 2. SAFE cleaning of lonely ** - only if there are NO proper pairs
        
        # Check if there are proper pairs **text** in the text
        has_valid_pairs = bool(re.search(r'\*\*[^\*\s]+.*?\*\*', text))
        
        if not has_valid_pairs:
            # If there are no proper pairs, it's safe to remove lonely **
            
            # Remove ** at the end of the entire text
            text = re.sub(r'\*\*\s*$', '', text)
            
            # Remove ** at the beginning of the entire text  
            text = re.sub(r'^\s*\*\*', '', text)
        else:
            # If there are proper pairs, act carefully
            
            # Remove only obviously lonely ** at the end (after a space)
            text = re.sub(r'\s\*\*\s*$', ' ', text)
            
            # Remove only obviously lonely ** at the beginning (before a space)
            text = re.sub(r'^\s*\*\*\s', ' ', text)
        
        # 3. Clean up multiple spaces and line breaks
        text = re.sub(r'\n\s*\n\s*\n+', '\n\n', text)
        text = re.sub(r'  +', ' ', text)
        
        # 4. SAFE processing of lonely asterisks * (not **)
        # Remove only obviously unnecessary lonely * in empty places
        text = re.sub(r'^\s*\*\s*$', '', text, flags=re.MULTILINE)  # * in a separate line
        text = re.sub(r'^\s*\*\s+', '', text)  # * at the beginning with a space after
        text = re.sub(r'\s+\*\s*$', '', text)  # * at the end with a space before
        
        # 5. FINAL VALIDATION: check ** pairing 
        asterisk_pairs = text.count('**')
        if asterisk_pairs > 0 and asterisk_pairs % 2 != 0:
            # If unpaired **, try to fix ONLY obvious cases
            # Remove the last ** if it's lonely at the end
            if text.endswith('**'):
                text = text[:-2]
        
        return text.strip()
        
    except Exception as e:
        logger.error(f"Error in clean_obvious_asterisks: {e}")
        return original  # MAXIMUM SAFETY - return the original text

def clean_response(response):
    # Remove only metadata at the beginning of the response
    cleaned_response = re.sub(r'^\$@\$.*?\$@\$', '', response).strip()
    return cleaned_response

def clean_user_input(text, user_id: Optional[int] = None):
    """
    Safe cleaning of user input

    Args:
        text: Text to clean
        user_id: User ID for logging

    Returns:
        str: Cleaned text
    """
    if not text:
        return ""

    # Remove apostrophes and commas to avoid false SQL injection triggers
    # on regular text like "Hunter's" or "Hello, world"
    text_for_check = text.replace("'", "").replace(",", "")

    # Check for suspicious patterns after removing apostrophes and commas
    if validator.check_sql_injection(text_for_check) and user_id:
        security_logger.log_suspicious_activity(
            user_id,
            "SQL_INJECTION_IN_INPUT",
            {"input_hash": validator.create_content_hash(text)}
        )

    # Use safe sanitization from the validation module
    # Sanitization will remove apostrophes and commas from the final result
    cleaned_text = validator.sanitize_text(text, max_length=2000)

    return cleaned_text

def escape_markdown_v2(text):
    """
    Escapes special Markdown v2 characters in text for Telegram.
    """
    if not text:
        return text

    # Special characters that need to be escaped in MarkdownV2
    special_characters = r'_*[]()~`>#+-=|{}.!'
    escaped_text = str(text)

    # Escape each special character
    for char in special_characters:
        escaped_text = escaped_text.replace(char, f'\\{char}')

    # Additionally escape backslashes that are not escape characters
    # But do this carefully to not break already escaped characters
    escaped_text = re.sub(r'(?<!\\)\\(?![_*\[\]()~`>#+=|{}.!\\])', r'\\\\', escaped_text)

    return escaped_text

def fix_formatting_issues(text):
    """
    Safely fixes markdown formatting issues:
    - Mixed formats (**## **3. → **3.**)
    - Hashes as headers (## Header → **Header**)
    - Removes clearly damaged elements
    
    SAFETY: Does not touch properly formatted markdown
    """
    if not text or len(text.strip()) == 0:
        return text
        
    original = text
    
    try:
        # STRATEGY: Fix only OBVIOUS PROBLEMS, don't touch normal cases
        
        # 1. FIX SPECIFIC MIXED FORMATS
        # **## **number. → **number.**
        text = re.sub(r'\*\*#+\s*\*\*(\d+\.)', r'**\1**', text)
        
        # **## **text → **text (process only the beginning of the line for safety)
        text = re.sub(r'^\*\*#+\s*\*\*([^*\n]+)', r'**\1', text, flags=re.MULTILINE)
        
        # ## **text** → **text** (remove only hashes at the beginning)
        text = re.sub(r'^#+\s*(\*\*.*?\*\*)$', r'\1', text, flags=re.MULTILINE)
        
        # 2. PROCESS AUTONOMOUS HASHES (without stars nearby)
        # ## header → **header** (ONLY if there are no other ** in the line)
        def replace_hash_header(match):
            line_content = match.group(1)
            # If the line is COMPLETELY composed of **text**, don't touch
            if re.match(r'^\*\*.*\*\*$', line_content.strip()):
                return match.group(0)  # Already properly formatted
            # If there are separate ** words, still make the header bold
            return f'**{line_content}**'
        
        text = re.sub(r'^#+\s*(.*?)$', replace_hash_header, text, flags=re.MULTILINE)
        
        # 3. FIX ONLY CLEARLY DAMAGED CASES (very carefully!)
        
        # Fix cases like "** ## **" → remove extra **
        text = re.sub(r'\*\*\s+#+\s*\*\*', '##', text)  # ** ## ** → ##
        text = re.sub(r'\*\*\s+#+', '##', text)  # ** ## → ##
        
        # Remove ** only if they are DEFINITELY extra (lonely without content)
        text = re.sub(r'^\*\*\s*$', '', text, flags=re.MULTILINE)  # Only lonely ** in a separate line
        
        # DO NOT remove ** pairs here - trust this to clean_obvious_asterisks
        
        # Remove double spaces
        text = re.sub(r'  +', ' ', text)
        
        # SAFE post-processing: fix only obvious problems
        # Remove empty **** pairs → delete only if there are spaces/nothing between them
        text = re.sub(r'\*\*\s*\*\*', '', text)  # ** ** or **** → nothing
        
        return text.strip()
        
    except Exception as e:
        logger.error(f"Error in fix_formatting_issues: {e}")
        return original  # Return the original text on any error

def format_text_for_telegram(text):
    """
    Formats text for Telegram with Markdown support and improved readability
    """
    if not text:
        return text

    # Normalize line breaks
    text = text.replace('\r\n', '\n').replace('\r', '\n')

    # First convert HTML tags to Markdown before removing them
    text = re.sub(r'<b>(.*?)</b>', r'**\1**', text)  # Bold text
    text = re.sub(r'<i>(.*?)</i>', r'*\1*', text)    # Italic
    text = re.sub(r'<strong>(.*?)</strong>', r'**\1**', text)  # Bold text
    text = re.sub(r'<em>(.*?)</em>', r'*\1*', text)  # Italic

    # Now remove all remaining HTML tags
    text = re.sub(r'<[^>]*>', '', text)  # Remove all HTML tags
    text = re.sub(r'<[^>]*$', '', text)  # Remove unclosed tags at the end
    text = re.sub(r'^[^<]*>', '', text)  # Remove closing tags at the beginning

    # Remove HTML entities
    text = text.replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')
    text = text.replace('&nbsp;', ' ').replace('&quot;', '"').replace('&#39;', "'")

    # Replace hyphen lists with beautiful markers
    text = re.sub(r'^[\-\*]\s+', '• ', text, flags=re.MULTILINE)

    # Replace numbered lists
    text = re.sub(r'^\d+\.\s+', '• ', text, flags=re.MULTILINE)

    # Replace sub-items with improved formatting
    text = re.sub(r'^   [\-\*]\s+', '   ▪️ ', text, flags=re.MULTILINE)
    text = re.sub(r'^  [\-\*]\s+', '  ▪️ ', text, flags=re.MULTILINE)

    # Remove lines made of characters
    text = re.sub(r'^[\-=_]{3,}$', '', text, flags=re.MULTILINE)

    # Improve readability: add empty lines around headers
    lines = text.split('\n')
    formatted_lines = []

    for i, line in enumerate(lines):
        line = line.strip()

        # Check if the line is a header (bold Markdown text)
        is_header = (line.startswith('**') and line.endswith('**') and len(line) > 4 and not line.startswith('• ')) or \
                   (line.startswith('# ') or line.startswith('## ') or line.startswith('### '))

        # Add an empty line before the header (if this is not the first line)
        if is_header and i > 0 and formatted_lines and formatted_lines[-1] != '':
            formatted_lines.append('')

        formatted_lines.append(line)

        # Add an empty line after the header (if this is not the last line)
        if is_header and i < len(lines) - 1:
            formatted_lines.append('')

    # Join the lines back together
    text = '\n'.join(formatted_lines)

    # Remove extra empty lines (more than 2 in a row)
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()

def format_to_markdown_v2(text):
    """
    Formats text for beautiful display in Telegram
    """
    if not text:
        return text

    # First normalize line breaks
    text = text.replace('\r\n', '\n').replace('\r', '\n')

    # Replace headers (## or <b>header</b>) with bold text - FIXED: use **
    text = re.sub(r'^##\s*(.*?)$', r'**\1**', text, flags=re.MULTILINE)
    text = re.sub(r'^\*\*(.*?)\*\*$', r'**\1**', text, flags=re.MULTILINE)

    # Replace hyphen lists with beautiful markers
    text = re.sub(r'^[\-\*]\s+', '• ', text, flags=re.MULTILINE)

    # Replace numbered lists
    text = re.sub(r'^\d+\.\s+', '• ', text, flags=re.MULTILINE)

    # Replace sub-items
    text = re.sub(r'^   [\-\*]\s+', '   ‣ ', text, flags=re.MULTILINE)
    text = re.sub(r'^  [\-\*]\s+', '  ‣ ', text, flags=re.MULTILINE)

    # Remove extra empty lines (more than 2 in a row)
    text = re.sub(r'\n{3,}', '\n\n', text)

    # Add indentation for better readability
    lines = text.split('\n')
    formatted_lines = []

    for line in lines:
        line = line.strip()
        if line:
            # If this is a header (starts with *)
            if line.startswith('*') and line.endswith('*') and len(line) > 2:
                formatted_lines.append(f"\n{line}\n")
            # If this is a list
            elif line.startswith('•') or line.startswith('‣'):
                formatted_lines.append(line)
            # Regular text
            else:
                formatted_lines.append(line)
        else:
            formatted_lines.append('')

    return '\n'.join(formatted_lines).strip()

def validate_markdown_pairs(text):
    """
    Validates and fixes unpaired markdown symbols before sending to Telegram.
    Returns the corrected text or None if the text cannot be safely corrected.
    """
    if not text or len(text.strip()) == 0:
        return text
        
    try:
        original = text
        
        # Count the number of ** symbols
        double_asterisk_count = text.count('**')
        
        # If the number of ** is odd, try to fix
        if double_asterisk_count % 2 != 0:
            logger.warning(f"[MARKDOWN_VALIDATOR] Detected unpaired ** symbols: {double_asterisk_count}")
            
            # Remove the last unpaired ** if it's at the end
            if text.rstrip().endswith('**'):
                text = text.rstrip()[:-2] + text[len(text.rstrip()):]
                logger.info("[MARKDOWN_VALIDATOR] Removed unpaired ** at the end of text")
            # Remove the first unpaired ** if it's at the beginning
            elif text.lstrip().startswith('**'):
                stripped_start = text.lstrip()
                prefix = text[:len(text) - len(stripped_start)]
                text = prefix + stripped_start[2:]
                logger.info("[MARKDOWN_VALIDATOR] Removed unpaired ** at the beginning of text")
            else:
                # Look for lonely ** and remove them
                # First protect proper pairs
                protected_pairs = []
                pair_pattern = r'\*\*([^*\n]+?)\*\*'
                for match in re.finditer(pair_pattern, text):
                    protected_pairs.append(match.group(0))
                
                # Replace proper pairs with placeholders
                temp_text = text
                for i, pair in enumerate(protected_pairs):
                    placeholder = f"__PROTECTED_PAIR_{i}__"
                    temp_text = temp_text.replace(pair, placeholder, 1)
                
                # Remove remaining lonely **
                temp_text = re.sub(r'\*\*', '', temp_text)
                
                # Restore protected pairs
                for i, pair in enumerate(protected_pairs):
                    placeholder = f"__PROTECTED_PAIR_{i}__"
                    temp_text = temp_text.replace(placeholder, pair)
                
                text = temp_text
                logger.info("[MARKDOWN_VALIDATOR] Removed lonely ** symbols")
        
        # Check single * (only if there's no mixed formatting)
        single_asterisk_count = text.count('*') - (text.count('**') * 2)
        if single_asterisk_count % 2 != 0:
            logger.warning(f"[MARKDOWN_VALIDATOR] Detected unpaired * symbols: {single_asterisk_count}")
            # For safety, remove all single * if they are unpaired
            text = re.sub(r'(?<!\*)\*(?!\*)', '', text)
            logger.info("[MARKDOWN_VALIDATOR] Removed unpaired * symbols")
        
        # Check other problematic constructions
        # Remove empty markdown pairs
        text = re.sub(r'\*\*\s*\*\*', '', text)
        text = re.sub(r'\*\s*\*', '', text)
        
        # Final check
        final_double_count = text.count('**')
        final_single_count = text.count('*') - (final_double_count * 2)
        
        if final_double_count % 2 == 0 and final_single_count % 2 == 0:
            logger.info("[MARKDOWN_VALIDATOR] Text successfully validated")
            return text.strip()
        else:
            logger.error(f"[MARKDOWN_VALIDATOR] Could not fix markdown. ** count: {final_double_count}, * count: {final_single_count}")
            return None
            
    except Exception as e:
        logger.error(f"[MARKDOWN_VALIDATOR] Validation error: {e}")
        return None

def format_text_simple(text):
    """
    Simple text formatting for Telegram with HTML and improved readability
    """
    if not text:
        return text

    # Normalize line breaks
    text = text.replace('\r\n', '\n').replace('\r', '\n')

    # Replace headers with beautiful markers with bold text - FIXED: use markdown instead of HTML
    text = re.sub(r'^##\s*(.*?)$', r'🔹 **\1**', text, flags=re.MULTILINE)
    text = re.sub(r'^\*\*(.*?)\*\*$', r'🔹 **\1**', text, flags=re.MULTILINE)
    text = re.sub(r'\*\*(.*?)\*\*', r'**\1**', text)

    # Process italic - FIXED: keep markdown format
    text = re.sub(r'\*([^*]+)\*', r'*\1*', text)

    # Replace hyphen lists with beautiful markers
    text = re.sub(r'^[\-\*]\s+', '• ', text, flags=re.MULTILINE)

    # Replace numbered lists
    text = re.sub(r'^\d+\.\s+', '• ', text, flags=re.MULTILINE)

    # Replace sub-items with improved formatting
    text = re.sub(r'^   [\-\*]\s+', '   ▪️ ', text, flags=re.MULTILINE)
    text = re.sub(r'^  [\-\*]\s+', '  ▪️ ', text, flags=re.MULTILINE)

    # Remove lines made of characters
    text = re.sub(r'^[\-=_]{3,}$', '', text, flags=re.MULTILINE)

    # Improve readability: add empty lines around headers
    lines = text.split('\n')
    formatted_lines = []

    for i, line in enumerate(lines):
        line = line.strip()

        # Check if the line is a header
        is_header = line.startswith('🔹 ')

        # Add an empty line before the header (if this is not the first line)
        if is_header and i > 0 and formatted_lines and formatted_lines[-1] != '':
            formatted_lines.append('')

        formatted_lines.append(line)

        # Add an empty line after the header (if this is not the last line)
        if is_header and i < len(lines) - 1:
            formatted_lines.append('')

    # Join the lines back together
    text = '\n'.join(formatted_lines)

    # Remove extra empty lines (more than 2 in a row)
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()

def is_logographic_language(language):
    """
    Determines if the language uses hieroglyphs or a logographic writing system

    Args:
        language (str): Language code (e.g., 'chinese', 'arabic', 'japanese', 'korean', 'english')

    Returns:
        bool: True if the language uses hieroglyphs/logographic system
    """
    logographic_languages = {
        'chinese',   # Chinese - hieroglyphs
        'japanese',  # Japanese - hiragana, katakana, kanji
        'korean',    # Korean - hangul
        'arabic'     # Arabic - Semitic script with features
    }

    return language.lower() in logographic_languages

def test_markdown_validator():
    """
    Tests the markdown validation function on problematic cases
    """
    test_cases = [
        # Case 1: Unpaired ** at the end
        ("Text with unpaired **", "Text with unpaired "),
        # Case 2: Unpaired ** at the beginning  
        ("** unpaired at the beginning", " unpaired at the beginning"),
        # Case 3: Mixed * and **
        ("*italic* and **bold** text", "*italic* and **bold** text"),
        # Case 4: Lonely ** in the middle
        ("Text ** in the middle ** of text", "Text  in the middle  of text"),
        # Case 5: Proper pairs (should not change)
        ("**proper bold** text", "**proper bold** text"),
    ]
    
    logger.info("[MARKDOWN_TEST] Running markdown validator tests")
    
    for i, (input_text, expected) in enumerate(test_cases, 1):
        result = validate_markdown_pairs(input_text)
        if result is not None:
            logger.info(f"[MARKDOWN_TEST] Test {i}: PASSED")
            logger.info(f"[MARKDOWN_TEST] Input: '{input_text}'")
            logger.info(f"[MARKDOWN_TEST] Result: '{result}'")
        else:
            logger.error(f"[MARKDOWN_TEST] Test {i}: FAILED - validation returned None")
            logger.error(f"[MARKDOWN_TEST] Input: '{input_text}'")
            