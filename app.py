# -*- coding: utf-8 -*-
"""카페내역 정리기 - 화면.

카페 글 주소를 넣고 시작 번호만 정하면, 바이럴 바이블 '카페&커뮤니티 내역' 순서대로
표가 한 줄씩 채워지고, 끝나면 바이블 양식 엑셀로 저장된다.
모양은 NaverCrawler를 따른다: 회색 바탕(#F2F2F7)에 흰 카드, 왼쪽 'URL 입력', 오른쪽 '결과',
검은 주 버튼, 주황 엑셀 버튼.
"""
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk

import core
import output
import store

APP = (store.load('소재설정.json', {}) or {}).get('앱이름') or '카페초벌용'   # 브랜드가 든 이름은 설정 파일에만
BG = '#F2F2F7'
CARD = '#FFFFFF'
TEXT = '#1C1C1E'
MUTED = '#636366'
FAINT = '#AEAEB2'
FILL = '#E9E9EB'
FILL_DOWN = '#DCDCE0'
LINE = '#E5E5EA'
BLACK = '#1C1C1E'
BLACK_DOWN = '#3A3A3C'
ORANGE = '#F26B1D'
ORANGE_DOWN = '#D95A10'
ORANGE_SOFT = '#FFF0E5'
ORANGE_TEXT = '#C2410C'
RED = '#D70015'
RED_DOWN = '#B00012'
GREEN = '#248A3D'
FONT = '맑은 고딕'

URL_RE = re.compile(r'https?://[^\s"\'<>]+')
TABLE_COLS = core.COLUMNS + ['확인할 내용']
WIDTHS = {'NO': 52, '채널명': 120, '제목': 230, '등록일': 88, '카테고리': 72, '규모': 78, '성별': 52,
          '연령': 64, '제목유형': 84, '제목내용': 84, '본문유형': 72, '컨텐츠 소재1': 120,
          '컨텐츠소재2': 100, '조회수': 64, '댓글': 50, '좋아요': 54, 'URL': 280, '확인할 내용': 320}


def is_cafe_link(u):
    return core.parse_url(u) is not None if 'naver.me/' not in u else True


def parse_links(text):
    """붙여 넣은 글 -> (링크 목록, 건너뛴 줄 수). 순서·중복은 그대로 둔다.
    카페가 아닌 링크(커뮤니티)도 자리를 지키도록 목록에 넣는다. 결과에서는 빈 줄이 된다."""
    links, skipped = [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = URL_RE.search(line)
        if m:
            links.append(m.group(0))
        else:
            skipped += 1
    return links, skipped


def unique_path(folder, name):
    base, ext = os.path.splitext(name)
    p = os.path.join(folder, name)
    n = 2
    while os.path.exists(p):
        p = os.path.join(folder, f'{base}({n}){ext}')
        n += 1
    return p


def cell_text(key, v):
    if v is None:
        return ''
    if isinstance(v, datetime):
        return f'{v:%Y-%m-%d}'
    if key in ('조회수', '댓글', '좋아요') and isinstance(v, int):
        return f'{v:,}'
    return str(v)


def is_retry(note):
    return bool(note) and ('다시 돌려 보기' in note)


# ---------------------------------------------------------------- 그리기 부품
def round_rect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


class Button(tk.Canvas):
    """둥근 버튼. kind: primary(검정) / danger(빨강) / accent(주황) / ghost(연회색)."""
    COLORS = {'primary': (BLACK, BLACK_DOWN, '#FFFFFF'), 'danger': (RED, RED_DOWN, '#FFFFFF'),
              'accent': (ORANGE, ORANGE_DOWN, '#FFFFFF'), 'ghost': (FILL, FILL_DOWN, TEXT)}

    def __init__(self, master, text, command, kind='ghost', width=96, height=34, bold=None):
        super().__init__(master, width=width, height=height, bg=master['bg'],
                         highlightthickness=0, bd=0, cursor='hand2')
        self.text, self.command, self.kind = text, command, kind
        self.w, self.h = width, height
        self.bold = kind != 'ghost' if bold is None else bold
        self.enabled, self.pressed, self.hover = True, False, False
        self.bind('<Button-1>', self._down)
        self.bind('<ButtonRelease-1>', self._up)
        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<Configure>', self._resize)
        self._draw()

    def _resize(self, e):
        if e.width != self.w:
            self.w = e.width
            self._draw()

    def _set_hover(self, on):
        self.hover = on
        self._draw()

    def _draw(self):
        self.delete('all')
        base, down, fg = self.COLORS[self.kind]
        if not self.enabled:
            fill, fg = (FILL, FAINT) if self.kind == 'ghost' else ('#C7C7CC', '#FFFFFF')
        else:
            fill = down if (self.hover or self.pressed) else base
        round_rect(self, 1, 1, self.w - 1, self.h - 1, 9, fill=fill, outline=fill)
        self.create_text(self.w / 2, self.h / 2, text=self.text, fill=fg,
                         font=(FONT, 10, 'bold' if self.bold else 'normal'))

    def _down(self, e):
        if self.enabled:
            self.pressed = True
            self._draw()

    def _up(self, e):
        was, self.pressed = self.pressed, False
        self._draw()
        if was and self.enabled and 0 <= e.x <= self.w and 0 <= e.y <= self.h:
            self.command()

    def set(self, text=None, enabled=None, kind=None):
        if text is not None:
            self.text = text
        if kind is not None:
            self.kind = kind
        if enabled is not None:
            self.enabled = enabled
            self.configure(cursor='hand2' if enabled else 'arrow')
        self._draw()


class Chip(tk.Canvas):
    """작은 둥근 표시(링크 수, 본문유형별 수)."""

    def __init__(self, master, text='', fg=MUTED, bg=FILL):
        super().__init__(master, height=24, width=40, bg=master['bg'], highlightthickness=0, bd=0)
        self.fg, self.cbg = fg, bg
        self.set(text)

    def set(self, text, fg=None, bg=None):
        self.fg = fg or self.fg
        self.cbg = bg or self.cbg
        self.delete('all')
        t = self.create_text(0, 12, text=text, anchor='w', fill=self.fg, font=(FONT, 9, 'bold'))
        w = self.bbox(t)[2] - self.bbox(t)[0] + 20
        self.configure(width=w)
        self.delete('all')
        round_rect(self, 0, 0, w, 24, 11, fill=self.cbg, outline=self.cbg)
        self.create_text(w / 2, 12, text=text, fill=self.fg, font=(FONT, 9, 'bold'))


class Card(tk.Canvas):
    """흰 둥근 카드. 안쪽 내용은 self.body(Frame)에 넣는다."""

    def __init__(self, master, pad=18):
        super().__init__(master, bg=BG, highlightthickness=0, bd=0)
        self.pad = pad
        self.body = tk.Frame(self, bg=CARD)
        self.win = self.create_window(pad, pad, window=self.body, anchor='nw')
        self.bind('<Configure>', self._redraw)

    def _redraw(self, e):
        self.delete('bg')
        round_rect(self, 0, 0, e.width - 1, e.height - 1, 14, fill=CARD, outline=LINE, tags='bg')
        self.tag_lower('bg')
        self.itemconfigure(self.win, width=e.width - 2 * self.pad, height=e.height - 2 * self.pad)


# ---------------------------------------------------------------- 화면
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.configure(bg=BG)
        self.geometry('1320x800')
        self.minsize(1100, 660)
        self.settings = store.load('설정.json', {}) or {}
        self.q = queue.Queue()
        self.worker = None
        self.stop_flag = threading.Event()
        self.result_path = None
        self.links, self.rows, self.notes, self.ctxs = [], [], [], []
        self.start_no = 1
        self.src_folder = self.settings.get('마지막폴더') or os.path.join(os.path.expanduser('~'), 'Documents')
        self._style()
        self._build()
        self._refresh_count()
        self.bind_all('<Control-o>', lambda e: self.load_txt())
        self.bind_all('<Control-Return>', lambda e: self.toggle())
        self.protocol('WM_DELETE_WINDOW', self.on_close)
        self.after(100, self._poll)

    def _style(self):
        s = ttk.Style(self)
        s.theme_use('clam')
        s.configure('Bar.Horizontal.TProgressbar', troughcolor=FILL, background=ORANGE,
                    bordercolor=FILL, lightcolor=ORANGE, darkcolor=ORANGE, thickness=4)
        s.configure('T.Treeview', background=CARD, fieldbackground=CARD, foreground=TEXT,
                    rowheight=28, font=(FONT, 9), borderwidth=0)
        s.configure('T.Treeview.Heading', background='#F7F7F9', foreground=MUTED,
                    font=(FONT, 9, 'bold'), relief='flat', borderwidth=0, padding=(6, 6))
        s.map('T.Treeview', background=[('selected', '#E8E8ED')], foreground=[('selected', TEXT)])
        s.map('T.Treeview.Heading', background=[('active', '#EFEFF2')])
        s.layout('T.Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        for o in ('Vertical', 'Horizontal'):
            s.configure(f'{o}.TScrollbar', background=FILL, troughcolor=CARD, bordercolor=CARD,
                        arrowcolor=MUTED, lightcolor=FILL, darkcolor=FILL, gripcount=0)

    def _build(self):
        head = tk.Frame(self, bg=BG)
        head.pack(fill='x', padx=28, pady=(22, 14))
        tk.Label(head, text=APP, bg=BG, fg=TEXT, font=(FONT, 18, 'bold')).pack(side='left')
        tk.Label(head, text="카페 글 링크 → 바이럴 바이블 '카페&커뮤니티 내역' 양식 엑셀",
                 bg=BG, fg=MUTED, font=(FONT, 10)).pack(side='left', padx=(12, 0), pady=(8, 0))

        body = tk.Frame(self, bg=BG)
        body.pack(fill='both', expand=True, padx=28, pady=(0, 24))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # ---- 왼쪽: URL 입력
        left = Card(body)
        left.configure(width=380)
        left.grid(row=0, column=0, sticky='ns', padx=(0, 16))
        L = left.body
        top = tk.Frame(L, bg=CARD)
        top.pack(fill='x')
        tk.Label(top, text='URL 입력', bg=CARD, fg=TEXT, font=(FONT, 13, 'bold')).pack(side='left')
        self.count_chip = Chip(top, '0개')
        self.count_chip.pack(side='left', padx=(8, 0))
        Button(top, '파일 불러오기', self.load_txt, 'ghost', width=104, height=30).pack(side='right')

        box = tk.Frame(L, bg=CARD, highlightthickness=1, highlightbackground=LINE, highlightcolor=TEXT)
        box.pack(fill='both', expand=True, pady=(12, 0))
        self.txt = tk.Text(box, wrap='none', relief='flat', bd=0, bg=CARD, fg=TEXT, font=('Consolas', 9),
                           insertbackground=TEXT, undo=True, padx=10, pady=8, width=10)
        sb = ttk.Scrollbar(box, orient='vertical', command=self.txt.yview)
        sb.pack(side='right', fill='y')
        self.txt.pack(side='left', fill='both', expand=True)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.bind('<<Modified>>', self._on_text_change)
        self.hint = tk.Label(box, text='카페 글 주소를 한 줄에 하나씩\n붙여 넣거나 TXT 파일을 불러오세요.',
                             bg=CARD, fg=FAINT, font=(FONT, 10), justify='center')
        self.hint.place(relx=0.5, rely=0.45, anchor='center')
        self.hint.bind('<Button-1>', lambda e: self.txt.focus_set())

        tools = tk.Frame(L, bg=CARD)
        tools.pack(fill='x', pady=(10, 0))
        self.b_paste = Button(tools, '붙여넣기', self.paste, 'ghost', width=88, height=30)
        self.b_paste.pack(side='left')
        self.b_dedup = Button(tools, '중복 제거', self.dedup, 'ghost', width=88, height=30)
        self.b_dedup.pack(side='left', padx=(6, 0))
        self.b_clear = Button(tools, '비우기', self.clear_links, 'ghost', width=72, height=30)
        self.b_clear.pack(side='left', padx=(6, 0))
        self.skip_lbl = tk.Label(L, text='', bg=CARD, fg=ORANGE_TEXT, font=(FONT, 9), anchor='w')
        self.skip_lbl.pack(fill='x', pady=(6, 0))

        no = tk.Frame(L, bg=CARD)
        no.pack(fill='x', pady=(8, 0))
        tk.Label(no, text='시작 번호', bg=CARD, fg=TEXT, font=(FONT, 10, 'bold')).pack(side='left')
        self.no_var = tk.StringVar(value=str(self.settings.get('시작번호', 1)))
        self.no_entry = tk.Entry(no, textvariable=self.no_var, width=7, relief='flat', bg=FILL, fg=TEXT,
                                 font=(FONT, 11), justify='center', highlightthickness=1,
                                 highlightbackground=FILL, highlightcolor=TEXT, insertbackground=TEXT)
        self.no_entry.pack(side='left', padx=(10, 0), ipady=4)
        tk.Label(no, text='바이블 마지막 NO + 1', bg=CARD, fg=MUTED, font=(FONT, 9)).pack(side='left', padx=(10, 0))

        self.go = Button(L, '정리 시작', self.toggle, 'primary', width=340, height=44)
        self.go.pack(fill='x', pady=(16, 0))
        self.bar = ttk.Progressbar(L, style='Bar.Horizontal.TProgressbar', mode='determinate')
        self.bar.pack(fill='x', pady=(12, 0))
        self.status = tk.Label(L, text='링크를 넣고 [정리 시작]을 누르세요.', bg=CARD, fg=MUTED,
                               font=(FONT, 9), anchor='w', justify='left', wraplength=330)
        self.status.pack(fill='x', pady=(8, 0))
        left.bind('<Configure>', self._left_resize, add='+')

        # ---- 오른쪽: 결과
        right = Card(body)
        right.grid(row=0, column=1, sticky='nsew')
        R = right.body
        rtop = tk.Frame(R, bg=CARD)
        rtop.pack(fill='x')
        tk.Label(rtop, text='결과', bg=CARD, fg=TEXT, font=(FONT, 13, 'bold')).pack(side='left')
        self.chips = {}
        for k in ('이미지형', '댓글형', '게시글형', '삭제', '확인'):
            c = Chip(rtop, f'{k} 0', fg=ORANGE_TEXT if k == '확인' else MUTED,
                     bg=ORANGE_SOFT if k == '확인' else FILL)
            c.pack(side='left', padx=(8 if k == '이미지형' else 4, 0))
            self.chips[k] = c
        self.b_open = Button(rtop, '엑셀 열기', self.open_result, 'accent', width=96, height=30)
        self.b_open.pack(side='right')
        self.b_folder = Button(rtop, '폴더 열기', self.open_folder, 'ghost', width=84, height=30)
        self.b_folder.pack(side='right', padx=(0, 6))
        self.b_copy = Button(rtop, '표 복사', self.copy_table, 'ghost', width=72, height=30)
        self.b_copy.pack(side='right', padx=(0, 6))
        self.b_retry = Button(rtop, '실패 다시 읽기', self.retry_failed, 'ghost', width=112, height=30)
        for b in (self.b_open, self.b_folder, self.b_copy):
            b.set(enabled=False)

        tbl = tk.Frame(R, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        tbl.pack(fill='both', expand=True, pady=(12, 0))
        self.tree = ttk.Treeview(tbl, columns=TABLE_COLS, show='headings', style='T.Treeview')
        for c in TABLE_COLS:
            self.tree.heading(c, text=c, anchor='w' if c in ('제목', 'URL', '확인할 내용', '채널명') else 'center')
            self.tree.column(c, width=WIDTHS[c], minwidth=40, stretch=False,
                             anchor='w' if c in ('제목', 'URL', '확인할 내용', '채널명') else 'center')
        ys = ttk.Scrollbar(tbl, orient='vertical', command=self.tree.yview)
        xs = ttk.Scrollbar(tbl, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        ys.pack(side='right', fill='y')
        xs.pack(side='bottom', fill='x')
        self.tree.pack(side='left', fill='both', expand=True)
        self.tree.tag_configure('check', background=ORANGE_SOFT)
        self.tree.tag_configure('gone', foreground=FAINT)
        self.tree.bind('<Double-1>', self._open_row)
        self.tree.bind('<Button-3>', self._menu)
        self.tree.bind('<<TreeviewSelect>>', self._show_note)
        self.empty = tk.Label(tbl, text='링크를 넣고 [정리 시작]을 누르면\n바이블 순서(NO~URL)대로 한 줄씩 채워집니다.',
                              bg=CARD, fg=FAINT, font=(FONT, 10), justify='center')
        self.empty.place(relx=0.5, rely=0.45, anchor='center')
        self.foot = tk.Label(R, text="주황 줄은 '확인할 내용'이 있는 글입니다. 엑셀 '확인 목록' 시트에도 모아 둡니다. 더블클릭하면 글이 열립니다.",
                             bg=CARD, fg=MUTED, font=(FONT, 9), anchor='w')
        self.foot.pack(fill='x', pady=(8, 0))
        self.menu = tk.Menu(self, tearoff=0, font=(FONT, 9))
        self.menu.add_command(label='글 열기', command=lambda: self._open_row())
        self.menu.add_command(label='링크 복사', command=self._copy_url)

    def _left_resize(self, e):
        self.status.configure(wraplength=max(e.width - 50, 200))

    # ------------------------------------------------------------ 링크 입력
    def _text(self):
        return self.txt.get('1.0', 'end')

    def _on_text_change(self, e=None):
        self.txt.edit_modified(False)
        self._refresh_count()

    def _refresh_count(self):
        links, skipped = parse_links(self._text())
        has_text = bool(self._text().strip())
        if has_text:
            self.hint.place_forget()
        else:
            self.hint.place(relx=0.5, rely=0.45, anchor='center')
        dup = len(links) - len(set(links))
        self.count_chip.set(f'{len(links):,}개', fg=TEXT if links else MUTED)
        msg = []
        other = sum(1 for u in links if not is_cafe_link(u))
        if other:
            msg.append(f'카페가 아닌 링크 {other:,}개는 빈 줄로 남깁니다')
        if skipped:
            msg.append(f'링크가 없는 줄 {skipped:,}개는 건너뜁니다')
        if dup:
            msg.append(f'같은 링크 {dup:,}개 있음')
        self.skip_lbl.configure(text=' · '.join(msg))
        if not self.worker:
            self.go.set(enabled=bool(links))
            self.b_dedup.set(enabled=bool(dup))

    def _set_text(self, text):
        self.txt.delete('1.0', 'end')
        self.txt.insert('1.0', text)
        self._refresh_count()

    def paste(self):
        try:
            t = self.clipboard_get()
        except tk.TclError:
            return
        cur = self._text().rstrip('\n')
        self._set_text((cur + '\n' if cur else '') + t)

    def dedup(self):
        seen, out = set(), []
        for line in self._text().splitlines():
            k = line.strip()
            if k and k in seen:
                continue
            seen.add(k)
            out.append(line)
        self._set_text('\n'.join(out))

    def clear_links(self):
        if not self.worker:
            self._set_text('')

    def load_txt(self):
        if self.worker:
            return
        p = filedialog.askopenfilename(title='링크 파일 불러오기', initialdir=self.src_folder,
                                       filetypes=[('텍스트', '*.txt'), ('모든 파일', '*.*')])
        if not p:
            return
        raw = open(p, 'rb').read()
        for enc in ('utf-8-sig', 'cp949', 'utf-16'):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            messagebox.showerror(APP, '파일 글자를 읽지 못했습니다. UTF-8로 저장한 TXT인지 확인해 주세요.')
            return
        self._set_text(text)
        self.src_folder = os.path.dirname(p)
        self.settings['마지막폴더'] = self.src_folder
        store.save('설정.json', self.settings)

    # ------------------------------------------------------------ 표
    def _values(self, i):
        row, note = self.rows[i], self.notes[i]
        if row.get('_빈줄'):                 # 화면에는 어떤 링크 자리인지 URL만 보여 준다
            return ['' if k != 'URL' else row.get('URL') or '' for k in core.COLUMNS] + [note or '']
        vals = [str(self.start_no + i) if k == 'NO' else cell_text(k, row.get(k)) for k in core.COLUMNS]
        return vals + [note or '']

    def _tags(self, i):
        if self.rows[i].get('조회수') == '삭제' or self.rows[i].get('_빈줄'):
            return ('gone',)
        return ('check',) if self.notes[i] else ()

    def _put_row(self, i):
        iid = str(i)
        if self.tree.exists(iid):
            self.tree.item(iid, values=self._values(i), tags=self._tags(i))
        else:
            self.tree.insert('', 'end', iid=iid, values=self._values(i), tags=self._tags(i))
        self.empty.place_forget()

    def _refresh_chips(self):
        done = [i for i, r in enumerate(self.rows) if r is not None]
        for k in ('이미지형', '댓글형', '게시글형'):
            self.chips[k].set(f'{k} {sum(1 for i in done if self.rows[i].get("본문유형") == k):,}')
        self.chips['삭제'].set(f'삭제 {sum(1 for i in done if self.rows[i].get("조회수") == "삭제"):,}')
        self.chips['확인'].set(f'확인 {sum(1 for i in done if self.notes[i]):,}')

    def _clear_table(self):
        self.tree.delete(*self.tree.get_children())
        self.empty.place(relx=0.5, rely=0.45, anchor='center')

    def _sel_index(self, e=None):
        iid = self.tree.identify_row(e.y) if e is not None else (self.tree.selection() or [None])[0]
        return int(iid) if iid else None

    def _open_row(self, e=None):
        i = self._sel_index(e)
        if i is not None:
            webbrowser.open(self.links[i])

    def _copy_url(self):
        i = self._sel_index()
        if i is not None:
            self.clipboard_clear()
            self.clipboard_append(self.links[i])

    def _menu(self, e):
        iid = self.tree.identify_row(e.y)
        if iid:
            self.tree.selection_set(iid)
            self.menu.tk_popup(e.x_root, e.y_root)

    def _show_note(self, e=None):
        i = self._sel_index()
        if i is not None and i < len(self.notes) and self.notes[i]:
            self.foot.configure(text=f'NO {self.start_no + i}: {self.notes[i]}', fg=ORANGE_TEXT)
        else:
            self.foot.configure(text='더블클릭하면 글이 열립니다.', fg=MUTED)

    def copy_table(self):
        lines = ['\t'.join(core.COLUMNS)]
        for i, r in enumerate(self.rows):
            if r is not None:
                vals = [''] * len(core.COLUMNS) if r.get('_빈줄') else self._values(i)[:len(core.COLUMNS)]
                lines.append('\t'.join(vals))
        self.clipboard_clear()
        self.clipboard_append('\n'.join(lines))
        self.status.configure(text=f'표 {len(lines) - 1:,}줄을 복사했습니다. 엑셀 B열에 붙여 넣으면 됩니다.', fg=MUTED)

    # ------------------------------------------------------------ 실행
    def toggle(self):
        if self.worker:
            self.stop()
        else:
            self.start()

    def start(self):
        links, _ = parse_links(self._text())
        if not links:
            return
        try:
            start_no = int(self.no_var.get().strip() or 1)
        except ValueError:
            messagebox.showwarning(APP, '시작 번호는 숫자로 넣어 주세요.')
            self.no_entry.focus_set()
            return
        self.settings['시작번호'] = start_no
        store.save('설정.json', self.settings)
        n = len(links)
        self.links, self.start_no = links, start_no
        self.rows, self.notes, self.ctxs = [None] * n, [None] * n, [None] * n
        prog = store.load('진행중.json')
        if prog and prog.get('links') == links and any(prog.get('rows') or []):
            k = sum(1 for r in prog['rows'] if r)
            ans = messagebox.askyesnocancel(
                APP, f'같은 링크로 하던 작업이 있습니다({k:,}/{n:,}개 읽음).\n\n[예] 이어서 하기   [아니요] 처음부터')
            if ans is None:
                return
            if ans:
                self.rows, self.notes, self.ctxs = prog['rows'], prog['notes'], prog['ctxs']
                for r in self.rows:
                    if r and isinstance(r.get('등록일'), str):
                        try:
                            r['등록일'] = datetime.fromisoformat(r['등록일'])
                        except ValueError:
                            pass
        self._clear_table()
        for i, r in enumerate(self.rows):
            if r is not None:
                self._put_row(i)
        todo = [i for i, r in enumerate(self.rows) if r is None]
        self._run_worker(todo, f'네이버 카페에서 글을 읽고 있습니다. 소재는 다 읽은 뒤 스팟 기간을 찾아 채웁니다.')

    def retry_failed(self):
        todo = [i for i, n in enumerate(self.notes) if is_retry(n)]
        if todo and not self.worker:
            self._run_worker(todo, f'읽지 못한 {len(todo):,}개를 다시 읽고 있습니다.')

    def _run_worker(self, todo, msg):
        self.result_path = None
        for b in (self.b_open, self.b_folder, self.b_copy):
            b.set(enabled=False)
        self.b_retry.pack_forget()
        for b in (self.b_paste, self.b_dedup, self.b_clear):
            b.set(enabled=False)
        self.go.set(text='중지', kind='danger', enabled=True)
        self.txt.configure(state='disabled', fg=MUTED)
        self.no_entry.configure(state='disabled')
        self.stop_flag.clear()
        self.bar.configure(maximum=max(len(todo), 1), value=0)
        self.status.configure(text=msg, fg=MUTED)
        self._refresh_chips()
        self.worker = threading.Thread(target=self._run, args=(todo,), daemon=True)
        self.worker.start()

    def stop(self):
        if self.worker and not self.stop_flag.is_set():
            self.stop_flag.set()
            self.go.set(text='멈추는 중…', enabled=False)
            self.status.configure(text='지금 읽는 글까지만 하고 멈춥니다. 읽은 데까지 엑셀로 저장합니다.')

    def _save_progress(self):
        store.save('진행중.json', {'links': self.links, 'rows': self.rows, 'notes': self.notes, 'ctxs': self.ctxs})

    def _run(self, todo):
        try:
            cfg = store.load('소재설정.json', {}) or {}
            cmap = store.load('카페표.json', {}) or {}
            tm = store.title_models()
            f = core.Fetcher(delay=0.5)
            t0 = time.time()
            for k, i in enumerate(todo):
                if self.stop_flag.is_set():
                    break
                try:
                    row, note, ctx = core.make_row(self.links[i], f, cfg, cmap, tm)
                except Exception as ex:                 # 한 글이 이상해도 나머지는 계속
                    row = {c: None for c in core.COLUMNS}
                    row['URL'] = self.links[i]
                    note, ctx = f'처리 오류({type(ex).__name__}) - 다시 돌려 보기', None
                self.rows[i], self.notes[i], self.ctxs[i] = row, note, ctx
                if (k + 1) % 20 == 0:
                    self._save_progress()
                per = (time.time() - t0) / (k + 1)
                self.q.put(('row', i, k + 1, len(todo), per * (len(todo) - k - 1)))
            self._save_progress()
            # 다 읽은 뒤: 스팟 기간을 찾고 소재를 채운 결과로 저장(진행 저장의 메모는 그대로 둔다)
            done = [i for i, r in enumerate(self.rows) if r is not None]
            rows = [dict(self.rows[i]) for i in done]
            notes = [self.notes[i] for i in done]
            periods = core.apply_materials(rows, notes, [self.ctxs[i] for i in done])
            stopped = len(done) < len(self.links)
            name = f"(스파클)카페내역 정리_{date.today():%y%m%d}" + ('_중간저장' if stopped else '') + '.xlsx'
            out = unique_path(self.src_folder, name)
            output.write_rows(rows, out, self.start_no, notes)     # 앞에서부터 읽으므로 done은 0..k-1
            final = dict(zip(done, zip(rows, notes)))
            if not stopped and not any(is_retry(n) for n in notes):
                try:
                    os.remove(store.path('진행중.json'))
                except OSError:
                    pass
            self.q.put(('done', out, final, periods, stopped))
        except PermissionError as ex:
            self.q.put(('error', f'엑셀 파일을 저장하지 못했습니다. 같은 이름 파일이 열려 있으면 닫고 다시 시작해 주세요.\n{ex}'))
        except Exception as ex:
            self.q.put(('error', f'{type(ex).__name__}: {ex}'))

    def _poll(self):
        try:
            for _ in range(200):
                msg = self.q.get_nowait()
                if msg[0] == 'row':
                    _, i, k, n, left = msg
                    self._put_row(i)
                    self.tree.see(str(i))
                    self.bar.configure(value=k)
                    mins = int(left // 60)
                    left_t = (f'남은 시간 약 {mins // 60}시간 {mins % 60}분' if mins >= 60 else
                              f'남은 시간 약 {mins}분' if mins >= 1 else '거의 끝났습니다')
                    self.status.configure(text=f'{k:,} / {n:,}개 읽음 · {left_t}', fg=MUTED)
                    if k % 10 == 0 or k == n:
                        self._refresh_chips()
                elif msg[0] == 'done':
                    self._finish(*msg[1:])
                elif msg[0] == 'error':
                    self._reset()
                    messagebox.showerror(APP, f'정리하다 멈췄습니다.\n{msg[1]}\n\n읽은 글은 저장돼 있어 다시 시작하면 이어서 합니다.')
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _finish(self, out, final, periods, stopped):
        for i, (row, note) in final.items():           # 소재가 채워진 값으로 표를 바꾼다
            self.rows[i], self.notes[i] = row, note
            self._put_row(i)
        self._refresh_chips()
        self._reset()
        self.result_path = out
        for b in (self.b_open, self.b_folder, self.b_copy):
            b.set(enabled=True)
        fails = sum(1 for n in self.notes if is_retry(n))
        if fails:
            self.b_retry.set(text=f'실패 {fails:,}개 다시 읽기')
            self.b_retry.pack(side='right', padx=(0, 6), before=self.b_copy)
        sp = ', '.join(f'{a:%m/%d}~{b:%m/%d}' for a, b in periods) or '없음'
        head = (f'중지했습니다. 읽은 {len(final):,}개를 저장했습니다.' if stopped
                else f'끝났습니다. {len(final):,}개를 엑셀로 저장했습니다.')
        self.status.configure(text=f'{head}\n찾은 스팟 기간: {sp}\n{os.path.basename(out)}', fg=ORANGE_TEXT if stopped else GREEN)

    def _reset(self):
        self.worker = None
        self.txt.configure(state='normal', fg=TEXT)
        self.no_entry.configure(state='normal')
        for b in (self.b_paste, self.b_clear):
            b.set(enabled=True)
        self.go.set(text='정리 시작', kind='primary')
        self._refresh_count()

    def open_result(self):
        if self.result_path and os.path.exists(self.result_path):
            os.startfile(self.result_path)

    def open_folder(self):
        if self.result_path:
            os.startfile(os.path.dirname(self.result_path))

    def on_close(self):
        if self.worker and not messagebox.askyesno(APP, '정리 중입니다. 닫을까요?\n읽은 글은 저장돼 있어 다음에 같은 링크로 시작하면 이어서 합니다.'):
            return
        self.destroy()


def selftest(txt, out):
    """화면 없이 돌려 보는 확인용: selftest <링크.txt> <결과.xlsx>"""
    links, _ = parse_links(open(txt, encoding='utf-8-sig').read())
    cfg = store.load('소재설정.json', {})
    cmap = store.load('카페표.json', {})
    tm = store.title_models()
    f = core.Fetcher(delay=0.5)
    rows, notes, ctxs = [], [], []
    for u in links:
        r, n, c = core.make_row(u, f, cfg, cmap, tm)
        rows.append(r)
        notes.append(n)
        ctxs.append(c)
    periods = core.apply_materials(rows, notes, ctxs)
    output.write_rows(rows, out, 1, notes)
    print(len(rows), 'rows ->', out, 'spot', periods)


if __name__ == '__main__':
    if len(sys.argv) >= 4 and sys.argv[1] == 'selftest':
        selftest(sys.argv[2], sys.argv[3])
    else:
        try:
            from ctypes import windll
            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        App().mainloop()
