import os

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, text

load_dotenv()


database_url = URL.create(
    drivername="postgresql+psycopg",
    username=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
    host=os.environ["DB_HOST"],
    port=int(os.environ["DB_PORT"]),
    database=os.environ["DB_NAME"],
)


engine = create_engine(database_url, pool_pre_ping=True)


def test_connection():
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))

        print(result.scalar_one())


if __name__ == "__main__":
    test_connection()
