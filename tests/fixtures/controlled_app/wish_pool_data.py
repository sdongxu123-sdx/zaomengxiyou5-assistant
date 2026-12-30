"""Tests-only dependency placeholder for the audited wish helper bundle.

The real edition ships static pool tables in this module. The controlled
adapter only reads live period identifiers from the server and never selects
from these tables; the fake run helper therefore needs no pool definitions.
"""

POOL_DATA = {}
