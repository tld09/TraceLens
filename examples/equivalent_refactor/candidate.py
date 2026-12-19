from tracelens import checkpoint

def total(values):
    return sum(values)

result = total([1, 2, 3])
checkpoint("done", watch={"result": result})
print(result)
