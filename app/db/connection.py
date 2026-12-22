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
    conn.execute("IF NOT EXIST CREATE ENDPOINTS(ID BIGINT PRIMARY KEY , URL TEXT , SECRET TEXT , IS_ACTIVE BOOLEAN, CREATED_AT TIMESTAMP)")
    conn.execute("IF NOT EXIST CREATE EVENTS(ID UUID PRIMARY KEY , ENDPOINT_ID BIGINT , EVENT_TYPE TEXT , PAYLOAD jsonb , STATUS TEXT , ATTEMPTS INT , NEXT_RUN_AT TIMESTAMP , LEASE_UNTIL TIMESTAMP , CREATED_AT TIMESTAMP, ENDPOINT_ID REFERENCES ENDPOINTS(ID))")
    conn.execute("IF NOT EXIST CREATE ATTEMPTS(ID BIGINT PRIMARY KEY, EVENT_ID UUID , STATUS_CODE INT , ERROR TEXT , DURATION_MS INT , CREATED_AT TIMESTAMP, EVENT_ID REFERENCES EVENTS(ID))")
    return conn


