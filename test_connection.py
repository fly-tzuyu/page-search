
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

try:
    conn = psycopg.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        connect_timeout=10,
    )

    print("Database connected successfully!")

    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                current_database(),
                current_user,
                version();
        """)

        result = cur.fetchone()

        print(f"Database : {result[0]}")
        print(f"User     : {result[1]}")
        print(f"Version  : {result[2]}")

        cur.execute("""
            SELECT COUNT(*)
            FROM book_page_embeddings;
        """)

        print(f"Embedding rows: {cur.fetchone()[0]}")

    conn.close()
    print("Connection closed.")

except Exception as e:
    print(f"Connection failed: {e}")
