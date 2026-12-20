"""The fixed #988 body for the existing S3 setup/shell; never rewrite an arbitrary program."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def game():
    return (HERE / 'evidence/S4.vtl').read_bytes().decode('ascii')
