from tracelens import checkpoint


def accumulate() -> int:
    result = 0
    for i in range(300):
        result += i
        if i % 50 == 0:
            checkpoint("tick", watch={"result": result})
    return result


print(accumulate())
