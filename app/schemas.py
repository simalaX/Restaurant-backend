from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(part.title() for part in rest)


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class RestaurantOut(ApiModel):
    slug: str
    name: str
    tagline: str
    ordering_modes: list[str]


class CategoryCreate(ApiModel):
    name: str = Field(min_length=1, max_length=100)


class CategoryUpdate(ApiModel):
    name: str = Field(min_length=1, max_length=100)


class CategorySelectionRequest(ApiModel):
    names: list[str] = Field(min_length=1, max_length=100)


class CategoryOut(ApiModel):
    id: str
    name: str


class CategorySuggestionsOut(ApiModel):
    added: int
    categories: list[CategoryOut]


class CategoryPresetRequest(ApiModel):
    preset: Literal["cafe", "kenyan", "grill", "full-service"]


class MenuItemCreate(ApiModel):
    category_id: str
    kind: Literal["dish", "offer"] = "dish"
    serves: Literal["2", "3", "4+"] | None = None
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    price_kes: int = Field(gt=0)
    image_url: str | None = None
    available: bool = True
    dietary: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_offer_size(self):
        if self.kind == "offer" and self.serves is None:
            raise ValueError("Choose how many people this offer serves.")
        if self.kind == "dish" and self.serves is not None:
            raise ValueError("Only table offers can specify a serving size.")
        return self


class MenuItemPatch(ApiModel):
    category_id: str | None = None
    kind: Literal["dish", "offer"] | None = None
    serves: Literal["2", "3", "4+"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    price_kes: int | None = Field(default=None, gt=0)
    image_url: str | None = None
    available: bool | None = None
    dietary: list[str] | None = None
    allergens: list[str] | None = None


class MenuItemOut(ApiModel):
    id: str
    category_id: str
    kind: Literal["dish", "offer"]
    serves: Literal["2", "3", "4+"] | None
    name: str
    description: str
    price_kes: int
    image_url: str | None = None
    available: bool
    dietary: list[str]
    allergens: list[str]


class MenuOut(ApiModel):
    restaurant: RestaurantOut
    categories: list[CategoryOut]
    items: list[MenuItemOut]


class OrderLineCreate(ApiModel):
    item_id: str
    qty: int = Field(gt=0, le=50)


class OrderCreate(ApiModel):
    restaurant: str = Field(min_length=1, max_length=100)
    mode: Literal["dine-in", "takeaway", "delivery"]
    table: str = Field(default="", max_length=30)
    notes: str = Field(default="", max_length=2000)
    lines: list[OrderLineCreate] = Field(min_length=1)


class OrderStatusUpdate(ApiModel):
    status: Literal["new", "accepted", "preparing", "ready", "completed", "cancelled"]


class OrderLineOut(ApiModel):
    name: str
    qty: int
    price_kes: int


class OrderOut(ApiModel):
    id: str
    mode: str
    table: str
    notes: str
    lines: list[OrderLineOut]
    total_kes: int
    status: str
    placed_at: datetime


class StatsOut(ApiModel):
    sales_today_kes: int
    orders_today: int
    total_customers: int
    customers_today: int
    new_customers: int
    returning_customers: int
    retention_rate: int
    average_order_kes: int


class CustomerCreate(ApiModel):
    name: str = Field(default="", max_length=120)
    phone: str = Field(min_length=9, max_length=40)
    email: str = Field(default="", max_length=254)
    birthday: str = Field(default="", max_length=10)
    marketing_consent: bool = False


class CustomerOut(ApiModel):
    id: str
    name: str
    phone: str
    email: str
    birthday: str
    first_visit: str
    last_visit: str
    visits: int
    spend_kes: int
    favourites: list[str]
    points: int
    marketing_consent: bool
    segment: str


class QrCodeCreate(ApiModel):
    label: str = Field(min_length=1, max_length=120)
    type: Literal["restaurant", "table", "campaign"]
    path: str = Field(min_length=1, max_length=500)


class QrCodeOut(ApiModel):
    id: str
    label: str
    type: str
    path: str
    created_at: datetime


class ReviewCreate(ApiModel):
    slug: str = Field(min_length=1, max_length=100)
    name: str = Field(default="", max_length=80)
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=5, max_length=1000)


class ReviewOut(ApiModel):
    id: str
    slug: str
    name: str
    rating: int
    comment: str
    created_at: datetime


class SupportTicketCreate(ApiModel):
    audience: Literal["guest", "owner"]
    topic: str = Field(min_length=1, max_length=120)
    name: str = Field(default="", max_length=120)
    contact: str = Field(min_length=1, max_length=254)
    message: str = Field(min_length=10, max_length=1000)
    table_number: str = Field(default="", max_length=30)
    context: str = Field(default="", max_length=200)


class OwnerLogin(ApiModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class OwnerLoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class OwnerAccountOut(ApiModel):
    email: str


class OwnerAccountUpdate(ApiModel):
    current_password: str = Field(min_length=1, max_length=256)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    new_password: str | None = Field(default=None, min_length=8, max_length=256)
