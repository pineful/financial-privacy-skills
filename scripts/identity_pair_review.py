"""Local, metadata-only decisions for weak numeric pair warnings."""
from hashlib import sha256
import json

from identity_residual_review import LINE_BREAK, UnresolvedIdentity, identity_plan, require_covered


class IdentityPairReview:
    def __init__(self, raw, policy, context, terms, *, preview=False, approval=None,
                 business=(), redact=()):
        self.binding = [sha256(raw).hexdigest(), policy,
                        sha256(context).hexdigest() if context is not None else None,
                        sha256(terms).hexdigest() if terms is not None else None]
        self.preview, self.approval = preview, approval
        self.decisions, self.locations, self.positions, self.mandatory = {}, [], [], []
        for action, selectors in (('keep', business), ('mask', redact)):
            for selector in selectors:
                if selector in self.decisions:
                    raise ValueError('invalid identity pair review')
                self.decisions[selector] = action

    def apply(self, text, hits, cell=None, *, offset=0):
        findings = identity_plan(text)
        mandatory, pairs = findings.explicit, findings.reviewable
        if not self.preview:
            require_covered(text, hits, cell, required=mandatory)
        else:
            try:
                require_covered(text, hits, cell, required=mandatory)
            except UnresolvedIdentity as exc:
                self.mandatory.append({'line':exc.line,'column':exc.column,
                                       **self._sheet(cell)})
        additions=[(a,b,False) for a,b in findings.shaped]
        if self.preview:
            for a,b in sorted(findings.shaped):
                try:
                    require_covered(text, hits, cell, required=((a,b),))
                except UnresolvedIdentity:
                    self.mandatory.append(self._coordinates(text,a,b,cell))
        for spans in pairs:
            try:
                require_covered(text, hits, cell, required=spans)
            except UnresolvedIdentity:
                pass
            else:
                continue
            if any(a < q and p < b for a,b in spans for p,q,_ in hits):
                # A strong existing mask on either half is not a keep option.
                additions.extend((a,b,False) for a,b in spans)
                if self.preview:
                    self.mandatory.append(self._coordinates(text,*spans[0],cell))
                continue
            number=len(self.positions)+1
            if number>10000:
                raise ValueError('invalid identity pair review')
            self.positions.append([cell,[(a+offset,b+offset) for a,b in spans]])
            if self.preview:
                self.locations.append({'number':number,
                    'parts':[self._coordinates(text,a,b,cell) for a,b in spans]})
            action = self.decisions.get(str(number))
            if action == 'mask':
                additions.extend((a,b,False) for a,b in spans)
            elif action != 'keep' and not self.preview:
                require_covered(text, hits, cell, required=spans)
        return additions

    @staticmethod
    def _sheet(cell):
        if cell is None:
            return {}
        sheet,row,col=cell
        return {'sheet':sheet,'row':row,'cell_column':col}

    @classmethod
    def _coordinates(cls,text,a,b,cell):
        lines=LINE_BREAK.split(text[:a])
        return {'line':len(lines),'column':len(lines[-1])+1,'length':b-a,**cls._sheet(cell)}

    def finish(self):
        encoded=json.dumps(['identity-pair-review-v1',self.binding,self.positions],
                           ensure_ascii=True,separators=(',',':')).encode('ascii')
        proof=sha256(encoded).hexdigest()
        if self.preview:
            return {'state':'LOCAL_IDENTITY_PAIR_REVIEW','review_digest':proof,
                    'locations':self.locations,'cannot_keep':self.mandatory}
        if (not self.positions or self.approval != proof
                or set(self.decisions) != {str(n) for n in range(1,len(self.positions)+1)}):
            raise ValueError('invalid identity pair review')
