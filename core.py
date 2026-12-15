# -*- coding: utf-8 -*-
"""카페내역 정리기 - 판정 로직.

네이버 카페 글 주소 -> 바이럴 바이블 '카페&커뮤니티 내역' 시트 한 행(B~R).
화면(exe)은 나중에 이 모듈을 불러 쓴다.
"""
import json
import re
import time
from datetime import datetime, date

import requests
from bs4 import BeautifulSoup

H = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36',
    'Accept-Language': 'ko-KR',
    'Referer': 'https://cafe.naver.com/',
}
CHECK = '확인 필요'
GONE_REASONS = {'삭제된 글', '멤버 공개 글', '카페를 찾지 못함'}
NOT_CAFE = '카페 주소 아님'
BLANK_NOTE = '카페 글이 아님(커뮤니티 등): 엑셀에는 빈 줄로 남김, 직접 입력'

# 시트 B~R 순서
COLUMNS = ['NO', '채널명', '제목', '등록일', '카테고리', '규모', '성별', '연령',
           '제목유형', '제목내용', '본문유형', '컨텐츠 소재1', '컨텐츠소재2',
           '조회수', '댓글', '좋아요', 'URL']


# ---------------------------------------------------------------- 주소 해석
def parse_url(url, session=None):
    """주소 -> (카페 주소 또는 cafeId, 글번호, cafeId인지 여부). 못 읽으면 None."""
    u = url.strip()
    if not u:
        return None
    if 'naver.me/' in u:  # 짧은 주소는 실제 주소로 풀어 본다
        try:
            s = session or requests
            u = s.get(u, headers=H, timeout=15, allow_redirects=True).url
        except requests.RequestException:
            return None
    m = re.search(r'cafes/(\d+)/articles/(\d+)', u)              # f-e / 모바일 새 주소
    if m:
        return m.group(1), m.group(2), True
    m = re.search(r'clubid=(\d+).*?articleid=(\d+)', u, re.I)    # ArticleRead.nhn
    if m:
        return m.group(1), m.group(2), True
    m = re.search(r'articleid=(\d+).*?clubid=(\d+)', u, re.I)
    if m:
        return m.group(2), m.group(1), True
    m = re.search(r'cafe\.naver\.com/(?:ca-fe/web/cafes/)?([A-Za-z0-9_\-]+)/(\d+)', u)
    if m:
        return m.group(1), m.group(2), False
    return None


# ---------------------------------------------------------------- 받아 오기
class Fetcher:
    def __init__(self, delay=0.6):
        self.s = requests.Session()
        self.s.headers.update(H)
        self.delay = delay
        self.cafe_ids = {}

    def _get(self, url, **kw):
        for i in range(3):
            try:
                r = self.s.get(url, timeout=20, **kw)
                if r.status_code in (429, 500, 502, 503):
                    time.sleep(3 * (i + 1))
                    continue
                return r
            except requests.RequestException:
                time.sleep(3 * (i + 1))
        return None

    def cafe_id(self, club):
        if club not in self.cafe_ids:
            r = self._get('https://apis.naver.com/cafe-web/cafe2/CafeGateInfo.json',
                          params={'cluburl': club})
            try:
                self.cafe_ids[club] = r.json()['message']['result']['cafeInfoView']['cafeId']
            except Exception:
                self.cafe_ids[club] = None
            if not self.cafe_ids[club]:          # 카페 홈 HTML에서 clubid를 찾는다(CP949)
                h = self._get(f'https://cafe.naver.com/{club}')
                if h is not None:
                    m = re.search(r'clubid=(\d+)', h.content.decode('cp949', 'ignore'), re.I)
                    if m:
                        self.cafe_ids[club] = m.group(1)
        return self.cafe_ids[club]

    def article(self, url):
        """-> (json 결과 또는 None, 실패 사유)"""
        p = parse_url(url, self.s)
        if not p:
            return None, NOT_CAFE
        key, aid, is_id = p
        cid = key if is_id else self.cafe_id(key)
        if not cid:
            return None, '카페를 찾지 못함'
        time.sleep(self.delay)
        r = self._get(f'https://apis.naver.com/cafe-web/cafe-articleapi/v2.1/cafes/{cid}/articles/{aid}',
                      params={'useCafeId': 'true'})
        if r is None:
            return None, '응답 없음'
        try:
            j = r.json()
        except ValueError:
            return None, f'응답 오류({r.status_code})'
        if 'result' in j and isinstance(j['result'], dict) and 'article' in j['result']:
            return j['result'], ''
        err = j.get('result', {}) if isinstance(j.get('result'), dict) else {}
        code = err.get('errorCode') or j.get('errorCode') or r.status_code
        reason = {'0004': '멤버 공개 글', '4003': '삭제된 글', '4004': '삭제된 글',
                  '0002': '삭제된 글'}.get(str(code), '')
        return None, reason or f'읽지 못함({code})'


# ---------------------------------------------------------------- 본문 판정
def _linkdata(a):
    try:
        return json.loads(a.get('data-linkdata') or '{}')
    except ValueError:
        return {}


def _is_external(href):
    return bool(href) and href.strip().lower().startswith(('http://', 'https://'))


def analyze_html(html):
    """본문 HTML -> dict(그림 수, 배너 수, 본문 글자, 물음표 여부)."""
    soup = BeautifulSoup(html or '', 'html.parser')
    for t in soup(['script', 'style']):
        t.decompose()
    images, banners = 0, 0

    if soup.select_one('.se-main-container, .se-viewer'):
        # 스마트에디터 ONE
        for comp in soup.select('div.se-component'):
            cls = comp.get('class') or []
            if 'se-oglink' in cls or 'se-sticker' in cls:      # 링크 미리보기, 스티커
                continue
            for img in comp.select('img'):
                a = img.find_parent('a')
                ld = _linkdata(a) if a else {}
                linked = (str(ld.get('linkUse', '')).lower() == 'true' and ld.get('link')) \
                    or (a is not None and _is_external(a.get('href')))
                if 'se-sticker' in (img.get('class') or []):
                    continue
                if comp.select_one('.se-module-image, .se-module-image-group, .se-imageStrip, .se-module-imageStrip') \
                        or 'se-image' in cls or 'se-imageGroup' in cls or 'se-imageStrip' in cls:
                    if linked:
                        banners += 1
                    else:
                        images += 1
        texts = [m.get_text(' ', strip=True) for m in soup.select('.se-module-text')]
        text = '\n'.join(t for t in texts if t)
    else:
        # 옛 에디터
        for img in soup.find_all('img'):
            src = img.get('src') or ''
            if 'sticker' in src or 'storep-phinf' in src or 'emoticon' in src:
                continue
            a = img.find_parent('a')
            if a is not None and _is_external(a.get('href')):
                banners += 1
            else:
                images += 1
        text = soup.get_text('\n', strip=True)

    text = text.replace('​', '').strip()
    no_url = re.sub(r'https?://\S+', ' ', text)          # 주소 속 '?'는 세지 않는다
    return {'images': images, 'banners': banners, 'text': text,
            'question': ('?' in no_url) or ('？' in no_url)}


def brand_re(cfg):
    """브랜드 이름 목록(소재설정.json '브랜드') -> 정규식. 브랜드는 설정 파일에만 둔다."""
    names = [re.escape(n) for n in (cfg or {}).get('브랜드', []) if n]
    return re.compile('|'.join(sorted(names, key=len, reverse=True)) or r'(?!x)x', re.I)


MONEY = re.compile(r'\d[\d,.]*\s*(만\s*원|만원|천\s*원|천원|원)|\d+\s*만(?=\s|$|[^\w])')
DATA = re.compile(r'\d+(\.\d+)?\s*(gb|기가|mbps)', re.I)
QEND = re.compile(r'(\?|？|나요|까요|가요|을까|ㄹ까|할까|인가|던가|세요|주세요|있나|없나|어때|어떠|어떤가'
                  r'|맞죠|맞나|되나|될까|괜찮|추천)[\s\.~!ㅠㅜㅎㅋ;^]*$')


def body_type(info, subject, other_comments, brand):
    """본문유형 (12/7 검증 ④안: 바이블 760건 중 95.7% 일치).

    그림 -> 이미지형. 그림이 없으면 브랜드 이름(brand 정규식)이 본문·댓글 어디에 있는지로 가르고,
    둘 다 있거나 둘 다 없으면 물음표(질문 끝맺음 포함)로 가른다.
    other_comments: 글쓴이가 단 댓글을 뺀 댓글 글자 목록.
    """
    if info['images'] >= 1:
        return '이미지형'
    body = (subject or '') + '\n' + info['text']
    cmt = '\n'.join(other_comments)
    asking = info['question'] or bool(QEND.search(info['text'].strip())) \
        or bool(QEND.search((subject or '').strip()))
    in_body, in_cmt = bool(brand.search(body)), bool(brand.search(cmt))
    if not in_body and in_cmt:
        return '댓글형'
    if in_body and not in_cmt:
        return '게시글형'
    if in_body and in_cmt:
        b = len(MONEY.findall(body)) + len(DATA.findall(body))
        c = len(MONEY.findall(cmt)) + len(DATA.findall(cmt))
        return '댓글형' if (asking and c >= b) else '게시글형'
    return '댓글형' if asking else '게시글형'


# ---------------------------------------------------------------- 소재
def _norm(s):
    return re.sub(r'\s+', '', s or '').lower()


def load_keywords(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _hits(body, cfg):
    hits = []
    for name, kws in cfg.get('소재1', {}).items():
        found = False
        for k in sorted((_norm(k) for k in kws), key=len, reverse=True):
            if k and k in body:
                body = body.replace(k, '\x00')   # 찾은 글자는 지운다
                found = True
        if found:
            hits.append(name)
    return hits


# 스팟 문구: 설정의 스팟키워드 + 이름 붙은 행사('○○찬스', '○○팡'). 바이블 993건에서
# 스팟 아닌 글에 '찬스'는 0건, '팡'은 '쿠팡'만 나왔다(12/7 검증).
CHANCE = re.compile(r'[가-힣a-z]{1,4}찬스')
PANG = re.compile(r'([가-힣]{1,3})팡')
PROMO = re.compile(r'프로모션|프모|이벤트코드|코드입력|행사|경품|이벤트')
UNTIL = re.compile(r'~(\d{1,2})/(\d{1,2})|(\d{1,2})/(\d{1,2})까지|(\d{1,2})월(\d{1,2})일까지')
SPOT = '스팟 프로모션'


def spot_phrase(t, cfg):
    for k in cfg.get('스팟키워드', []):
        k = _norm(k)
        if k and k in t:
            return k
    m = CHANCE.search(t)
    if m:
        return m.group(0)
    for m in PANG.finditer(t):
        if not m.group(1).endswith('쿠'):
            return m.group(0)
    return None


def features(subject, text, comments, writed, cfg):
    """소재를 정하는 데 쓰는 단서. 진행 저장(진행중.json)에 그대로 들어간다."""
    body = _norm(subject) + '\n' + _norm(text)
    cmt = _norm('\n'.join(comments))
    phrase = spot_phrase(body, cfg) or spot_phrase(cmt, cfg)
    ends = []
    if phrase:                                   # '11/27~11/30', '20일까지'처럼 적힌 끝날
        for m in UNTIL.finditer(body + cmt):
            mo, d = [int(x) for x in m.groups() if x][:2]
            try:
                ends.append(date(writed.year, mo, d).isoformat())
            except ValueError:
                pass
    return {'date': writed.isoformat(), 'phrase': phrase, 'promo': bool(PROMO.search(body + cmt)),
            'hits': _hits(body, cfg), 'hits_cmt': _hits(cmt, cfg), 'ends': ends}


def detect_spot_periods(ctxs, min_hits=2, gap=4):
    """스팟 문구가 2건 이상 나온 날을 모아, 4일 안쪽으로 이어지면 한 기간으로 묶는다.
    글에 적힌 끝날(~11/30)이 기간 끝 뒤 10일 안이면 끝을 늘린다. -> [(시작, 끝), ...]"""
    from collections import Counter
    cnt = Counter(c['date'] for c in ctxs if c and c.get('phrase'))
    periods = []
    for d in sorted(date.fromisoformat(x) for x, n in cnt.items() if n >= min_hits):
        if periods and (d - periods[-1][1]).days <= gap:
            periods[-1][1] = d
        else:
            periods.append([d, d])
    for p in periods:
        for c in ctxs:
            if c and c.get('phrase') and p[0] <= date.fromisoformat(c['date']) <= p[1]:
                for e in c.get('ends', []):
                    e = date.fromisoformat(e)
                    if p[1] < e <= p[1].fromordinal(p[1].toordinal() + 10):
                        p[1] = e
    return [tuple(p) for p in periods]


def decide_material(ctx, periods):
    """-> (소재1, 소재2, 메모). 값은 바이블 필터에 있는 값만 쓴다(12/7 담당자).

    스팟: 스팟 문구가 있거나, 스팟 기간 안의 프로모션 글인데 상품 소재(AI·mobi·요금제 등)가 안 잡힌 글.
    바이블 993건 대조: 스팟 276건 중 274건 맞음, 스팟 아닌 글 8건을 스팟으로 봄(12/7).
    """
    d = date.fromisoformat(ctx['date'])
    in_spot = any(a <= d <= b for a, b in periods)
    hits = ctx['hits'] or ctx['hits_cmt']                # 본문에 없으면 댓글에서 찾는다
    product = [h for h in hits if h != '프로모션']
    if ctx['phrase'] or (in_spot and not product and ctx['promo']):
        note = None if ctx['phrase'] else '소재: 스팟 문구는 없고 스팟 기간 안 프로모션 글이라 스팟으로 넣음'
        return SPOT, SPOT, note
    if len(hits) == 1:
        return hits[0], '프로모션', None
    return None, '프로모션', '소재1: ' + ('단서 없음' if not hits else '후보 ' + ', '.join(hits))


def apply_materials(rows, notes, ctxs):
    """모든 글을 읽은 뒤 스팟 기간을 찾고 소재1·2를 채운다. -> 찾은 기간"""
    periods = detect_spot_periods(ctxs)
    for i, ctx in enumerate(ctxs):
        if not ctx:
            continue
        s1, s2, mnote = decide_material(ctx, periods)
        rows[i]['컨텐츠 소재1'], rows[i]['컨텐츠소재2'] = s1, s2
        if mnote:
            notes[i] = ' / '.join(x for x in (notes[i], mnote) if x)
    return periods


# ---------------------------------------------------------------- 카페·규모
SCALES = [(5000, '5천 미만'), (10000, '5천~1만'), (50000, '1만~5만'), (100000, '5만~10만'),
          (200000, '10만~20만'), (500000, '20만~50만')]


def scale_of(members):
    """회원 수 -> 바이블 '규모' 구간 (가이드&설정 ① 구간)."""
    if not isinstance(members, int):
        return None
    for upper, name in SCALES:
        if members < upper:
            return name
    return '50만 이상'


def club_of(url):
    m = re.search(r'cafe\.naver\.com/(?:ca-fe/web/cafes/)?([A-Za-z0-9_\-]+)/\d+', url or '')
    return m.group(1).lower() if m else None


def read_bible(bible_path):
    """바이블 '카페&커뮤니티 내역' -> (카페표, 제목 학습 자료).

    카페표: 카페 주소별 채널명·카테고리·규모·성별·연령(가장 많이 쓴 값).
    제목 자료: (제목, 제목유형, 제목내용) 목록.
    """
    import openpyxl
    from collections import Counter, defaultdict
    wb = openpyxl.load_workbook(bible_path, read_only=True, data_only=True)
    ws = wb['카페&커뮤니티 내역']
    acc = defaultdict(lambda: defaultdict(Counter))
    titles = []
    for v in ws.iter_rows(min_row=12, min_col=2, max_col=18, values_only=True):
        if v[2] and v[8] and v[9]:
            titles.append((str(v[2]), str(v[8]), str(v[9])))
        club = club_of(str(v[16] or ''))
        if not club:
            continue
        for i, k in ((1, '채널명'), (4, '카테고리'), (5, '규모'), (6, '성별'), (7, '연령')):
            if v[i]:
                acc[club][k][str(v[i])] += 1
    wb.close()
    cmap = {c: {k: cnt.most_common(1)[0][0] for k, cnt in d.items()} for c, d in acc.items()}
    return cmap, titles


def build_cafe_map(bible_path):
    return read_bible(bible_path)[0]


# ---------------------------------------------------------------- 한 행
def make_row(url, fetcher, cfg, cafe_map=None, title_models=None):
    """-> (행 dict, 메모 문자열 또는 None, 소재 단서 또는 None).
    메모는 결과 파일 '확인 목록' 시트로 간다. 소재1·2는 전부 읽은 뒤 apply_materials가 채운다."""
    row = {c: None for c in COLUMNS}
    row['URL'] = url.strip()
    club = club_of(url)
    known = (cafe_map or {}).get(club, {})
    notes = []
    res, why = fetcher.article(url)
    if res is None and why == NOT_CAFE:
        # 커뮤니티(뽐뿌·디시 등)는 읽지 않는다. 붙여 넣을 때 행이 밀리지 않게 자리만 빈 줄로 남긴다(12/15 담당자)
        row['_빈줄'] = True
        return row, BLANK_NOTE, None
    if res is None:
        # 바이블 표기(12/7 담당자): 삭제·접근 제한 글은 조회수 칸에 '삭제', 나머지는 아는 것만
        for k in ('채널명', '카테고리', '규모', '성별', '연령'):
            row[k] = known.get(k)
        if why in GONE_REASONS:
            row['조회수'] = '삭제'
            notes.append(f'조회 불가({why})')
        else:
            notes.append(f'읽지 못함({why}) - 다시 돌려 보기')
        return row, ' / '.join(notes), None
    a = res['article']
    writed = datetime.fromtimestamp(a['writeDate'] / 1000)
    info = analyze_html(a.get('contentHtml'))
    wk = (a.get('writer') or {}).get('memberKey')
    items = [c for c in (res.get('comments') or {}).get('items', []) if not c.get('isDeleted')]
    comments = [c.get('content') or '' for c in items]
    others = [c.get('content') or '' for c in items if (c.get('writer') or {}).get('memberKey') != wk]
    subject = re.sub(r'​', '', (a.get('subject') or '').replace('\xa0', ' '))
    ctx = features(subject, info['text'], comments, writed.date(), cfg)
    cafe = res.get('cafe') or {}
    if not known:
        notes.append('처음 보는 카페: 카테고리·성별·연령 비움')
    t_type = t_cont = None
    if title_models:
        t_type = title_models['제목유형'].proba(subject)[0][1]
        t_cont = title_models['제목내용'].proba(subject)[0][1]
    row.update({
        '채널명': known.get('채널명') or cafe.get('name'),
        '카테고리': known.get('카테고리'),
        '규모': known.get('규모') or scale_of(cafe.get('memberCount')),
        '성별': known.get('성별'),
        '연령': known.get('연령'),
        '제목': subject,
        '등록일': datetime(writed.year, writed.month, writed.day),
        '제목유형': t_type,
        '제목내용': t_cont,
        '본문유형': body_type(info, subject, others, brand_re(cfg)),
        '조회수': a.get('readCount'),
        '댓글': a.get('commentCount'),
    })
    return row, ' / '.join(notes) or None, ctx
