from tracelens import checkpoint

result = 1 / 1
checkpoint("done", watch={"result": result})
print(result)
