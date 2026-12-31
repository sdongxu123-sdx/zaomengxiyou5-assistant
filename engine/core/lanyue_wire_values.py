"""Exact non-negative integer wire values. Never coerce booleans, floats or arbitrary text."""
import re


def wire_uint(value, minimum=0, maximum=9007199254740991):
    if type(value) is str and len(value)<=16 and re.fullmatch(r"0|[1-9][0-9]*",value):
        value=int(value)
    if type(value) is not int or not minimum<=value<=maximum:
        return None
    return value


def wire_id_matches(value, expected):
    return type(expected) is int and expected>0 and wire_uint(value,1)==expected
