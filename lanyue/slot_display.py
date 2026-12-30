"""Human-facing save-slot numbering.

The game protocol, saved account files, API payloads and runner arguments use
zero-based indexes 0..7.  Only labels shown to the player are shifted to 1..8.
Keep this conversion at display boundaries; never rewrite protocol values.
"""

from __future__ import annotations


def display_slot(slot):
    """Return the 1..8 label for a validated protocol slot index."""
    if type(slot) is not int or not 0 <= slot <= 7:
        raise ValueError("protocol slot index must be an integer from 0 to 7")
    return slot + 1


def slot_label(slot):
    """Return the canonical Chinese human-facing label."""
    return f"存档 {display_slot(slot)}"
