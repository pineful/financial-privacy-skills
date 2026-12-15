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
    yield "메모 뒷자리 5850\n916 (이어서)", "5850\n916", True
    yield "업무 메모 뒤 3자리 456\n7890123", "456\n7890123", True


def multi_record_and_wrapped_layouts():
    """Grouped record fields and wrapped labelled values must all be covered."""
    records = (("상담 A", "061102", "7091322"), ("상담 B", "671109", "2890724"),
               ("상담 C", "780214", "1985476"))
    for count, row, separator in product(
        (2, 3), ("서류 확인", "입금 1,345,000원", "승인 3456791"),
        ("\n", "\r\n", "\r"),
    ):
        selected = records[:count]
        lines = ([f"{label} 생년월일 {birth}" for label, birth, _ in selected]
                 + [row, "상담 메모"]
                 + [f"{label} 뒷자리 {rear}" for label, _, rear in selected])
        yield "grouped_records", separator.join(lines), tuple(
            v for _, birth, rear in selected for v in (birth, rear)
        )

    birth, rear = "730117", "2850916"
    for width, label, separator in product(
        (2, 3, 4, 5), ("뒷자리", "뒤 7자리", "back:"), ("\n", "\r\n", "\r")
    ):
        a, b = rear[:width], rear[width:]
        yield "wrapped_rear", separator.join(
            (f"생년월일 {birth}", f"{label} {a}", f"  {b} (이어서)")
        ), (birth, a + separator + "  " + b)
