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


def leading_hyphen_and_column_layouts():
    """Freeze independent synthetic coverage for wraps, long rows and dates."""
    separators = ("\n", "\r\n", "\r")
    for dash, width, separator in product(("-", "‐", "‑", "–", "—"), (2, 5), separators):
        birth, rear = "760919", "2351224"
        wrapped = rear[:width] + separator + "  " + dash + rear[width:]
        yield "leading_hyphen", separator.join(
            (f"생년월일 {birth}", "상담 확인", f"뒷자리 {wrapped} (이어서)")
        ), (birth, wrapped)

    dates = ("670114", "780216", "690408", "810619", "720325", "830726", "740827")
    rears = ("2123048", "1452093", "2593074", "1342075", "2715026", "1826057", "2637081")
    for count, separator in product((6, 7), separators):
        rows = [f"생년월일 {x}   (상담 기록은 검토 담당자가 내부에서 다시 대조할 예정입니다)"
                for x in dates[:count]]
        rows += [f"뒷자리 {x}   (서류 원본은 창구에서만 별도로 점검하여 보관할 예정입니다)"
                 for x in rears[:count]]
        yield "long_roster_rows", separator.join(rows), dates[:count] + rears[:count]

    expanded = tuple("19" + x for x in dates)
    for (header, values, rear), separator in product(
        (("생년월일", dates, ()), ("생년월일:", expanded, ()),
         ("DOB :", dates, ("뒷자리", "2123048"))), separators
    ):
        yield "birth_column_header", separator.join((header,) + values + rear), (
            values + rear[1:]
        )


def column_business_controls():
    """A birth header applies only to its consecutive bare numeric rows."""
    dates = ("760919", "710101", "740306", "730209", "650625")
    for separator in ("\n", "\r\n", "\r"):
        for header in ("가입일", "생년월일 확인 건수"):
            yield separator.join((header, *dates)), dates[-1], True
        for stop in ("", "업무 기록 구분"):
            note = separator.join(("생년월일:", *dates[:4], stop, "업무 메모 확인", dates[-1]))
            yield note, dates[-1], True
        yield separator.join(("잔액 2510", "-985원 차감")), (
            "2510" + separator + "-985원"), True
        yield separator.join(("업무 메모 뒷자리 2510", "-985 전달")), (
            "2510" + separator + "-985"), True


def spaced_and_formatted_birth_columns():
    """Synthetic birth columns with spacing, names and formatted dates."""
    dates = ("670114", "780216", "690408", "810619", "720325", "830726")
    rears = ("2123048", "1452093", "2593074", "1342075", "2715026", "1826057")
    names = ("홍길동", "김하나", "박누리", "최가람", "이나래", "정하늘")
    for separator in ("\n", "\r\n", "\r"):
        for blanks in ("", " \t"):
            rows = ["생년월일"]
            for value in dates:
                rows.extend((blanks, value))
            rows.append("뒷자리")
            for value in rears:
                rows.extend((blanks, value))
            yield "spaced_birth_and_rear_columns", separator.join(rows), dates + rears
        named = tuple(f"{name} {date}" for name, date in zip(names, dates))
        for with_rears in (False, True):
            rear_rows = ("뒷자리", *(f"{name} {rear}" for name, rear in zip(names, rears))) if with_rears else ()
            yield "named_birth_column", separator.join(("생년월일", *named, *rear_rows)), (
                dates + rears if with_rears else dates
            )
        for mark in ("-", ".", "/", "ko"):
            formatted = tuple(
                f"19{x[:2]}년 {int(x[2:4])}월 {int(x[4:])}일" if mark == "ko"
                else mark.join(("19" + x[:2], x[2:4], x[4:])) for x in dates
            )
            yield "formatted_birth_column", separator.join(("생년월일:", *formatted)), formatted


def spaced_column_business_controls():
    """A spacer is not an unlimited bridge or a substitute for a birth header."""
    for separator in ("\n", "\r\n", "\r"):
        note = separator.join(("생년월일:", "670114", "780216", "690408", "810619",
                               "", " \t", "730915"))
        yield note, "730915", True
        for head, tail, value, blanks in (
            ("상담 251128 접수", "전표 3456789 처리", "3456789", 16),
            ("기준일 251128", "일련 번호 7340286", "7340286", 14),
            ("만기일", "1973-09-15", "1973-09-15", 2),
        ):
            yield separator.join([head] + [""] * blanks + [tail]), value, True


def structured_birth_column_layouts():
    """Cross format and spacing axes using synthetic values only."""
    raw_dates = ("670114", "780216", "690408", "810619", "720325", "830726")
    rears = ("2123048", "1452093", "2593074", "1342075", "2715026", "1826057")
    names = ("홍길동 고객님", "김하나님", "박누리 고객", "최가람", "이나래", "정하늘")
    for eol in ("\n", "\r\n", "\r"):
        for mark, blanks in product(("• ", "* ", "- ", "1) ", "1. ", ""), (0, 2)):
            marks = [f"{n}{mark[1:]}" if mark.startswith("1") else mark for n in range(1, 7)]
            gap = [""] * blanks
            rows = ["생년월일", *gap]
            for bullet, date in zip(marks, raw_dates):
                rows.extend((bullet + date, *gap))
            rows.extend(("뒷자리", *gap))
            for bullet, rear in zip(marks, rears):
                rows.extend((bullet + rear, *gap))
            yield "structured_list_pair", eol.join(rows), raw_dates + rears
        for head, fmt, trailing in product(
            ("생년월일(6자리)", "[생년월일]", "생년월일 목록", "DOB", "성명 / 생년월일"),
            ("short", ".", "-", "/", "ko"), (False, True)
        ):
            formatted = tuple(
                x if fmt == "short" else
                f"{x[:2]}년 {int(x[2:4])}월 {int(x[4:])}일" if fmt == "ko" else
                fmt.join((x[:2], x[2:4], x[4:])) for x in raw_dates
            )
            rows = [head]
            for i, (name, date) in enumerate(zip(names, formatted)):
                if trailing:
                    rows += ["", ""]
                mark = ("• " if i % 2 == 0 else "* ") if trailing else ""
                suffix = (" (본인 확인)" if i % 2 == 0 else " 재확인 필요") if trailing else ""
                rows.append(f"{mark}{name} {date}{suffix}")
            yield "structured_birth_decorations", eol.join(rows), formatted


def structured_birth_business_controls():
    """List decoration and a birth-related phrase alone don't imply a birth column."""
    for note, value in (
        ("1) 3456789 승인", "3456789"),
        ("2. 3456789 승인", "3456789"),
        ("• 7340286 계약 갱신", "7340286"),
        ("* 7340286 계약 갱신", "7340286"),
        ("1. 251128 접수", "251128"),
        ("생년월일 확인 건수\n1) 123456", "123456"),
        ("성명 생년월일 확인 여부\n• 123456 업무 건수", "123456"),
        ("가입일\n\n\n• 251128", "251128"),
        ("만기일\n\n\n• 1976-09-19", "1976-09-19"),
        ("거래번호\n1) 3456789 처리\n2) 3456790 처리", "3456790"),
        ("성명 / 가입일\n* 합성 251128", "251128"),
        ("생년월일\n670114\n780216\n690408\n\n\n\n• 730915", "730915"),
        ("생년월일\n670114\n780216\n690408\n다음 업무\n• 730915", "730915"),
        ("생년월일\n670114\n780216\n690408\n업무 42\n* 730915", "730915"),
    ):
        yield note, value, True


def shared_birth_parser_layouts():
    """Cross DOB-only versus paired columns and native line endings."""
    dates = ("670114", "780216", "690408", "810619", "720325", "830726")
    rears = ("2123048", "1452093", "2593074", "1342075", "2715026", "1826057")
    markers = ("① ", "(2) ", "[3] ", "● ", "#5 ", "가. ")
    formatted = ("67년01월14일생", "1978. 2. 16.", "1969 04 08",
                 "1981. 6. 19.", "1972 03 25", "1983. 7. 26.")
    decorated = tuple(date + "-1******" for date in dates)
    layouts = (
        ("extended_markers", ("생년월일", *(m + d for m, d in zip(markers, dates))), dates,
         ("뒷자리", *(m + r for m, r in zip(markers, rears)))),
        ("role_header", ("계약자/피보험자 생년월일", *dates), dates, ()),
        ("inline_header", ("생년월일: " + dates[0], *dates[1:]), dates, ()),
        ("unicode_space", ("생년월일", *(("\u00a0" if i % 2 else "\u3000") + d
                                       for i, d in enumerate(dates))), dates, ()),
        ("formatted_dates", ("생년월일", *formatted), formatted, ()),
        ("redacted_gender_suffix", ("생년월일", *decorated), decorated, ()),
        ("two_dates_per_line", ("생년월일", *(a + ", " + b
                                             for a, b in zip(dates[::2], dates[1::2]))), dates, ()),
        ("markdown_pipe", ("| 호칭 | 생년월일 |", "| --- | --- |",
                           *(f"| 표본 | {d} |" for d in dates)), dates, ()),
        ("english_header", ("D.O.B.", *dates), dates, ()),
    )
    for eol, (kind, rows, values, rear_rows), paired in product(
        ("\n", "\r\n", "\r"), layouts, (False, True)
    ):
        extras = (rear_rows or ("뒷자리", *rears)) if paired else ()
        yield (kind + ("_paired" if paired else "_dob_only"),
               eol.join(rows + extras), values + (rears if paired else ()))


def shared_birth_parser_business_controls():
    """Use valid dates so a broader match cannot silently pass controls."""
    for eol in ("\n", "\r\n", "\r"):
        for rows, value in (
            (("생년월일", "670114", "780216", "690408", "", "", "• 730915"), "730915"),
            (("생년월일", "670114", "780216", "690408", "251128 접수 3건"), "251128"),
            (("생년월일 안내 문자 발송일", "251128", "251129", "251130", "251201", "251202"), "251202"),
            (("고객 생년월일 변경 신청일", "1) 251128", "2) 251129", "3) 251130", "4) 251201", "5) 251202"), "251202"),
            (("앞자리", "670114", "780216", "690408", "810619"), "810619"),
        ):
            yield eol.join(rows), value, True
