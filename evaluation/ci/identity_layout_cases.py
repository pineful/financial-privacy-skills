"""Frozen synthetic memo layouts, independent of the rolling seed generator."""

from itertools import product


def protected_layouts():
    # Explicit factors keep every documented field category in CI.
    paired_fields = (
        ("870925", "2320008"),
        ("87/09/25", "2320008"),
        ("87/09/25", "6-245789"),
        ("04/08/21", "7-245789"),
        ("04/08/21", "8-245789"),
    )
    intervening = (
        ("note", "서류 확인"),
        ("labelled_amount", "입금 1,345,000원"),
        ("currency_amount", "₩1,345,000"),
        ("approval_number", "승인 3456791"),
        ("extension_number", "내선 4567912"),
    )
    for (birth, rear), (kind, row), separator, padding in product(
        paired_fields, intervening, ("\n", "\r\n", "\r"), (1, 4)
    ):
        lines = [f"생년월일 {birth}", row, *(["상담 메모"] * padding),
                 f"뒷부분 {rear}"]
        yield kind, separator.join(lines), (birth, rear)


def ordinary_layouts():
    yield "방문일 25/11/21 / 접수번호 4182709", "4182709", False
    yield "가입일 251128 / 상품코드 1234567AB", "1234567AB", True
    yield "청구금액 500,000원 / 잔금 1,234,567원", "1,234,567원", True
