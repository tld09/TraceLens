from tracelens import checkpoint

result = sum([1, 2, 3])
checkpoint("done", watch={"result": result})
print(result)
