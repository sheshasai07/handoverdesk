"""Run with: python -m app.db.init_db (from backend/)."""

from .connection import connect, initialize_schema


def main():
    connection = connect()
    try:
        initialize_schema(connection)
    finally:
        connection.close()


if __name__ == "__main__":
    main()
