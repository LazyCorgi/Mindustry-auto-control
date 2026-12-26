from .grid import xy


def cores(o):
    return {
        xy(b): b["health"]
        for b in o["structures"]
        if b["team"] != o["team"] and b["block"].startswith("core-")
    }
