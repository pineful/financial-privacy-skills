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
    yield "생일 쿠폰 1234\n56장 발급", "1234\n56장", True
    yield "뒷자리 확인\n1\n2\n3 단계 진행", "1\n2\n3 단계 진행", True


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



def indexed_multi_line_layouts():
    """Frozen fragmented and reversed synthetic fields from the v33 review."""
    records = (("상담 A", "910908", "1735922"), ("상담 B", "511219", "5778778"),
               ("상담 C", "780214", "1985476"))
    gap = ("입금 1,345,000원", "입금 1,345,000원", "승인 3456791", "상담 메모")
    for separator in ("\n", "\r\n", "\r"):
        # Keep this long three-person case independent of the shorter K+L cases.
        yield "long_group_opposite_side", separator.join(
            [f"{label} 생년월일 {birth}" for label, birth, _ in records]
            + list(gap) + [f"{label} 뒷자리 {rear}" for label, _, rear in records]
        ), tuple(value for _, birth, rear in records for value in (birth, rear))

        for selected in (records[:2], records):
            yield "rear_fields_first", separator.join(
                [f"{label} 뒷자리 {rear}" for label, _, rear in selected]
                + ["재통화 예정", "출금 2,345,678원", "승인 3456791"]
                + [f"{label} 생년월일 {birth}" for label, birth, _ in selected]
            ), tuple(value for _, birth, rear in selected for value in (birth, rear))

        birth = "740310"
        for parts in (("1", "2", "54882"), ("125", "4", "882"),
                      ("12", "54", "8", "82")):
            value = separator.join(parts)
            yield "several_rear_fragments", separator.join(
                (f"생년월일 {birth}", f"뒷자리 {value} (끝)")
            ), (birth, value)

        rear = "5977261"
        for left, right in (("76", "0919"), ("7609", "19")):
            value = separator.join((left, right))
            yield "split_birth_field", separator.join(
                (f"생년월일 {value}", "입금 1,200,000원", "승인 3456789", f"뒷자리 {rear}")
            ), (value, rear)

        yield "complete_birth_before_numbered_line", separator.join(
            ("출생일 76.09.13", "1) 서류 확인", "입금 1,200,000원",
             "승인 3456791", "상담 메모", "끝 7자리,1-356780")
        ), ("76.09.13", "1-356780")


def hyphenated_and_roster_layouts():
    """Cross-platform wraps and labelled rosters beyond the short distance."""
    records = (
        ("670114", "2123048"), ("780216", "1452093"),
        ("690408", "2593074"), ("810619", "1342075"),
        ("720325", "2715026"), ("830726", "1826057"),
        ("740827", "2637081"), ("850929", "1943062"),
    )
    separators = ("\n", "\r\n", "\r")
    birth, rear = "740310", "1572863"
    for dash, width, separator in product(("-", "‐", "‑", "–", "—"), (2, 4), separators):
        wrapped = rear[:width] + dash + separator + "  " + rear[width:]
        yield "hyphenated_rear", separator.join(
            (f"생년월일 {birth}", f"뒷자리 {wrapped} (이어서)")
        ), (birth, wrapped)

    for count, notes, separator in product((7, 8), (6, 7), separators):
        selected = records[:count]
        lines = ([f"생년월일 {birth}" for birth, _ in selected] + ["비고"] * notes
                 + [f"뒷자리 {rear}" for _, rear in selected])
        yield "extended_labelled_roster", separator.join(lines), tuple(
            value for pair in selected for value in pair
        )


def long_business_controls():
    for separator in ("\n", "\r\n", "\r"):
        for births, label in (
            (("760229",), "뒷자리"),
            (("760229", "670114"), "카드 뒷자리"),
            # With only notes across the long gap, do not infer a roster.
            (("760229", "670114"), "뒷자리"),
        ):
            value = "7340286"
            note = separator.join([f"생년월일 {birth}" for birth in births]
                                  + ["업무 메모"] * 14 + [f"{label} {value}"])
            yield note, value, True
        yield separator.join(("메모 뒷자리 2510-", "985 전달")), (
            "2510-" + separator + "985"), True
