"""Preserve Python 3.10 strict-zip semantics in the local Python 3.9 audit runtime."""
from itertools import zip_longest


def strict_zip(*values, strict=False):
    if not strict:
        yield from zip(*values)
        return
    sentinel=object()
    for row in zip_longest(*values,fillvalue=sentinel):
        if any(item is sentinel for item in row):
            raise ValueError('zip arguments have different lengths')
        yield row
