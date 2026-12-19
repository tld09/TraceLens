from tracelens import checkpoint

source = [[1, 2]]
result = [row.copy() for row in source]
source[0].clear()
checkpoint("done", watch={"result": result})
print(result)
