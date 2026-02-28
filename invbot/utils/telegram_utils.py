import logging
from typing import Optional
import re
from telegram import Message
from telegram.error import BadRequest
from ..utils.database import Session
from ..models.user import User

logger = logging.getLogger(__name__)


async def send_long_message(bot, chat_id: int, text: str, max_length: int = 3800):
    """
    Sends a long message with Markdown formatting, splitting it into parts if necessary
    """
    # Apply HTML tag cleaning, but keep Markdown
    formatted_text = format_text_for_telegram(text)

    if len(formatted_text) <= max_length:
        try:
            # Validate markdown before sending
            validated_text = validate_markdown_pairs(formatted_text)
            if validated_text is not None:
                await bot.send_message(chat_id=chat_id, text=validated_text, parse_mode='Markdown')
            else:
                # If validation failed, send without markdown
                logger.warning("[MARKDOWN_VALIDATOR] Message validation failed, sending without markdown")
                await bot.send_message(chat_id=chat_id, text=formatted_text)
        except Exception as e:
            logger.error(f"Error sending message with markdown: {e}")

            # Check if this is an entity parsing error
            if "Can't parse entities" in str(e):
                logger.info("Entity parsing error detected, cleaning from HTML tags")
                try:
                    # Clean from HTML tags and send as plain text
                    cleaned_text = clean_html_tags(text)
                    await bot.send_message(chat_id=chat_id, text=cleaned_text)
                    return
                except Exception as e_clean:
                    logger.error(f"Error sending cleaned message: {e_clean}")

                    # If HTML cleaning didn't help and this is also an entity parsing error, try cleaning markdown
                    if "Can't parse entities" in str(e_clean):
                        logger.info("HTML cleaning didn't help, additionally clean from markdown symbols")
                        try:
                            # Clean from markdown symbols and send as plain text
                            markdown_cleaned_text = clean_markdown_symbols(cleaned_text)
                            await bot.send_message(chat_id=chat_id, text=markdown_cleaned_text)
                            return
                        except Exception as e_markdown:
                            logger.error(f"Error sending message after markdown cleaning: {e_markdown}")

            # If not a parsing error or cleaning didn't help, try simple formatting
            try:
                simple_text = format_text_simple(text)
                await bot.send_message(chat_id=chat_id, text=simple_text)
            except Exception as e2:
                logger.error(f"Error sending simple message: {e2}")
                await bot.send_message(chat_id=chat_id, text="❌ An error occurred while sending the result.")
        return

    # Split text into parts
    parts = []
    current_part = ""

    # Account for space for part prefix (approximately 50 characters with reserve)
    effective_max_length = max_length - 50

    # Split by paragraphs
    paragraphs = formatted_text.split('\n\n')

    for paragraph in paragraphs:
        # If adding this paragraph exceeds the limit
        if len(current_part) + len(paragraph) + 2 > effective_max_length:
            if current_part:
                parts.append(current_part.strip())
                current_part = paragraph
            else:
                # If one paragraph is too long, split it by sentences
                sentences = paragraph.split('. ')
                for sentence in sentences:
                    if len(current_part) + len(sentence) + 2 > effective_max_length:
                        if current_part:
                            parts.append(current_part.strip())
                            current_part = sentence
                        else:
                            # If one sentence is too long, truncate
                            parts.append(sentence[:effective_max_length-3] + "...")
                    else:
                        current_part += sentence + ". " if sentence != sentences[-1] else sentence
        else:
            current_part += "\n\n" + paragraph if current_part else paragraph

    if current_part:
        parts.append(current_part.strip())

    # Send parts
    for i, part in enumerate(parts):
        try:
            prefix = f"📄 Part {i+1}/{len(parts)}:\n\n" if len(parts) > 1 else ""
            final_text = prefix + part

            # Additional length check before sending
            if len(final_text) > 4096:
                logger.warning(f"Part {i+1} is still too long ({len(final_text)} characters), truncating")
                # Truncate accounting for prefix
                max_part_length = 4096 - len(prefix) - 10  # 10 characters reserve
                truncated_part = part[:max_part_length] + "..."
                final_text = prefix + truncated_part

            # Validate markdown before sending
            validated_text = validate_markdown_pairs(final_text)
            if validated_text is not None:
                await bot.send_message(chat_id=chat_id, text=validated_text, parse_mode='Markdown')
            else:
                # If validation failed, send without markdown
                logger.warning(f"[MARKDOWN_VALIDATOR] Validation of part {i+1} failed, sending without markdown")
                await bot.send_message(chat_id=chat_id, text=final_text)
        except Exception as e:
            logger.error(f"Error sending part {i+1} with markdown: {e}")

            # Additional logging for debugging
            if "byte offset" in str(e):
                # Extract byte number from error
                import re as re_debug
                offset_match = re_debug.search(r'byte offset (\d+)', str(e))
                if offset_match:
                    byte_offset = int(offset_match.group(1))
                    logger.error(f"[MARKDOWN_DEBUG] Error at byte {byte_offset} in part {i+1}")
                    # Show context around the problematic location
                    if byte_offset < len(final_text):
                        start = max(0, byte_offset - 50)
                        end = min(len(final_text), byte_offset + 50)
                        context = final_text[start:end]
                        logger.error(f"[MARKDOWN_DEBUG] Context: ...{context}...")

            # Check if this is an entity parsing error
            if "Can't parse entities" in str(e):
                logger.info(f"Entity parsing error detected in part {i+1}, cleaning from HTML tags")
                try:
                    # Clean from HTML tags and send as plain text
                    cleaned_part = clean_html_tags(part)
                    prefix = f"📄 Part {i+1}/{len(parts)}:\n\n" if len(parts) > 1 else ""
                    final_text = prefix + cleaned_part

                    # Additional length check for cleaned text
                    if len(final_text) > 4096:
                        logger.warning(f"Cleaned part {i+1} is still too long ({len(final_text)} characters), truncating")
                        max_part_length = 4096 - len(prefix) - 10
                        truncated_part = cleaned_part[:max_part_length] + "..."
                        final_text = prefix + truncated_part

                    await bot.send_message(chat_id=chat_id, text=final_text)
                    continue  # Move to the next part
                except Exception as e_clean:
                    logger.error(f"Error sending cleaned part {i+1}: {e_clean}")

                    # If HTML cleaning didn't help and this is also an entity parsing error, try cleaning markdown
                    if "Can't parse entities" in str(e_clean):
                        logger.info(f"HTML cleaning of part {i+1} didn't help, additionally clean from markdown symbols")
                        try:
                            # Clean from markdown symbols and send as plain text
                            markdown_cleaned_part = clean_markdown_symbols(cleaned_part)
                            prefix = f"📄 Part {i+1}/{len(parts)}:\n\n" if len(parts) > 1 else ""
                            final_text = prefix + markdown_cleaned_part

                            # Additional length check for text after markdown cleaning
                            if len(final_text) > 4096:
                                logger.warning(f"Part {i+1} after markdown cleaning is still too long ({len(final_text)} characters), truncating")
                                max_part_length = 4096 - len(prefix) - 10
                                truncated_part = markdown_cleaned_part[:max_part_length] + "..."
                                final_text = prefix + truncated_part

                            await bot.send_message(chat_id=chat_id, text=final_text)
                            continue  # Move to the next part
                        except Exception as e_markdown:
                            logger.error(f"Error sending part {i+1} after markdown cleaning: {e_markdown}")

            # If not a parsing error or cleaning didn't help, try simple formatting
            try:
                simple_part = format_text_simple(part)
                prefix = f"📄 Part {i+1}/{len(parts)}:\n\n" if len(parts) > 1 else ""
                final_text = prefix + simple_part

                # Additional length check for simple text
                if len(final_text) > 4096:
                    logger.warning(f"Simple part {i+1} is still too long ({len(final_text)} characters), truncating")
                    max_part_length = 4096 - len(prefix) - 10
                    truncated_part = simple_part[:max_part_length] + "..."
                    final_text = prefix + truncated_part

                await bot.send_message(chat_id=chat_id, text=final_text)
            except Exception as e2:
                logger.error(f"Error sending simple part {i+1}: {e2}")
                # As a last resort, send as a file
                try:
                    import tempfile
                    import os
                    with tempfile.NamedTemporaryFile(mode='w+', encoding='utf-8', suffix='.txt', delete=False) as temp_file:
                        temp_file.write(f"Part {i+1}/{len(parts)}:\n\n{part}")
                        temp_file.flush()
                        await bot.send_document(
                            chat_id=chat_id,
                            document=open(temp_file.name, 'rb'),
                            filename=f"part_{i+1}.txt",
                            caption=f"Part {i+1}/{len(parts)} (file)"
                        )
                    os.unlink(temp_file.name)
                except Exception as e3:
                    logger.error(f"Error sending part {i+1} as file: {e3}")
                    await bot.send_message(chat_id=chat_id, text=f"❌ Error sending part {i+1}")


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


def clean_html_tags(text):
    """
    Cleans HTML tags from text, leaving only clean text
    """
    if not text:
        return text

    # Remove all HTML tags
    text = re.sub(r'<[^>]*>', '', text)
    text = re.sub(r'<[^>]*$', '', text)  # Remove unclosed tags at the end
    text = re.sub(r'^[^<]*>', '', text)  # Remove closing tags at the beginning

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


async def safe_edit_message_text(query, text, reply_markup=None, parse_mode=None):
    """
    Safely edits message text with error handling
    """
    try:
        # If parse_mode is not specified, use HTML by default
        if parse_mode is None:
            parse_mode = 'HTML'
        return await query.edit_message_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except BadRequest as e:
        if str(e).startswith("Message is not modified"):
            # Ignore this error
            return query.message
        else:
            # If this is another BadRequest error, log it
            logger.warning(f"BadRequest error in safe_edit_message_text: {e}")
            return None
    except Exception as e:
        # Log all other exceptions
        logger.exception(f"Exception in safe_edit_message_text: {e}")
        return None


async def safe_edit_or_send_message(context, update, text, reply_markup=None, delete_user_message=False):
    """
    Safely edits existing message or sends new one if editing fails
    """
    last_bot_message_id = context.user_data.get('last_bot_message_id')
    logger.info(f"[SAFE_EDIT] last_bot_message_id: {last_bot_message_id}")

    # Delete user message if required
    if delete_user_message and update.message:
        try:
            await context.bot.delete_message(
                chat_id=update.effective_chat.id,
                message_id=update.message.message_id
            )
            logger.info(f"[SAFE_EDIT] Deleted user message")
        except Exception as e:
            logger.warning(f"[SAFE_EDIT] Failed to delete user message: {e}")

    # Try to edit existing message
    if last_bot_message_id:
        try:
            logger.info(f"[SAFE_EDIT] Trying to edit message {last_bot_message_id}")
            message = await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=last_bot_message_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            logger.info(f"[SAFE_EDIT] Successfully edited message")
            return message
        except BadRequest as e:
            logger.error(f"[SAFE_EDIT] Editing error: {e}")

            # If message not found, try to find last bot message in chat
            if "Message to edit not found" in str(e) or "Message_id_invalid" in str(e):
                try:
                    # Get last messages from chat
                    chat_id = update.effective_chat.id

                    # Find last message from bot (simple way)
                    # Try to edit messages with IDs close to current
                    current_msg_id = update.message.message_id if update.message else last_bot_message_id

                    for offset in range(1, 10):  # Check 9 previous messages
                        try_msg_id = current_msg_id - offset
                        try:
                            message = await context.bot.edit_message_text(
                                chat_id=chat_id,
                                message_id=try_msg_id,
                                text=text,
                                reply_markup=reply_markup,
                                parse_mode='HTML'
                            )
                            logger.info(f"[SAFE_EDIT] Found and edited message {try_msg_id}")
                            context.user_data['last_bot_message_id'] = try_msg_id
                            return message
                        except:
                            continue

                    logger.warning(f"[SAFE_EDIT] Could not find message to edit")
                except Exception as e2:
                    logger.error(f"[SAFE_EDIT] Message search error: {e2}")

    # If all editing attempts failed, create new message as last resort
    logger.warning(f"[SAFE_EDIT] Creating new message as last resort")
    message = await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=text,
        reply_markup=reply_markup,
        parse_mode='HTML'
    )
    logger.info(f"[SAFE_EDIT] Created new message {message.message_id}")
    return message