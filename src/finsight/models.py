"""Core data models and exceptions for FinSight Studio."""

from datetime import datetime


class UnsupportedStatementError(ValueError):
    """Raised when an input PDF statement does not match any supported issuer format."""


class Transaction:
    """Represents a standardized transaction record parsed from bank or credit statements."""

    def __init__(
        self,
        date: datetime | None = None,
        description: str = "",
        points: int = 0,
        amount: float = 0.0,
        card: str = "Unknown",
        account_type: str = "credit",
    ) -> None:
        self.date: datetime = date or datetime(1970, 1, 1)
        self.description: str = description
        self.points: int = points
        self.amount: float = amount
        self.card: str = card
        self.account_type: str = account_type
        self.balance: float | None = None

    def __repr__(self) -> str:
        return (
            f"Transaction(date={self.date.strftime('%Y-%m-%d %H:%M')}, "
            f"description={self.description!r}, points={self.points}, "
            f"amount={self.amount}, card={self.card!r}, "
            f"account_type={self.account_type!r})"
        )
