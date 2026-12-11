import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text, create_engine
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

DOCUMENTS_DIR = Path(__file__).resolve().parents[2]
FRONTEND_DIR = DOCUMENTS_DIR / "restaurant-frontend"
load_dotenv(FRONTEND_DIR / ".env.local")

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'restaurant.db').as_posix()}")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class Restaurant(Base):
    __tablename__ = "restaurants"

    slug = Column(String(100), primary_key=True)
    name = Column(String(160), nullable=False)
    tagline = Column(String(300), nullable=False, default="")
    ordering_modes = Column(JSON, nullable=False, default=list)


class MenuCategory(Base):
    __tablename__ = "menu_categories"

    id = Column(String(40), primary_key=True)
    restaurant_slug = Column(String(100), ForeignKey("restaurants.slug"), nullable=False, index=True)
    name = Column(String(100), nullable=False)


class MenuItem(Base):
    __tablename__ = "menu_items"

    id = Column(String(40), primary_key=True)
    category_id = Column(String(40), ForeignKey("menu_categories.id"), nullable=False, index=True)
    kind = Column(String(20), nullable=False, default="dish")
    serves = Column(String(10), nullable=True)
    name = Column(String(160), nullable=False)
    description = Column(Text, nullable=False, default="")
    price_kes = Column(Integer, nullable=False)
    image_url = Column(Text, nullable=True)
    available = Column(Boolean, nullable=False, default=True)
    dietary = Column(JSON, nullable=False, default=list)
    allergens = Column(JSON, nullable=False, default=list)


class Order(Base):
    __tablename__ = "orders"

    id = Column(String(40), primary_key=True)
    restaurant_slug = Column(String(100), ForeignKey("restaurants.slug"), nullable=False, index=True)
    mode = Column(String(30), nullable=False)
    table = Column(String(30), nullable=False, default="")
    notes = Column(Text, nullable=False, default="")
    total_kes = Column(Integer, nullable=False)
    status = Column(String(30), nullable=False, default="new", index=True)
    placed_at = Column(DateTime, nullable=False, index=True)
    lines = relationship("OrderLine", cascade="all, delete-orphan", back_populates="order")


class OrderLine(Base):
    __tablename__ = "order_lines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(40), ForeignKey("orders.id"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    qty = Column(Integer, nullable=False)
    price_kes = Column(Integer, nullable=False)
    order = relationship("Order", back_populates="lines")


class Customer(Base):
    __tablename__ = "customers"

    id = Column(String(40), primary_key=True)
    name = Column(String(120), nullable=False, default="")
    phone = Column(String(40), nullable=False, unique=True, index=True)
    email = Column(String(254), nullable=False, default="")
    birthday = Column(String(10), nullable=False, default="")
    first_visit = Column(String(10), nullable=False, default="")
    last_visit = Column(String(10), nullable=False, default="")
    visits = Column(Integer, nullable=False, default=0)
    spend_kes = Column(Integer, nullable=False, default=0)
    favourites = Column(JSON, nullable=False, default=list)
    points = Column(Integer, nullable=False, default=0)
    marketing_consent = Column(Boolean, nullable=False, default=False)
    segment = Column(String(20), nullable=False, default="new")


class QrCode(Base):
    __tablename__ = "qr_codes"

    id = Column(String(40), primary_key=True)
    label = Column(String(120), nullable=False)
    type = Column(String(20), nullable=False)
    path = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False)


class Review(Base):
    __tablename__ = "reviews"

    id = Column(String(40), primary_key=True)
    restaurant_slug = Column(String(100), nullable=False, index=True)
    name = Column(String(80), nullable=False, default="")
    rating = Column(Integer, nullable=False)
    comment = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, index=True)


class SupportTicket(Base):
    __tablename__ = "support_tickets"

    reference = Column(String(40), primary_key=True)
    audience = Column(String(20), nullable=False)
    topic = Column(String(120), nullable=False)
    name = Column(String(120), nullable=False, default="")
    contact = Column(String(254), nullable=False)
    message = Column(Text, nullable=False)
    table_number = Column(String(30), nullable=False, default="")
    context = Column(String(200), nullable=False, default="")
    received_at = Column(DateTime, nullable=False)


class OwnerAccount(Base):
    __tablename__ = "owner_accounts"

    id = Column(Integer, primary_key=True, default=1)
    email = Column(String(254), nullable=False, unique=True)
    password_hash = Column(String(300), nullable=False)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
