import os
from dotenv import load_dotenv

load_dotenv()

INSTAGRAM_USERNAME = os.getenv("INSTAGRAM_USERNAME", "")
INSTAGRAM_PASSWORD = os.getenv("INSTAGRAM_PASSWORD", "")
EVENT_MESSAGE = os.getenv("EVENT_MESSAGE", "Hey! You're invited to our upcoming event!")
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "100"))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "20"))
DELAY_MIN = int(os.getenv("DELAY_MIN", "30"))
DELAY_MAX = int(os.getenv("DELAY_MAX", "90"))
BATCH_BREAK_MIN = int(os.getenv("BATCH_BREAK_MIN", "300"))
BATCH_BREAK_MAX = int(os.getenv("BATCH_BREAK_MAX", "600"))
AUTH_STATE_DIR = "./auth_state"
SENT_LOG_FILE = "./sent_log.json"
