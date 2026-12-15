from sqlalchemy import text

from db.session import engine


def check_database() -> None:
    with engine.connect() as connection:
        result = connection.execute(text("SELECT current_database()"))

        print("Database:", result.scalar_one())

        result = connection.execute(text("SELECT 1"))

        print("Connection test:", result.scalar_one())

        result = connection.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        )

        print("pgvector version:", result.scalar_one())


if __name__ == "__main__":
    try:
        check_database()
        print("Database connection successful.")
    finally:
        engine.dispose()
