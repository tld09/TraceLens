def empty(items: list[str]) -> int:
    items.clear()
    return len(items)

basket = ["apple", "orange"]
print(empty(basket))
