import hashlib
import hmac
import os
from dotenv import load_dotenv

load_dotenv()

SECRET = os.environ["SECRET_KEY"]

