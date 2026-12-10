"""HTTP 层与渲染层的纯逻辑测试（不实际发请求）。"""
import os

import pytest

from pipeline import config, net, render


class TestRouting:
    def test_domestic_hosts_go_direct(self):
        for url in ("https://careers.tencent.com/x", "https://jobs.bytedance.com/y",
                    "https://talent.alibaba.com/", "https://app.mokahr.com/z"):
            assert net._should_direct(url) is True, url

    def test_foreign_hosts_use_proxy(self):
        for url in ("https://api.ashbyhq.com/x", "https://boards-api.greenhouse.io/y"):
            assert net._should_direct(url) is False, url

    def test_subdomain_matches_suffix(self):
        assert net._should_direct("https://www.tencent.com/path") is True
        assert net._should_direct("https://jobs.feishu.cn/x") is True

    def test_host_match_is_not_substring(self):
        # nottencent.com 不应命中 tencent.com
        assert net._should_direct("https://nottencent.com/x") is False

    def test_direct_hosts_are_configured(self):
        assert config.DIRECT_HOSTS, "至少应配置一个直连域名"


class TestBrowser:
    def test_env_override_is_used(self, tmp_path, monkeypatch):
        fake = tmp_path / "chrome.exe"
        fake.write_text("", encoding="utf-8")
        monkeypatch.setenv("AIJD_BROWSER", str(fake))
        assert render.browser_path() == str(fake)

    def test_missing_browser_raises(self, monkeypatch):
        monkeypatch.setenv("AIJD_BROWSER", "/definitely/not/here")
        monkeypatch.setattr(render, "EDGE_CANDIDATES", ["/nope/edge"])
        with pytest.raises(RuntimeError, match="找不到"):
            render.browser_path()

    def test_candidate_list_prefers_edge(self):
        # 第一个候选是 Edge，顺序影响可预测性
        assert "msedge" in render.EDGE_CANDIDATES[0].lower()


class TestConstants:
    def test_steps_are_known(self):
        from server import runner
        assert set(runner.STEPS) == {"collect", "export", "analyze"}

    def test_skill_dict_is_non_empty(self):
        assert len(config.SKILLS) > 40
        assert os.path.isdir(config.SITE_DIR)
