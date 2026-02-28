import os
from dotenv import load_dotenv

load_dotenv()

# Bot Configuration
BT = os.getenv('BT')
DB_URL = os.getenv('DB_URL')
CHANNEL_ID = str(os.getenv('CHANNEL_ID'))
CHANNEL_ID_2 = str(os.getenv('CHANNEL_ID_2'))
ENABLE_CHANNEL_SUBSCRIPTION_CHECK = os.getenv('ENABLE_CHANNEL_SUBSCRIPTION_CHECK', 'true').lower() in ('1', 'true', 'yes', 'y', 'on')
ADMIN_ID = int(os.getenv('ADMIN_ID', 0))
MOD_ID = int(os.getenv('MOD_ID', 0))
ADMIN_IDS = [ADMIN_ID, MOD_ID]
REQUIRED_INVITES = int(os.getenv('REQUIRED_INVITES', 1))
CONVERSATION_TIMEOUT = int(os.getenv('CONVERSATION_TIMEOUT', 300))

# API Keys
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
LLM7_API_KEY = os.getenv('LLM7_API_KEY')
GROQ_API_KEY = os.getenv('GROQ_API_KEY')
LLM7_API_KEY = os.getenv('LLM7_API_KEY')
CLOUDFLARE_ACCOUNT_ID = os.getenv('CLOUDFLARE_ACCOUNT_ID')
CLOUDFLARE_API_KEY = os.getenv('CLOUDFLARE_API_TOKEN')

# Payments
PAYMENT_PROVIDER_TOKEN = os.getenv('PAYMENT_PROVIDER_TOKEN')

# External Services
NETLIFY_BASE_URL = "https://aiteachers.netlify.app"
CLOUDFLARE_WORKERS = {
    'bot-lesson-plan': 'https://bot-lesson-plan.syysyy33.workers.dev',
    'bot-images': 'https://bot-images.syysyy33.workers.dev',
    'bot-moderation': 'https://bot-moderation.syysyy33.workers.dev'
}

# Limits and Tariffs
INITIAL_FREE_GENERATIONS = 3
BASIC_GENERATIONS = 8
STANDARD_GENERATIONS = 16
PREMIUM_GENERATIONS = 25

BASIC_IMAGES = 4
STANDARD_IMAGES = 8
PREMIUM_IMAGES = 15

# Images Configuration
IMAGES_FOLDER = 'images'
if not os.path.exists(IMAGES_FOLDER):
    os.makedirs(IMAGES_FOLDER)
