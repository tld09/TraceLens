from tracelens import checkpoint

result = 1
result += 1
checkpoint("done", watch={"result": result})
print(result)
