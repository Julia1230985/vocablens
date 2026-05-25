from datetime import date, timedelta
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from app import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.String(10), default=lambda: date.today().isoformat())

    words = db.relationship("Word", backref="owner", lazy="dynamic", cascade="all,delete-orphan")
    sentences = db.relationship("StandaloneSentence", backref="owner", lazy="dynamic", cascade="all,delete-orphan")
    clusters = db.relationship("Cluster", backref="owner", lazy="dynamic", cascade="all,delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Word(db.Model):
    __tablename__ = "words"
    __table_args__ = (
        db.UniqueConstraint("user_id", "word", name="uq_user_word"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    word = db.Column(db.String(100), nullable=False)
    definition_zh = db.Column(db.Text, nullable=False, default="")
    definition_en = db.Column(db.Text, nullable=False, default="")
    phonetic = db.Column(db.String(100), nullable=False, default="")
    context = db.Column(db.Text, default="")
    category = db.Column(db.String(50), default="Other")
    created_at = db.Column(db.String(10), nullable=False)
    review_count = db.Column(db.Integer, default=0)
    last_reviewed = db.Column(db.String(10))
    next_review = db.Column(db.String(10), nullable=False)

    example_sentences = db.relationship("Sentence", backref="word", lazy="dynamic", cascade="all,delete-orphan")
    palace_position = db.relationship("PalacePosition", backref="word", uselist=False, cascade="all,delete-orphan")


class Sentence(db.Model):
    __tablename__ = "sentences"

    id = db.Column(db.Integer, primary_key=True)
    word_id = db.Column(db.Integer, db.ForeignKey("words.id", ondelete="CASCADE"), nullable=False, index=True)
    sentence = db.Column(db.Text, nullable=False)
    added_at = db.Column(db.String(10), nullable=False)


class StandaloneSentence(db.Model):
    __tablename__ = "standalone_sentences"
    __table_args__ = (
        db.UniqueConstraint("user_id", "text", name="uq_user_sentence"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    text = db.Column(db.Text, nullable=False)
    translation = db.Column(db.Text, nullable=False, default="")
    structure = db.Column(db.Text, nullable=False, default="")
    context = db.Column(db.Text, default="")
    created_at = db.Column(db.String(10), nullable=False)


class Cluster(db.Model):
    __tablename__ = "clusters"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    emoji = db.Column(db.String(10), default="")
    color = db.Column(db.String(20), default="#FFD6E0")
    position = db.Column(db.Integer, default=0)
    created_at = db.Column(db.String(10), nullable=False)

    items = db.relationship("ClusterItem", backref="cluster", lazy="dynamic", cascade="all,delete-orphan")


class ClusterItem(db.Model):
    __tablename__ = "cluster_items"
    __table_args__ = (
        db.UniqueConstraint("cluster_id", "item_type", "item_id", name="uq_cluster_item"),
    )

    id = db.Column(db.Integer, primary_key=True)
    cluster_id = db.Column(db.Integer, db.ForeignKey("clusters.id", ondelete="CASCADE"), nullable=False, index=True)
    item_type = db.Column(db.String(10), nullable=False)  # 'word' or 'sentence'
    item_id = db.Column(db.Integer, nullable=False)
    position = db.Column(db.Integer, default=0)
    added_at = db.Column(db.String(10), nullable=False)


class PalacePosition(db.Model):
    __tablename__ = "palace_positions"

    word_id = db.Column(db.Integer, db.ForeignKey("words.id", ondelete="CASCADE"), primary_key=True)
    x = db.Column(db.Float, nullable=False, default=50)
    y = db.Column(db.Float, nullable=False, default=50)
    updated_at = db.Column(db.String(10), nullable=False)


class DictEntry(db.Model):
    """Shared ECDICT lookup table - not user-scoped."""
    __tablename__ = "dict_entries"

    id = db.Column(db.Integer, primary_key=True)
    word = db.Column(db.String(100), nullable=False, unique=True, index=True)
    phonetic = db.Column(db.String(200), default="")
    definition_en = db.Column(db.Text, default="")
    definition_zh = db.Column(db.Text, default="")
    tag = db.Column(db.String(50), default="")  # frequency tag (zk/gk/cet4/cet6/...)
