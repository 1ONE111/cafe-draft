# -*- coding: utf-8 -*-
"""결과 행 -> 바이블 '카페&커뮤니티 내역' 양식 엑셀.

양식_카페내역.xlsx 는 바이블 시트를 엑셀에서 그대로 복사해 데이터만 비운 파일이다
(머리글 1~11행, 열 너비, 틀 고정, 자동 필터, 드롭다운, URL 중복 강조가 그대로 있다).
12행 서식을 데이터 행마다 복사해 채운다. 첫 시트는 바이블과 같은 모양이고,
자동으로 정하지 못한 칸은 둘째 시트 '확인 목록'에 따로 적는다.
"""
import os
import sys
from copy import copy

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.cell_range import MultiCellRange

from core import COLUMNS

FIRST_ROW = 12
FIRST_COL = 2  # B열


def resource(name):
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def write_rows(rows, out_path, start_no=1, notes=None):
    wb = openpyxl.load_workbook(resource('양식_카페내역.xlsx'))
    ws = wb.worksheets[0]
    proto = {c: ws.cell(FIRST_ROW, c) for c in range(1, FIRST_COL + len(COLUMNS))}
    height = ws.row_dimensions[FIRST_ROW].height
    for i, row in enumerate(rows):
        r = FIRST_ROW + i
        if i:
            for c, p in proto.items():
                if p.has_style:
                    ws.cell(r, c)._style = copy(p._style)
            ws.row_dimensions[r].height = height
        if row.get('_빈줄'):        # 커뮤니티 링크 자리: NO까지 비운 빈 줄(서식만)
            continue
        for j, key in enumerate(COLUMNS):
            val = start_no + i if key == 'NO' else row.get(key)
            ws.cell(r, FIRST_COL + j, val)
    last = FIRST_ROW + max(len(rows), 1) - 1
    for dv in ws.data_validations.dataValidation:      # 드롭다운 범위를 데이터 끝까지
        cols = [''.join(ch for ch in rg.split(':')[0] if ch.isalpha()) for rg in str(dv.sqref).split()]
        dv.sqref = MultiCellRange(' '.join(f'{c}{FIRST_ROW}:{c}{last}' for c in cols))
    if ws.auto_filter.ref:
        ws.auto_filter.ref = f'A11:{get_column_letter(FIRST_COL + len(COLUMNS) - 1)}{last}'

    if notes is not None:
        ns = wb.create_sheet('확인 목록')
        head = ['NO', '채널명', '제목', 'URL', '확인할 내용']
        ns.append(head)
        for c in range(1, len(head) + 1):
            cell = ns.cell(1, c)
            cell.font = Font(name='맑은 고딕', size=9, bold=True)
            cell.fill = PatternFill('solid', fgColor='F2F2F2')
            cell.alignment = Alignment(horizontal='center', vertical='center')
        for i, (row, note) in enumerate(zip(rows, notes)):
            if note:
                ns.append([start_no + i, row.get('채널명'), row.get('제목'), row.get('URL'), note])
        for r in ns.iter_rows(min_row=2):
            for cell in r:
                cell.font = Font(name='맑은 고딕', size=9)
        for col, w in zip('ABCDE', (6, 18, 40, 45, 60)):
            ns.column_dimensions[col].width = w
        ns.freeze_panes = 'A2'
    wb.active = 0
    wb.save(out_path)
    return out_path
