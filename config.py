import os


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "local-dev-only-change-in-prod")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///vocablens.db"
    )
    # Render uses postgres:// but SQLAlchemy 1.4+ requires postgresql://
    if SQLALCHEMY_DATABASE_URI.startswith("postgres://"):
        SQLALCHEMY_DATABASE_URI = SQLALCHEMY_DATABASE_URI.replace(
            "postgres://", "postgresql://", 1
        )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("DATABASE_URL", "").startswith("postgres")
    ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

    # Spaced repetition intervals (days)
    REVIEW_INTERVALS = [1, 7, 7, 7]
