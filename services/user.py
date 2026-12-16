"""User model used by Flask-Login."""
from flask_login import UserMixin

from services import database


class User(UserMixin):
    def __init__(self, row):
        self.id = row["id"]
        self.name = row["name"]
        self.email = row["email"]
        self.created_at = row["created_at"]


def load_user(user_id):
    try:
        row = database.get_user_by_id(int(user_id))
    except (TypeError, ValueError):
        return None
    return User(row) if row else None
