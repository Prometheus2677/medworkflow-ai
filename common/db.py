import time

import psycopg2
from pgvector.psycopg2 import register_vector


def get_connection(settings, retries: int = 5, delay: float = 2.0) -> psycopg2.extensions.connection:
    """Connect to PostgreSQL with retries."""
    last_error = None
    for attempt in range(retries):
        try:
            conn = psycopg2.connect(
                host=settings.postgres_host,
                port=settings.postgres_port,
                dbname=settings.postgres_db,
                user=settings.postgres_user,
                password=settings.postgres_password,
            )
            try:
                register_vector(conn)
            except psycopg2.ProgrammingError:
                conn.close()
                raise
            return conn
        except (psycopg2.OperationalError, psycopg2.ProgrammingError) as exc:
            last_error = exc
            if attempt < retries - 1:
                print(f"Attempt {attempt + 1} failed, retrying in {delay}s...")
                time.sleep(delay)
    raise Exception(f"Failed to connect to PostgreSQL after {retries} attempts: {last_error}")
