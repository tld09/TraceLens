from tracelens import checkpoint

score = 10
result = False
if score >= 10:
    result = True
checkpoint("done", watch={"result": result})
print(result)
