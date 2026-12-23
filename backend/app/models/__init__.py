"""Register all SQLAlchemy models so Base.metadata knows about every table."""

from app.models.audit import ChatMessage, ChatSession, EvalResult, EvalRun, GuardrailEvent
from app.models.catalog import Dish, Restaurant
from app.models.order import Cart, CartItem, Order, OrderConfirmation, OrderEvent, OrderItem
from app.models.user import RefreshToken, User

__all__ = [
    "User",
    "RefreshToken",
    "Restaurant",
    "Dish",
    "Cart",
    "CartItem",
    "OrderConfirmation",
    "Order",
    "OrderItem",
    "OrderEvent",
    "ChatSession",
    "ChatMessage",
    "GuardrailEvent",
    "EvalRun",
    "EvalResult",
]
