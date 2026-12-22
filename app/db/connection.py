from psycopg_pool import pool
import os

conninfo = "dbname=pynative_db " \
            "user=postgres" \
            "password=admin" \
            "host=localhost" \
            "port=5432"

def get_connection():
    conn = pool.AsyncConnectionPool(conninfo, min_size=1, max_size=5)
    conn.wait()
    return conn


