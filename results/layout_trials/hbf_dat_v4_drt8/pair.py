"""Combine the two independent single-net detours with clean local checks."""
from pass2 import attempt
from power import bypass
from selected import create
from pathlib import Path
import sys


def reroute(name, body):
    return attempt(name, body) if name == 'net21600' else bypass(name, body)


if __name__ == '__main__':
    create(*map(Path, sys.argv[1:]), reroute)
