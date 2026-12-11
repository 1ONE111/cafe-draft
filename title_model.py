# -*- coding: utf-8 -*-
"""제목 -> 제목유형·제목내용 분류기 (글자 조각 나이브 베이즈, 외부 라이브러리 없음)."""
import json
import math
import re
from collections import Counter, defaultdict


def features(title):
    t = re.sub(r'\s+', ' ', (title or '').strip().lower())
    f = []
    s = re.sub(r'\s', '', t)
    for n in (1, 2, 3):
        f += ['c%d:%s' % (n, s[i:i + n]) for i in range(len(s) - n + 1)]
    # 끝맺음·기호 신호
    f.append('end:' + s[-2:])
    f.append('end1:' + s[-1:])
    if re.search(r'\d', s):
        f.append('has:num')
    if re.search(r'\d[\d,]*원|\d+만', s):
        f.append('has:money')
    if re.search(r'\d+\s*(gb|기가)', t):
        f.append('has:gb')
    if '?' in s:
        f.append('has:q')
    if re.search(r'[ㅠㅜ]', s):
        f.append('has:cry')
    if re.search(r'[ㅋㅎ]{2,}', s):
        f.append('has:laugh')
    if re.search(r'[\[\]]', s):
        f.append('has:bracket')
    return f


class NB:
    def __init__(self, alpha=0.5):
        self.alpha = alpha

    def fit(self, titles, labels):
        self.cls = Counter(labels)
        self.cnt = defaultdict(Counter)
        self.vocab = set()
        for t, y in zip(titles, labels):
            for x in features(t):
                self.cnt[y][x] += 1
                self.vocab.add(x)
        self.tot = {y: sum(c.values()) for y, c in self.cnt.items()}
        return self

    def proba(self, title):
        fs = features(title)
        n = sum(self.cls.values())
        V = len(self.vocab)
        lp = {}
        for y in self.cls:
            s = math.log(self.cls[y] / n)
            for x in fs:
                s += math.log((self.cnt[y][x] + self.alpha) / (self.tot[y] + self.alpha * V))
            lp[y] = s
        m = max(lp.values())
        z = sum(math.exp(v - m) for v in lp.values())
        return sorted(((math.exp(v - m) / z, y) for y, v in lp.items()), reverse=True)

    def to_json(self):
        return {'alpha': self.alpha, 'cls': dict(self.cls),
                'cnt': {y: dict(c) for y, c in self.cnt.items()}}

    @classmethod
    def from_json(cls, d):
        m = cls(d['alpha'])
        m.cls = Counter(d['cls'])
        m.cnt = defaultdict(Counter, {y: Counter(c) for y, c in d['cnt'].items()})
        m.vocab = set(x for c in m.cnt.values() for x in c)
        m.tot = {y: sum(c.values()) for y, c in m.cnt.items()}
        return m
