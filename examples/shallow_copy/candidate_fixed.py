from copy import deepcopy

from tracelens import checkpoint

source = [[1, 2]]
result = deepcopy(source)
source[0].clear()
checkpoint("done", watch={"result": result})
print(result)
