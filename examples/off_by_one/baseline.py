from tracelens import checkpoint

result = 0
for i in range(4):
    result += 1
checkpoint("done", watch={"result": result})
print(result)
