import os
import time

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

database_url = os.environ["SUPABASE_DATABASE_URL"]

engine = create_engine(
    database_url,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 10}
)

try:
    start_time = time.perf_counter()

    with engine.connect() as conn:

        result = conn.execute(
            text("SELECT NOW()")
        )

        print("Database connection successful")
        print("Server time:", result.scalar())

        elapsed = (
            time.perf_counter() - start_time
        ) * 1000

        print(f"Connection latency: {elapsed:.2f} ms")

except Exception as e:

    print("Database connection failed")
    print(type(e).__name__)
    print(str(e))

finally:
    engine.dispose()