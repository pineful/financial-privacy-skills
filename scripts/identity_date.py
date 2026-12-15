"""Calendar evidence for Korean resident/foreign registration ID candidates.

This identifies plausible shapes, not issued identities. Do not use a
checksum or a maximum age to dismiss a possible identifier.
"""
from datetime import date
import unicodedata


def valid_date(year, month, day):
    try:
        date(int(year), int(month), int(day))
        return True
    except ValueError:
        return False


_CENTURIES = {c: century for century, codes in
              ((1800, '09'), (1900, '1256'), (2000, '3478'))
              for c in codes}
_UNKNOWN = '*xX●•'
LONG_FORM = r'\d{4}[-./－．]\d{2}[-./－．]\d{2}'


def date_shape(digits, code=None):
    """Accept compact YYMMDD or YYYYMMDD; constrain century if code is known."""
    if len(digits) not in (6, 8) or not digits.isdecimal():
        return False
    if code is not None and code.isdecimal():
        code = str(unicodedata.decimal(code))
    if code is not None and code not in _CENTURIES and code not in _UNKNOWN:
        return False
    year = int(digits[:-4])
    centuries = (_CENTURIES[code],) if code in _CENTURIES else (1800, 1900, 2000)
    if len(digits) == 8:
        return (code not in _CENTURIES or year // 100 * 100 == _CENTURIES[code]) and valid_date(
            year, digits[-4:-2], digits[-2:])
    return any(valid_date(base + year, digits[-4:-2], digits[-2:]) for base in centuries)

def birth_shape_for_new_inference(digits, code):
    """Reject future dates only for new, weak inference; preserve established checks."""
    if not date_shape(digits, code):
        return False
    if code not in _CENTURIES:
        return True
    year = (int(digits[:4]) if len(digits) == 8
            else _CENTURIES[code] + int(digits[:2]))
    return date(year, int(digits[-4:-2]), int(digits[-2:])) <= date.today()
