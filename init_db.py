"""Local dev helper: initialize DB and run migrations.

Usage:
    python init_db.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from app import create_app, db

app = create_app()

with app.app_context():
    db.create_all()
    print("Database tables created.")
    print(f"Using: {app.config['SQLALCHEMY_DATABASE_URI']}")
