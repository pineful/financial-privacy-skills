"""Source-bound decisions for unresolved customer labels in the reversible CLI."""
import hashlib
import json

from ko_text_review import uncertain_customer_name_spans


def _digest(value):
    return hashlib.sha256(value).hexdigest()


class CustomerLabelReview:
    def __init__(self, raw, suffix, policy, context_data, term_data, *,
                 preview=False, approval=None, business=(), names=()):
        self.binding = [_digest(raw), suffix, policy,
                        _digest(context_data) if context_data is not None else None,
                        _digest(term_data) if term_data is not None else None]
        self.preview = preview
        self.approval = approval
        self.decisions = {}
        for action, positions in (('business', business), ('name', names)):
            for position in positions:
                if position in self.decisions:
                    raise ValueError('invalid customer label review')
                self.decisions[position] = action
        self.positions = []

    def spans(self, text, hits, location, *, offset=0):
        """Record candidates not fully covered by existing masks, then add name decisions."""
        ranges = iter(hits)
        covered = next(ranges, None)
        for a, b in uncertain_customer_name_spans(text):
            while covered is not None and covered[1] <= a:
                covered = next(ranges, None)
            if covered is not None and covered[0] <= a and b <= covered[1]:
                continue
            position = f'{location}:{a+offset}:{b+offset}'
            self.positions.append(position)
            if len(self.positions) > 10000:
                raise ValueError('invalid customer label review')
            if self.decisions.get(position) == 'name':
                yield a, b, False

    def finish(self):
        proof = _digest(json.dumps(['customer-label-review-v1', self.binding, self.positions],
                                   ensure_ascii=True,separators=(',',':')).encode('ascii'))
        if self.preview:
            return {'state':'LOCAL_CUSTOMER_LABEL_REVIEW', 'review_digest':proof,
                    'positions':self.positions}
        if self.approval is None and not self.decisions:
            if self.positions:
                raise ValueError('ambiguous short customer labels')
        elif self.approval != proof or not self.positions or self.decisions.keys() != set(self.positions):
            raise ValueError('invalid customer label review')
