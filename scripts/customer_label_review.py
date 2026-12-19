"""Source-bound decisions for unresolved customer labels in the reversible CLI."""
import hashlib
import json
from bisect import bisect_left
import re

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
        self.locations = []
        self.used_decisions = set()

    def spans(self, text, hits, location, *, offset=0):
        """Record candidates not fully covered by existing masks, then add name decisions."""
        ranges = iter(hits)
        covered = next(ranges, None)
        newlines = None
        for a, b in uncertain_customer_name_spans(text):
            while covered is not None and covered[1] <= a:
                covered = next(ranges, None)
            if covered is not None and covered[0] <= a and b <= covered[1]:
                continue
            position = f'{location}:{a+offset}:{b+offset}'
            self.positions.append(position)
            if len(self.positions) > 10000:
                raise ValueError('invalid customer label review')
            number = len(self.positions)
            if self.preview:
                if newlines is None:
                    newlines = [m.start() for m in re.finditer(r'\r\n|\r|\n', text)]
                row = bisect_left(newlines, a)
                line_start = newlines[row-1] if row else -1
                if row and text[line_start:line_start+2] == '\r\n':
                    line_start += 1
                entry = {'number':number,'line':row+1,'column':a-line_start,'length':b-a}
                if location.startswith('xlsx:'):
                    entry['sheet'],entry['row'],entry['cell_column'] = map(int,location.split(':')[1:])
                self.locations.append(entry)
            selectors = [key for key in (position,str(number)) if key in self.decisions]
            if len(selectors) > 1:
                raise ValueError('invalid customer label review')
            if selectors:
                self.used_decisions.add(selectors[0])
            if selectors and self.decisions[selectors[0]] == 'name':
                yield a, b, False

    def finish(self):
        proof = _digest(json.dumps(['customer-label-review-v1', self.binding, self.positions],
                                   ensure_ascii=True,separators=(',',':')).encode('ascii'))
        if self.preview:
            return {'state':'LOCAL_CUSTOMER_LABEL_REVIEW', 'review_digest':proof,
                    'positions':self.positions,'locations':self.locations}
        if self.approval is None and not self.decisions:
            if self.positions:
                raise ValueError('ambiguous short customer labels')
        elif (self.approval != proof or not self.positions or
              self.decisions.keys() != self.used_decisions or
              len(self.used_decisions) != len(self.positions)):
            raise ValueError('invalid customer label review')
