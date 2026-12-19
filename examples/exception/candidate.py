from tracelens import checkpoint

result = 1 / 0
checkpoint("done", watch={"result": result})
print(result)
