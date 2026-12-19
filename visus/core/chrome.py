"""Hand Chrome two inherited anonymous pipes, never a debugging port."""
import os
import sys

if __name__ == "__main__":
    os.dup2(0, 3)
    os.dup2(1, 4)
    with open(os.devnull, "r+") as null:
        os.dup2(null.fileno(), 0)
        os.dup2(null.fileno(), 1)
    os.execvp("google-chrome-stable", ["google-chrome-stable", "--remote-debugging-pipe", *sys.argv[1:]])
