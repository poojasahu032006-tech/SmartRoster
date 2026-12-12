"""Shared Flask extensions initialized lazily by the application factory."""

from flask_sqlalchemy import SQLAlchemy
from marshmallow import ValidationError

db = SQLAlchemy()

__all__ = ["db", "ValidationError"]
