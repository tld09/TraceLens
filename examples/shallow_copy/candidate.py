from tracelens import checkpoint

source = [[1, 2]]
result = source.copy()
source[0].clear()
checkpoint("done", watch={"result": result})
print(result)
