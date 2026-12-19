from tracelens import checkpoint

def consume(result):
    temporary = result.copy()
    temporary.clear()

result = [1, 2]
consume(result)
checkpoint("done", watch={"result": result})
print(result)
