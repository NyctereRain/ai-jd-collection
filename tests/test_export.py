"""导出层纯函数的单元测试：城市归一、交错取样。"""
from pipeline import export


class TestCityKey:
    def test_multi_city_string_takes_first(self):
        assert export.city_key("San Francisco, CA | Seattle, WA") == "San Francisco"

    def test_semicolon_separated(self):
        assert export.city_key("北京;上海") == "北京"

    def test_strips_city_suffix(self):
        assert export.city_key("北京市") == "北京"

    def test_alias_normalization(self):
        assert export.city_key("New York") == "New York City"

    def test_empty(self):
        assert export.city_key("") == ""


class TestInterleave:
    def test_round_robin_by_company(self):
        jobs = [{"company_slug": c} for c in ["a", "a", "a", "b", "b", "c"]]
        out = export.interleave(jobs)
        # 每轮每家取一个：a b c a b a
        assert [j["company_slug"] for j in out] == ["a", "b", "c", "a", "b", "a"]

    def test_limit(self):
        jobs = [{"company_slug": c} for c in ["a", "b", "a", "b"]]
        assert len(export.interleave(jobs, limit=3)) == 3

    def test_empty(self):
        assert export.interleave([]) == []
