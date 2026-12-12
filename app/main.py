import os
import re
import secrets
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from sqlalchemy import func, inspect, text
from sqlalchemy.orm import Session, joinedload

from .database import (
    Base,
    Customer,
    MenuCategory,
    MenuItem,
    Order,
    OrderLine,
    OwnerAccount,
    QrCode,
    Restaurant,
    Review,
    SessionLocal,
    SupportTicket,
    engine,
    get_db,
)
from .schemas import (
    CategoryCreate,
    CategoryOut,
    CategoryPresetRequest,
    CategorySelectionRequest,
    CategorySuggestionsOut,
    CategoryUpdate,
    CustomerCreate,
    CustomerOut,
    MenuItemCreate,
    MenuItemOut,
    MenuItemPatch,
    MenuOut,
    OrderCreate,
    OrderOut,
    OrderStatusUpdate,
    OwnerAccountOut,
    OwnerAccountUpdate,
    OwnerLogin,
    OwnerLoginOut,
    QrCodeCreate,
    QrCodeOut,
    ReviewCreate,
    ReviewOut,
    StatsOut,
    SupportTicketCreate,
)
from .security import (
    create_session_token,
    hash_password,
    session_secret,
    verify_password,
    verify_session_token,
)

DEFAULT_RESTAURANT_SLUG = "lakeside-kitchen"
IS_PRODUCTION = os.getenv("APP_ENV", "development").lower() == "production"
BUSINESS_TIMEZONE = ZoneInfo(os.getenv("BUSINESS_TIMEZONE", "Africa/Nairobi"))
RECOMMENDED_MENU_CATEGORIES = (
    "Breakfast & Brunch",
    "Starters & Soups",
    "Salads",
    "Kenyan Favourites",
    "Swahili & Coastal",
    "Grills & Nyama Choma",
    "Mains",
    "Burgers & Sandwiches",
    "Pizza & Pasta",
    "Sides",
    "Kids Menu",
    "Desserts & Bakery",
    "Coffee & Tea",
    "Fresh Juices & Soft Drinks",
    "Cocktails & Bar",
    "Offers & Sharing Platters",
)
MENU_CATEGORY_PRESETS = {
    "cafe": (
        "Breakfast & Brunch",
        "Starters & Soups",
        "Salads",
        "Burgers & Sandwiches",
        "Pizza & Pasta",
        "Desserts & Bakery",
        "Coffee & Tea",
        "Fresh Juices & Soft Drinks",
    ),
    "kenyan": (
        "Breakfast & Brunch",
        "Kenyan Favourites",
        "Swahili & Coastal",
        "Grills & Nyama Choma",
        "Sides",
        "Fresh Juices & Soft Drinks",
        "Offers & Sharing Platters",
    ),
    "grill": (
        "Starters & Soups",
        "Grills & Nyama Choma",
        "Burgers & Sandwiches",
        "Sides",
        "Offers & Sharing Platters",
        "Fresh Juices & Soft Drinks",
    ),
    "full-service": RECOMMENDED_MENU_CATEGORIES,
}

app = FastAPI(
    title="Restaurant Platform API",
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None if IS_PRODUCTION else "/redoc",
)


def business_today() -> date:
    return datetime.now(BUSINESS_TIMEZONE).date()


def business_day_utc_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=BUSINESS_TIMEZONE)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=BUSINESS_TIMEZONE)
    return (
        start.astimezone(timezone.utc).replace(tzinfo=None),
        end.astimezone(timezone.utc).replace(tzinfo=None),
    )


def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)
    menu_item_columns = {column["name"] for column in inspect(engine).get_columns("menu_items")}
    with engine.begin() as connection:
        if "kind" not in menu_item_columns:
            connection.execute(
                text("ALTER TABLE menu_items ADD COLUMN kind VARCHAR(20) NOT NULL DEFAULT 'dish'")
            )
        if "serves" not in menu_item_columns:
            connection.execute(text("ALTER TABLE menu_items ADD COLUMN serves VARCHAR(10)"))
    session_secret()
    db = SessionLocal()
    try:
        restaurant = db.get(Restaurant, DEFAULT_RESTAURANT_SLUG)
        if restaurant is None:
            restaurant_name = os.getenv("RESTAURANT_NAME", "Lakeside Kitchen").strip()
            db.add(
                Restaurant(
                    slug=DEFAULT_RESTAURANT_SLUG,
                    name=restaurant_name or "Lakeside Kitchen",
                    tagline=os.getenv("RESTAURANT_TAGLINE", "").strip(),
                    ordering_modes=["dine-in", "takeaway"],
                )
            )

        owner = db.query(OwnerAccount).first()
        if owner is None:
            email = os.getenv("OWNER_EMAIL", "").strip().lower()
            password = os.getenv("OWNER_PASSWORD", "")
            minimum_length = 12 if IS_PRODUCTION else 8
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(password) < minimum_length:
                raise RuntimeError(
                    f"Set a valid OWNER_EMAIL and an OWNER_PASSWORD (at least {minimum_length} characters) before starting the API."
                )
            db.add(
                OwnerAccount(
                    email=email,
                    password_hash=hash_password(password),
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
                )
            )
        db.commit()
    finally:
        db.close()


@app.on_event("startup")
def startup() -> None:
    initialize_database()


def require_owner(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> OwnerAccount:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token or not verify_session_token(token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to continue.")
    owner = db.query(OwnerAccount).first()
    if owner is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Owner account is not configured.")
    return owner


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/menu/{slug}", response_model=MenuOut)
def get_menu(slug: str, db: Session = Depends(get_db)) -> dict:
    restaurant = db.get(Restaurant, slug)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    categories = (
        db.query(MenuCategory)
        .filter(MenuCategory.restaurant_slug == slug)
        .order_by(MenuCategory.name)
        .all()
    )
    category_ids = [category.id for category in categories]
    items = (
        db.query(MenuItem).filter(MenuItem.category_id.in_(category_ids)).order_by(MenuItem.name).all()
        if category_ids
        else []
    )
    return {"restaurant": restaurant, "categories": categories, "items": items}


@app.post("/api/menu/categories", response_model=CategoryOut, status_code=201)
def create_category(
    body: CategoryCreate,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> MenuCategory:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Give the category a name.")
    duplicate = (
        db.query(MenuCategory)
        .filter(
            MenuCategory.restaurant_slug == DEFAULT_RESTAURANT_SLUG,
            func.lower(MenuCategory.name) == name.lower(),
        )
        .first()
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="That category already exists.")
    category = MenuCategory(id=uuid4().hex, restaurant_slug=DEFAULT_RESTAURANT_SLUG, name=name)
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


@app.post("/api/menu/categories/select", response_model=CategorySuggestionsOut)
def add_selected_categories(
    body: CategorySelectionRequest,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> dict:
    names: dict[str, str] = {}
    for value in body.names:
        name = value.strip()
        if not name:
            continue
        if len(name) > 100:
            raise HTTPException(status_code=400, detail="Category names must be 100 characters or fewer.")
        names.setdefault(name.casefold(), name)
    if not names:
        raise HTTPException(status_code=400, detail="Select at least one category.")

    current = (
        db.query(MenuCategory)
        .filter(MenuCategory.restaurant_slug == DEFAULT_RESTAURANT_SLUG)
        .all()
    )
    existing_names = {category.name.strip().casefold() for category in current}
    additions = [
        MenuCategory(id=uuid4().hex, restaurant_slug=DEFAULT_RESTAURANT_SLUG, name=name)
        for normalized_name, name in names.items()
        if normalized_name not in existing_names
    ]
    db.add_all(additions)
    db.commit()
    categories = (
        db.query(MenuCategory)
        .filter(MenuCategory.restaurant_slug == DEFAULT_RESTAURANT_SLUG)
        .order_by(MenuCategory.name)
        .all()
    )
    return {"added": len(additions), "categories": categories}


@app.patch("/api/menu/categories/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: str,
    body: CategoryUpdate,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> MenuCategory:
    category = db.get(MenuCategory, category_id)
    if category is None or category.restaurant_slug != DEFAULT_RESTAURANT_SLUG:
        raise HTTPException(status_code=404, detail="Category not found.")
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Give the category a name.")
    duplicate = (
        db.query(MenuCategory)
        .filter(
            MenuCategory.restaurant_slug == DEFAULT_RESTAURANT_SLUG,
            MenuCategory.id != category_id,
            func.lower(MenuCategory.name) == name.lower(),
        )
        .first()
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="That category already exists.")
    category.name = name
    db.commit()
    db.refresh(category)
    return category


@app.post("/api/menu/categories/recommended", response_model=CategorySuggestionsOut)
def add_recommended_categories(
    body: CategoryPresetRequest,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> dict:
    current = (
        db.query(MenuCategory)
        .filter(MenuCategory.restaurant_slug == DEFAULT_RESTAURANT_SLUG)
        .all()
    )
    existing_names = {category.name.strip().casefold() for category in current}
    additions = [
        MenuCategory(id=uuid4().hex, restaurant_slug=DEFAULT_RESTAURANT_SLUG, name=name)
        for name in MENU_CATEGORY_PRESETS[body.preset]
        if name.casefold() not in existing_names
    ]
    db.add_all(additions)
    db.commit()
    categories = (
        db.query(MenuCategory)
        .filter(MenuCategory.restaurant_slug == DEFAULT_RESTAURANT_SLUG)
        .order_by(MenuCategory.name)
        .all()
    )
    return {"added": len(additions), "categories": categories}


@app.post("/api/menu/items", response_model=MenuItemOut, status_code=201)
def create_menu_item(
    body: MenuItemCreate,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> MenuItem:
    category = db.get(MenuCategory, body.category_id)
    if category is None or category.restaurant_slug != DEFAULT_RESTAURANT_SLUG:
        raise HTTPException(status_code=400, detail="Choose a valid category.")
    item = MenuItem(id=uuid4().hex, **body.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@app.patch("/api/menu/items/{item_id}", response_model=MenuItemOut)
def update_menu_item(
    item_id: str,
    body: MenuItemPatch,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> MenuItem:
    item = db.get(MenuItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Dish not found.")
    values = body.model_dump(exclude_unset=True)
    if "category_id" in values:
        category = db.get(MenuCategory, values["category_id"])
        if category is None or category.restaurant_slug != DEFAULT_RESTAURANT_SLUG:
            raise HTTPException(status_code=400, detail="Choose a valid category.")
    resulting_kind = values.get("kind", item.kind)
    resulting_serves = values.get("serves", item.serves)
    if resulting_kind == "offer" and resulting_serves is None:
        raise HTTPException(status_code=400, detail="Choose how many people this offer serves.")
    if resulting_kind == "dish":
        values["serves"] = None
    elif resulting_serves not in {"2", "3", "4+"}:
        raise HTTPException(status_code=400, detail="Choose an offer size of 2, 3 or 4+ people.")
    for key, value in values.items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return item


@app.delete("/api/menu/items/{item_id}", status_code=204)
def delete_menu_item(
    item_id: str,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> None:
    item = db.get(MenuItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Dish not found.")
    db.delete(item)
    db.commit()


@app.post("/api/orders", response_model=OrderOut, status_code=201)
def create_order(body: OrderCreate, db: Session = Depends(get_db)) -> Order:
    restaurant = db.get(Restaurant, body.restaurant)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    if body.mode not in restaurant.ordering_modes:
        raise HTTPException(status_code=400, detail="This ordering mode is not available.")

    order_lines: list[OrderLine] = []
    total = 0
    for line in body.lines:
        item = db.get(MenuItem, line.item_id)
        if item is None or not item.available:
            raise HTTPException(status_code=400, detail="A selected dish is unavailable.")
        order_lines.append(
            OrderLine(name=item.name, qty=line.qty, price_kes=item.price_kes)
        )
        total += item.price_kes * line.qty

    order = Order(
        id=f"LK-{uuid4().hex[:8].upper()}",
        restaurant_slug=body.restaurant,
        mode=body.mode,
        table=body.table,
        notes=body.notes,
        total_kes=total,
        status="new",
        placed_at=datetime.now(timezone.utc).replace(tzinfo=None),
        lines=order_lines,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


@app.get("/api/orders", response_model=list[OrderOut])
def list_orders(
    today: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> list[Order]:
    query = db.query(Order).options(joinedload(Order.lines))
    if today:
        start, end = business_day_utc_bounds(business_today())
        query = query.filter(Order.placed_at >= start, Order.placed_at < end)
    return query.order_by(Order.placed_at.desc()).all()


@app.patch("/api/orders/{order_id}/status", response_model=OrderOut)
def update_order_status(
    order_id: str,
    body: OrderStatusUpdate,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> Order:
    order = db.query(Order).options(joinedload(Order.lines)).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    order.status = body.status
    db.commit()
    db.refresh(order)
    return order


@app.get("/api/analytics/overview", response_model=StatsOut)
def get_analytics(
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> dict[str, int]:
    today = business_today().isoformat()
    start, end = business_day_utc_bounds(date.fromisoformat(today))
    orders = (
        db.query(Order)
        .filter(Order.placed_at >= start, Order.placed_at < end, Order.status != "cancelled")
        .all()
    )
    sales = sum(order.total_kes for order in orders)
    total_customers = db.query(func.count(Customer.id)).scalar() or 0
    customers_today = (
        db.query(func.count(Customer.id))
        .filter(Customer.last_visit == today)
        .scalar()
        or 0
    )
    new_customers = db.query(func.count(Customer.id)).filter(Customer.first_visit == today).scalar() or 0
    returning_customers = (
        db.query(func.count(Customer.id))
        .filter(Customer.last_visit == today, Customer.first_visit != today)
        .scalar()
        or 0
    )
    return {
        "sales_today_kes": sales,
        "orders_today": len(orders),
        "total_customers": total_customers,
        "customers_today": customers_today,
        "new_customers": new_customers,
        "returning_customers": returning_customers,
        "retention_rate": round(returning_customers * 100 / customers_today) if customers_today else 0,
        "average_order_kes": round(sales / len(orders)) if orders else 0,
    }


@app.get("/api/customers", response_model=list[CustomerOut])
def list_customers(
    today: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> list[Customer]:
    query = db.query(Customer)
    if today:
        query = query.filter(Customer.last_visit == business_today().isoformat())
    return query.order_by(Customer.name, Customer.phone).all()


@app.post("/api/customers", response_model=CustomerOut, status_code=201)
def save_customer(body: CustomerCreate, db: Session = Depends(get_db)) -> Customer:
    phone = re.sub(r"\s+", "", body.phone)
    if len(re.sub(r"\D", "", phone)) < 9:
        raise HTTPException(status_code=400, detail="Enter a valid phone number.")
    birthday = body.birthday.strip()
    if birthday:
        try:
            parsed_birthday = date.fromisoformat(birthday)
        except ValueError:
            raise HTTPException(status_code=400, detail="Enter a valid birthday.")
        if parsed_birthday > business_today():
            raise HTTPException(status_code=400, detail="Birthday cannot be in the future.")
    today = business_today().isoformat()
    customer = db.query(Customer).filter(Customer.phone == phone).first()
    if customer is None:
        customer = Customer(
            id=uuid4().hex,
            phone=phone,
            first_visit=today,
            last_visit=today,
            visits=0,
            spend_kes=0,
            points=0,
            favourites=[],
            segment="new",
        )
    customer.name = body.name.strip()
    customer.email = body.email.strip().lower()
    if birthday:
        customer.birthday = birthday
    customer.marketing_consent = body.marketing_consent
    if not customer.first_visit:
        customer.first_visit = today
    customer.last_visit = today
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


@app.get("/api/qr-codes", response_model=list[QrCodeOut])
def list_qr_codes(
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> list[QrCode]:
    return db.query(QrCode).order_by(QrCode.created_at.desc()).all()


@app.post("/api/qr-codes", response_model=QrCodeOut, status_code=201)
def create_qr_code(
    body: QrCodeCreate,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> QrCode:
    code = QrCode(
        id=uuid4().hex,
        label=body.label.strip(),
        type=body.type,
        path=body.path,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(code)
    db.commit()
    db.refresh(code)
    return code


@app.delete("/api/qr-codes/{code_id}", status_code=204)
def delete_qr_code(
    code_id: str,
    db: Session = Depends(get_db),
    _: OwnerAccount = Depends(require_owner),
) -> None:
    code = db.get(QrCode, code_id)
    if code is None:
        raise HTTPException(status_code=404, detail="QR code not found.")
    db.delete(code)
    db.commit()


@app.get("/api/reviews", response_model=list[ReviewOut])
def list_reviews(slug: str = Query(default=""), db: Session = Depends(get_db)) -> list[dict]:
    query = db.query(Review)
    if slug:
        query = query.filter(Review.restaurant_slug == slug)
    return [
        {
            "id": review.id,
            "slug": review.restaurant_slug,
            "name": review.name,
            "rating": review.rating,
            "comment": review.comment,
            "created_at": review.created_at,
        }
        for review in query.order_by(Review.created_at.desc()).all()
    ]


@app.post("/api/reviews", response_model=ReviewOut, status_code=201)
def create_review(body: ReviewCreate, db: Session = Depends(get_db)) -> dict:
    if db.get(Restaurant, body.slug) is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    review = Review(
        id=uuid4().hex,
        restaurant_slug=body.slug,
        name=body.name.strip(),
        rating=body.rating,
        comment=body.comment.strip(),
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    return {
        "id": review.id,
        "slug": review.restaurant_slug,
        "name": review.name,
        "rating": review.rating,
        "comment": review.comment,
        "created_at": review.created_at,
    }


@app.post("/api/support", status_code=201)
def create_support_ticket(body: SupportTicketCreate, db: Session = Depends(get_db)) -> dict[str, str]:
    reference = f"SUP-{secrets.token_hex(4).upper()}"
    ticket = SupportTicket(
        reference=reference,
        audience=body.audience,
        topic=body.topic.strip(),
        name=body.name.strip(),
        contact=body.contact.strip(),
        message=body.message.strip(),
        table_number=body.table_number.strip(),
        context=body.context.strip(),
        received_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(ticket)
    db.commit()
    return {"reference": reference}


@app.post("/api/owner/login", response_model=OwnerLoginOut)
def owner_login(body: OwnerLogin, db: Session = Depends(get_db)) -> dict[str, str]:
    owner = db.query(OwnerAccount).first()
    if owner is None:
        raise HTTPException(status_code=503, detail="Owner account is not configured.")
    if owner.email.lower() != body.email.strip().lower() or not verify_password(
        body.password, owner.password_hash
    ):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return {"access_token": create_session_token(), "token_type": "bearer"}


@app.get("/api/owner/account", response_model=OwnerAccountOut)
def get_owner_account(owner: OwnerAccount = Depends(require_owner)) -> OwnerAccount:
    return owner


@app.patch("/api/owner/account", response_model=OwnerAccountOut)
def update_owner_account(
    body: OwnerAccountUpdate,
    db: Session = Depends(get_db),
    owner: OwnerAccount = Depends(require_owner),
) -> OwnerAccount:
    if not verify_password(body.current_password, owner.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    if body.email is None and body.new_password is None:
        raise HTTPException(status_code=400, detail="Enter a new email or password.")

    if body.email is not None:
        email = body.email.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise HTTPException(status_code=400, detail="Enter a valid email address.")
        existing = db.query(OwnerAccount).filter(OwnerAccount.email == email, OwnerAccount.id != owner.id).first()
        if existing:
            raise HTTPException(status_code=409, detail="That email is already in use.")
        owner.email = email

    if body.new_password is not None:
        minimum_length = 12 if IS_PRODUCTION else 8
        if len(body.new_password) < minimum_length:
            raise HTTPException(
                status_code=400,
                detail=f"New password must be at least {minimum_length} characters.",
            )
        owner.password_hash = hash_password(body.new_password)

    owner.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    db.refresh(owner)
    return owner
