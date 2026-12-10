# -*- coding: utf-8 -*-
"""请求 ID 的校验与清洗：双 ID 隔离策略的单元测试。"""
import re

from server import request_id


def test_valid_ids_pass_through():
    for ok in ("abcd1234", "0f8fad5b-d9cb-469f-a165-70867728950e", "A_b-9" * 4):
        assert request_id.is_valid(ok), ok
        rid, src = request_id.ensure(ok)
        assert rid == ok and src == "upstream"


def test_invalid_ids_are_replaced():
    bad = ["", "short", "has space 123", "中文id12345678", "a" * 65, "semi;colon", "<script>"]
    for value in bad:
        assert not request_id.is_valid(value), value
        rid, src = request_id.ensure(value)
        assert src == "generated"
        assert re.fullmatch(r"[0-9a-f]{32}", rid), rid


def test_generated_ids_are_unique_and_url_safe():
    ids = {request_id.new_rid() for _ in range(50)}
    assert len(ids) == 50
    assert all(re.fullmatch(r"[0-9a-f]{32}", i) for i in ids)


def test_sanitize_strips_control_and_quotes():
    dirty = 'abc"\r\ninjected=1\x00<>'
    clean = request_id.sanitize(dirty)
    assert clean == "abcinjected1"
    assert request_id.sanitize(None) == ""
    assert len(request_id.sanitize("x" * 500)) == request_id.MAX_LEN
