"""Source for the shard migration exercise."""
def start(i, n, k):
    return i * (n // k)


def bounds(i, n, k):
    return start(i,n,k), (start(i+1,n,k) if i+1<k else n)
