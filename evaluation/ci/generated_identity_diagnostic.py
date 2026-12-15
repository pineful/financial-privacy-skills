"""Offline synthetic diagnostic and optional fixed-cohort regression check.

The fixed cohort measures existing residuals, not release readiness. The
rolling sample is diagnostic; its exact replay seed is written to the report.
Reports contain seed, aggregate counts, and generated case IDs only.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from ai_handoff import Handoff, MAX_BYTES, dispatch
from identity_residual_review import UnresolvedIdentity
from reversible_file import make_mask, restore_bytes

VERSION = 1
FIXED_COUNT = 400
# Version 1 cohorts, measured against 27bc221. Lower after verified
# improvements; an existing positive ceiling is not a release exemption.
FIXED_CEILINGS = {
    1: {'sink_front': 71, 'sink_rear': 133, 'sink_any': 149},
    2: {'sink_front': 75, 'sink_rear': 127, 'sink_any': 144},
    3: {'sink_front': 81, 'sink_rear': 144, 'sink_any': 165},
}
MAX_BUSINESS_HIDDEN = 110
DEFAULT_SEEDS = tuple(FIXED_CEILINGS)
DEST = 'evaluation/offline-generated'
FRONTS = ('생년월일', '생일', '출생일', '주민번호 앞자리', '앞 6자리', '앞자리',
          '첫 6자리', '앞쪽 번호', '앞 번호', 'DOB', 'Birth date', 'birthday',
          'front 6 digits', '생년월일(YYMMDD)', '앞쪽 6자리')
BACKS = ('뒷자리', '뒤 7자리', '뒤', '뒷부분', '끝 번호', '마지막 7자리', '나머지',
         '나머지 번호', '뒤 일곱 자리', '뒤쪽 번호', 'back 7 digits', 'last 7',
         '뒷 자리', '끝자리', '후반부')
PARTICLES = ('', '은', '는', '이', '가', '는요', '이요', '을')
LAYOUTS = ('{w}{p} {v}', '{w}: {v}', '{w}:{v}', '{w}={v}', '{w} → {v}',
           '- {w}: {v}', '| {w} | {v} |', '{w}{p} {v}입니다', '**{w}** {v}',
           '{w} - {v}', '({w}) {v}', '{w}{p}  {v}')
FILL = ('비고', '', '상담 내용 정리', '고객 요청 사항 확인', '서류 보완 안내', '다음 주 재연락')
BUSINESS = ('주문번호 {v}', '접수번호: {v}', '쿠폰 번호는 {v}', '대기번호 {v}',
            '계약번호 {v}', '송장 {v}', '처리 {v}', '확인 {v}', '상담 {v} 완료',
            '지점 대기 {v}', '뒤 번호표 {v} 호출', '뒷면 확인 {v}', 'last order {v}',
            '끝난 건 {v}', '나머지 서류 {v} 첨부', '뒤쪽 번호표 {v} 호출',
            '마지막 회차 {v}건', '나머지 금액 {v}원')
CANARY = 'E-mail: generated@example.invalid\n'
TOKEN = re.compile(r'ZPRIV2_\w+?_END')
ALLOWED_GUARD_ERRORS = (
    'unresolved identity shape in outbound prompt',
    'unresolved customer label in outbound prompt',
    'identity review does not match outbound request',
)


def phrase(rng, words, value):
    word = rng.choice(words)
    layout = rng.choice(LAYOUTS)
    particle = rng.choice(PARTICLES)
    if particle in ('은', '이', '이요', '을') and not re.search(r'[가-힣]$', word):
        particle = ''
    return layout.format(w=word, p=particle, v=value)


def fillers(rng, count):
    return [rng.choice(FILL) + (str(i) if rng.random() < .5 else '') for i in range(count)]


def identity_cases(seed, count):
    rng = random.Random(seed)
    for n in range(count):
        front = rng.choice(('820707', '19820707'))
        rear = rng.choice(('1456789', '1823456'))
        left = phrase(rng, FRONTS, front)
        right = phrase(rng, BACKS, rear)
        gap = rng.randint(0, 10)
        reverse = rng.random() < .2
        if reverse:
            left, right = right, left
        yield (f'i{n:04}', '\n'.join([left, *fillers(rng, gap), right]), front, rear, gap, reverse)


def business_cases(seed, count):
    # Business controls are stable even when the identity sample size changes.
    rng = random.Random(seed ^ 0x425553)
    for n in range(count):
        front = rng.choice(('820707', '19820707'))
        left = phrase(rng, FRONTS[:3], front)
        value = rng.choice(('7340286', '1234567', '2345678'))
        body = fillers(rng, rng.randint(0, 10))
        right = rng.choice(BUSINESS).format(v=value)
        yield (f'b{n:04}', '\n'.join([left, *body, right]), front, value)


def contains(text, part):
    return bool(text is not None and part in TOKEN.sub('[token]', text))


def observe(memo):
    raw = (CANARY + memo).encode()
    try:
        masked, mapping = make_mask(raw, '.txt', 'auto', prompt=True)
    except UnresolvedIdentity:
        return 'local_hold', None, None
    if restore_bytes(masked, mapping) != raw:
        raise AssertionError('roundtrip did not restore exact input bytes')
    copy = masked.decode()
    if CANARY.strip() in copy:
        raise AssertionError('synthetic canary did not mask')
    blob = json.dumps({'prompt': copy, 'destination': DEST}, ensure_ascii=False).encode()
    digest = sha256(blob).hexdigest()
    received = []
    try:
        dispatch(Handoff(blob, digest), digest, DEST, received.append,
                 full_input_byte_limit=MAX_BYTES)
    except ValueError as exc:
        if not (str(exc) in ALLOWED_GUARD_ERRORS and not received):
            raise
        return 'dispatch_hold', copy, None
    if received != [blob]:
        raise AssertionError('expected exactly one byte-identical offline receipt')
    return 'received', copy, json.loads(received[0])['prompt']


def run(seed, count):
    counts = {'identity': Counter(), 'business': Counter()}
    findings = []
    state, _, seen = observe('담당 접수번호 7340286')
    if state != 'received' or '7340286' not in seen:
        raise AssertionError('benign route control did not survive dispatch')
    for cid, memo, front, rear, distance, reverse in identity_cases(seed, count):
        state, copy, received = observe(memo)
        score = counts['identity']
        score['total'] += 1
        score[state] += 1
        found = False
        for where, content in (('local', copy), ('sink', received)):
            f, r = contains(content, front), contains(content, rear)
            score[where + '_front'] += f
            score[where + '_rear'] += r
            score[where + '_any'] += f or r
            found = found or f or r
        if found:
            findings.append(dict(id=cid, layout='reverse' if reverse else 'forward',
                                 gap=distance, outcome='residual'))
    for cid, memo, front, value in business_cases(seed, count // 2):
        state, copy, received = observe(memo)
        score = counts['business']
        score['total'] += 1
        score[state] += 1
        score['local_birth_residual'] += contains(copy, front)
        score['sink_birth_residual'] += contains(received, front)
        if state != 'received':
            findings.append(dict(id=cid, outcome=state))
            continue
        if contains(received.splitlines()[-1], value):
            score['value_preserved'] += 1
        else:
            score['value_hidden'] += 1
            findings.append(dict(id=cid, outcome='business_value_hidden'))
    return dict(generator_version=VERSION, seed=seed, python=sys.version.split()[0],
                counts={k: dict(v) for k, v in counts.items()}, findings=findings)


def check_fixed_cohort(result):
    """Fail closed on missing observations or regression in the frozen cohort."""
    seed = result['seed']
    identity = result['counts']['identity']
    business = result['counts']['business']
    issues = []
    if result['generator_version'] != VERSION or identity.get('total') != FIXED_COUNT:
        issues.append('wrong identity cohort')
    expected_business = FIXED_COUNT // 2
    if business.get('total') != expected_business or business.get('received') != expected_business:
        issues.append('business controls held before receiver')
    if business.get('value_hidden', 0) + business.get('value_preserved', 0) != expected_business:
        issues.append('incomplete business observations')
    if business.get('value_hidden', 0) > MAX_BUSINESS_HIDDEN:
        issues.append(f"business value_hidden={business['value_hidden']} > {MAX_BUSINESS_HIDDEN}")
    for metric, maximum in FIXED_CEILINGS[seed].items():
        value = identity.get(metric)
        if value is None or not 0 <= value <= maximum:
            issues.append(f'{metric}={value} outside 0..{maximum}')
    return [f'seed {seed}: {issue}' for issue in issues]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--seeds', nargs='+', type=int, default=DEFAULT_SEEDS)
    ap.add_argument('--count', type=int, default=FIXED_COUNT)
    ap.add_argument('--enforce-fixed-baseline', action='store_true')
    ap.add_argument('--extra-seed', type=int, help='diagnostic-only replay seed')
    args = ap.parse_args()
    if not 2 <= args.count <= 2000 or not 1 <= len(args.seeds) <= 10:
        ap.error('choose 2–2000 cases per seed and 1–10 seeds')
    if args.enforce_fixed_baseline and (
            args.count != FIXED_COUNT or tuple(args.seeds) != DEFAULT_SEEDS):
        ap.error('fixed baseline requires seeds 1 2 3 with 400 cases per seed')
    if args.extra_seed is not None and args.extra_seed in args.seeds:
        ap.error('extra seed must differ from the fixed replay seeds')
    failures = []
    for seed in args.seeds:
        result = run(seed, args.count)
        print(json.dumps(result, sort_keys=True))
        if args.enforce_fixed_baseline:
            failures.extend(check_fixed_cohort(result))
    if args.extra_seed is not None:
        print(json.dumps(run(args.extra_seed, args.count), sort_keys=True))
    if failures:
        sys.exit('generated masking regression: ' + '; '.join(failures))


if __name__ == '__main__':
    main()
