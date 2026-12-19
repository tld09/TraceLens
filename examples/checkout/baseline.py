from dataclasses import dataclass

from tracelens import checkpoint


@dataclass
class Cart:
    items: list[str]


@dataclass
class Receipt:
    items: list[str]


def checkout(cart: Cart) -> Receipt:
    checkpoint("checkout.started")
    receipt = Receipt(items=cart.items.copy())
    checkpoint("receipt.created")
    cart.items.clear()
    checkpoint("cart.cleared")
    return receipt


def test_checkout_preserves_receipt() -> None:
    cart = Cart(items=["apple", "orange"])
    receipt = checkout(cart)

    assert cart.items == []
    assert receipt.items == ["apple", "orange"]


if __name__ == "__main__":
    test_checkout_preserves_receipt()
