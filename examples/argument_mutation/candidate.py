from tracelens import checkpoint

def consume(result):
    temporary = result.copy()
    result.clear()

result = [1, 2]
consume(result)
checkpoint("done", watch={"result": result})
print(result)
