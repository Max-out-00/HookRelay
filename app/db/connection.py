import os
from psycopg_pool import AsyncConnectionPool
from dotenv import load_dotenv

load_dotenv()

pool = AsyncConnectionPool(os.environ["DATABASE_URL"], open=False)
