import os

class Settings:
    DATABASE_URL: str = os.environ.get("DATABASE_URL", "sqlite:///./store_intelligence.db")
    LAYOUT_FILE_PATH: str = os.environ.get("LAYOUT_FILE_PATH", "store_layout.json")
    POS_FILE_PATH: str = os.environ.get("POS_FILE_PATH", "pos_transactions.csv")

settings = Settings()
