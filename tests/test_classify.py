"""规则分类器的单元测试：职能族、级别、技能、年限、薪资区间。"""
from pipeline import classify


class TestFamily:
    def test_title_beats_long_body(self):
        # 标题是算法岗，正文里大量出现"平台/基础设施"也不该被抢走
        body = "我们提供平台与基础设施支持，负责 Kubernetes 集群与存储系统建设。" * 5
        family, conf = classify.classify_family("机器学习工程师", "算法", body)
        assert family == "ml"
        assert 0 < conf <= 1

    def test_copywriter_is_not_engineering(self):
        family, _ = classify.classify_family("Copywriter, Web", "Marketing & Brand", "")
        assert family == "gtm"

    def test_client_role_is_applied(self):
        family, _ = classify.classify_family("客户端开发工程师", "研发", "负责 iOS/Android 客户端")
        assert family == "applied"

    def test_research_role(self):
        family, _ = classify.classify_family("Research Scientist, Alignment", "Research", "")
        assert family == "research"

    def test_empty_title_falls_back_to_other(self):
        family, conf = classify.classify_family("", "", "")
        assert family == "other"
        assert conf == 0.0


class TestSeniority:
    def test_intern_before_senior(self):
        assert classify.classify_seniority("Senior Research Intern") == "intern"

    def test_lead_over_senior(self):
        assert classify.classify_seniority("Senior Engineering Manager") == "lead"

    def test_staff(self):
        assert classify.classify_seniority("Staff Software Engineer") == "staff"

    def test_default_mid(self):
        assert classify.classify_seniority("Software Engineer") == "mid"

    def test_chinese_senior(self):
        assert classify.classify_seniority("高级后端工程师") == "senior"

    def test_chinese_newgrad(self):
        assert classify.classify_seniority("2026届校招-算法工程师") == "newgrad"


class TestSkills:
    def test_extracts_known_skills(self):
        got = classify.extract_skills("熟悉 Python、PyTorch 与 Kubernetes，做过 RAG 与评测")
        assert {"Python", "PyTorch", "Kubernetes", "RAG", "Evals"} <= set(got)

    def test_respects_limit(self):
        text = "Python C++ Go Rust Java Kubernetes Docker PyTorch CUDA Spark Flink Kafka"
        assert len(classify.extract_skills(text, limit=3)) == 3

    def test_only_scans_first_chars(self):
        # 技能只扫正文前 3000 字，后面的内容不参与
        text = "填充" * 2000 + " Python "
        assert "Python" not in classify.extract_skills(text)

    def test_empty_text(self):
        assert classify.extract_skills("") == []


class TestYears:
    def test_english_patterns(self):
        assert classify.years_required("5+ years of experience in backend") == 5
        assert classify.years_required("3 years experience") == 3

    def test_chinese_patterns(self):
        assert classify.years_required("要求3年以上工作经验") == 3
        assert classify.years_required("工作经验：5 年") == 5

    def test_picks_minimum(self):
        assert classify.years_required("2年以上，另有岗位要求5年") == 2

    def test_none_when_absent(self):
        assert classify.years_required("欢迎应届生投递") is None


class TestComp:
    def test_usd_with_em_dash(self):
        got = classify.parse_comp("Annual Salary: $320,000 — $400,000 USD")
        assert got == {"min": 320000, "max": 400000, "currency": "USD", "period": "year"}

    def test_usd_with_k_suffix(self):
        got = classify.parse_comp("Compensation $230K – $490K + equity")
        assert got["min"] == 230000
        assert got["max"] == 490000
        assert got["currency"] == "USD"

    def test_cny_monthly(self):
        got = classify.parse_comp("薪资 25k-40k/月")
        assert got["min"] == 25000 and got["max"] == 40000
        assert got["currency"] == "CNY"

    def test_rejects_absurd_range(self):
        assert classify.parse_comp("$1,000 - $900,000")["min"] is None

    def test_no_comp(self):
        assert classify.parse_comp("面议")["min"] is None


class TestEnrich:
    def test_enrich_adds_derived_fields(self):
        job = {
            "title": "高级客户端开发工程师",
            "department": "研发",
            "description": "负责 iOS 客户端，5年以上经验，熟悉 Swift 与性能优化。",
            "requirement": "",
            "locations": ["北京"],
        }
        out = classify.enrich(job)
        assert out["family"] == "applied"
        assert out["seniority"] == "senior"
        assert out["years"] == 5
        assert "Swift" in out["skills"]
        assert "北京" in out["summary"]
        assert set(out) >= {"family", "family_label", "seniority_label", "summary", "comp"}
