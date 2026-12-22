from connection import get_connection

CLAIM_SQL = """ """

INSERT_SQL = """ """


async def claim_next_event(conn):
    cur = await conn.execute(CLAIM_SQL)
    return await cur.fetchone()  


async def insert_endpoint(url, secret):

    