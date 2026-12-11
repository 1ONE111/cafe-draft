# -*- coding: utf-8 -*-
"""자료 폴더(exe 옆 '자료\\'): 설정, 소재 키워드, 카페표, 제목 모델, 진행 저장."""
import json
import os
import shutil
import sys

from title_model import NB

DEFAULTS = ('소재설정.json', '카페표.json', '제목모델.json')


def app_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def data_dir():
    d = os.path.join(app_dir(), '자료')
    os.makedirs(d, exist_ok=True)
    bundled = os.path.join(getattr(sys, '_MEIPASS', app_dir()), '기본자료')
    for name in DEFAULTS:                       # 기본 자료는 프로그램에 든 것을 늘 새로 꺼내 둔다
        dst = os.path.join(d, name)
        src = os.path.join(bundled, name)
        if os.path.exists(src) and (not os.path.exists(dst) or open(src, 'rb').read() != open(dst, 'rb').read()):
            shutil.copy(src, dst)
    return d


def path(name):
    return os.path.join(data_dir(), name)


def load(name, default=None):
    try:
        with open(path(name), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(name, obj):
    tmp = path(name) + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, path(name))


def title_models():
    d = load('제목모델.json')
    if not d:
        return None
    return {k: NB.from_json(v) for k, v in d.items() if k in ('제목유형', '제목내용')}
