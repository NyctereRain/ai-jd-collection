# -*- coding: utf-8 -*-
"""全局配置：公司清单、采集参数、技能词典。"""
import os
from pathlib import Path


def _load_dotenv() -> None:
    """从项目根目录的 .env 读取密钥（已在 .gitignore 中排除）。

    只填充尚未设置的变量，不覆盖真实环境变量。
    """
    root = Path(__file__).resolve().parent.parent
    env_file = root / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
SITE_DIR = ROOT / "site"
DB_PATH = DATA_DIR / "jd.sqlite3"

PROXY = "http://127.0.0.1:10809"
PROXY_ENABLED = True
USER_AGENT_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
# 飞书招聘(ATSX)边缘节点按 UA 里的操作系统做筛选：Windows UA 返回 405，macOS 才放行
USER_AGENT_MAC = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

# 国内域名直连（代理绕行反而更慢）
DIRECT_HOSTS = (
    "tencent.com", "bytedance.com", "alibaba.com", "feishu.cn",
    "zhipuai.cn", "minimaxi.com", "kimi.com", "baidu.com", "deepseek.com",
)

# ---------------------------------------------------------------- 公司清单
# segment: lab=模型实验室  infra=基础设施/数据  app=AI 应用层  bigtech=大厂 AI 部门
COMPANIES = [
    # ---- 美国 / 模型实验室
    dict(slug="openai", name="OpenAI", cn="OpenAI", region="US", segment="lab",
         source="ashby", board="openai", careers="https://openai.com/careers"),
    dict(slug="anthropic", name="Anthropic", cn="Anthropic", region="US", segment="lab",
         source="greenhouse", board="anthropic", careers="https://www.anthropic.com/careers"),
    dict(slug="thinkingmachines", name="Thinking Machines", cn="Thinking Machines", region="US", segment="lab",
         source="ashby", board="thinkingmachines", careers="https://thinkingmachines.ai/careers"),
    dict(slug="cohere", name="Cohere", cn="Cohere", region="US", segment="lab",
         source="ashby", board="cohere", careers="https://cohere.com/careers"),
    dict(slug="perplexity", name="Perplexity", cn="Perplexity", region="US", segment="app",
         source="ashby", board="perplexity", careers="https://www.perplexity.ai/hub/careers"),
    dict(slug="sierra", name="Sierra", cn="Sierra", region="US", segment="app",
         source="ashby", board="sierra", careers="https://sierra.ai/careers"),
    dict(slug="harvey", name="Harvey", cn="Harvey", region="US", segment="app",
         source="ashby", board="harvey", careers="https://www.harvey.ai/careers"),
    dict(slug="elevenlabs", name="ElevenLabs", cn="ElevenLabs", region="US", segment="app",
         source="ashby", board="elevenlabs", careers="https://elevenlabs.io/careers"),
    dict(slug="lovable", name="Lovable", cn="Lovable", region="US", segment="app",
         source="ashby", board="lovable", careers="https://lovable.dev/careers"),
    dict(slug="suno", name="Suno", cn="Suno", region="US", segment="app",
         source="ashby", board="suno", careers="https://suno.com/careers"),
    dict(slug="databricks", name="Databricks", cn="Databricks", region="US", segment="infra",
         source="greenhouse", board="databricks", careers="https://www.databricks.com/company/careers"),
    dict(slug="scaleai", name="Scale AI", cn="Scale AI", region="US", segment="infra",
         source="greenhouse", board="scaleai", careers="https://scale.com/careers"),
    # ---- 中国
    dict(slug="bytedance", name="ByteDance", cn="字节跳动", region="CN", segment="bigtech",
         source="bytedance", board="bytedance", careers="https://jobs.bytedance.com/experienced/position"),
    dict(slug="tencent", name="Tencent", cn="腾讯", region="CN", segment="bigtech",
         source="tencent", board="tencent", careers="https://careers.tencent.com"),
    dict(slug="alibaba", name="Alibaba", cn="阿里巴巴", region="CN", segment="bigtech",
         source="alibaba", board="alibaba", careers="https://talent.alibaba.com"),
    dict(slug="minimax", name="MiniMax", cn="MiniMax 稀宇科技", region="CN", segment="lab",
         source="feishu", board="vrfi1sk8a0", careers="https://www.minimaxi.com/careers"),
    dict(slug="zhipu", name="Zhipu AI", cn="智谱 AI (GLM)", region="CN", segment="lab",
         source="feishu", board="zhipu-ai", careers="https://www.zhipuai.cn/careers"),
    dict(slug="deepseek", name="DeepSeek", cn="DeepSeek 深度求索", region="CN", segment="lab",
         source="moka", board="high-flyer/140576", careers="https://talent.deepseek.com/",
         detail_base="https://app.mokahr.com/social-recruitment/high-flyer/140576#/job/"),
    dict(slug="kimi", name="Moonshot AI", cn="月之暗面 Kimi", region="CN", segment="lab",
         source="moka", board="moonshot/148506",
         careers="https://app.mokahr.com/apply/moonshot/148506",
         detail_base="https://app.mokahr.com/apply/moonshot/148506#/job/"),
]

# 暂无公开 JD 接口、仅作覆盖度说明的公司
COVERAGE_GAPS = [
    dict(name="Google DeepMind", region="US", note="Google Careers 需 batchexecute 私有签名"),
    dict(name="Meta AI / MSL", region="US", note="metacareers GraphQL，需会话与签名"),
    dict(name="xAI", region="US", note="自建站，接口未公开"),
    dict(name="Mistral AI", region="EU", note="自建站，接口未公开"),
    dict(name="Cursor / Anysphere", region="US", note="自建站，接口未公开"),
]

# ---------------------------------------------------------------- 采集参数
MAX_PAGES = 80          # 单源最多翻页数（防御性上限）
PAGE_SIZE = 100         # 每页条数
MIN_INTERVAL = 0.35     # 同域名最小请求间隔（秒）
TIMEOUT = 40
RETRIES = 3
MAX_JOBS_PER_COMPANY = 6000
# 无头渲染详情：单轮最多补多少个（每个约 35 秒）；可用 AIJD_MAX_DETAILS 覆盖
MAX_DETAILS_PER_RUN = int(os.environ.get("AIJD_MAX_DETAILS", "40"))

# ---------------------------------------------------------------- 技能词典
SKILLS = {
    # 语言 / 框架
    "Python": r"\bpython\b", "C++": r"c\+\+|cpp", "C#": r"c#|\.net\b|dotnet",
    "Go": r"\bgolang\b|\bgo\b(?=\s*(?:,|/|、|语言|engineer))", "Rust": r"\brust\b",
    "Java": r"\bjava\b", "TypeScript": r"typescript|\bts\b", "JavaScript": r"javascript|\bjs\b",
    "Swift": r"\bswift\b", "Kotlin": r"\bkotlin\b", "Objective-C": r"objective-?c|\bobjc\b",
    "React": r"\breact\b", "Vue": r"\bvue\b", "Next.js": r"next\.?js",
    "Node.js": r"node\.?js", "Flutter": r"\bflutter\b|dart\b",
    "React Native": r"react\s*native", "Electron": r"\belectron\b", "Tauri": r"\btauri\b",
    "Android": r"\bandroid\b", "iOS": r"\bios\b|swiftui|uikit", "HarmonyOS": r"鸿蒙|harmonyos|arkts",
    "Qt": r"\bqt\b", "WPF": r"\bwpf\b", "Unity": r"\bunity\b|unreal",
    "WebGL": r"webgl|three\.?js|webgpu",
    # AI / ML
    "PyTorch": r"pytorch|\btorch\b", "TensorFlow": r"tensorflow", "JAX": r"\bjax\b",
    "LLM": r"\bllm\b|大模型|大语言模型", "Transformer": r"transformer",
    "RL": r"\brl\b|reinforcement learning|强化学习", "RLHF": r"rlhf|rlaif",
    "Post-training": r"post-?train|后训练|继续训练", "SFT": r"\bsft\b|监督微调",
    "RAG": r"\brag\b|检索增强", "Agent": r"\bagent\b|智能体", "Prompt": r"prompt|提示词",
    "Evals": r"\bevals?\b|评测|evaluation", "Fine-tuning": r"fine-?tun|微调|lora",
    "Distillation": r"distill|蒸馏", "Quantization": r"量化|quantiz|int4|int8|fp8",
    "Inference": r"inference|推理", "vLLM": r"vllm", "Triton": r"triton", "TensorRT": r"tensorrt",
    "CUDA": r"\bcuda\b", "GPU": r"\bgpu\b", "Kernel": r"kernel|算子",
    "CV": r"computer vision|\bcv\b|视觉", "NLP": r"\bnlp\b|自然语言",
    "Speech": r"speech|\btts\b|\basr\b|语音", "Multimodal": r"multi-?modal|多模态",
    "Diffusion": r"diffusion|扩散模型", "Recommender": r"recommend|推荐",
    "Search": r"\bsearch\b|搜索", "Safety": r"\bsafety\b|安全对齐|safeguard",
    "Interpretability": r"interpretab|可解释", "Alignment": r"align|对齐",
    # 数据 / 基础
    "Spark": r"\bspark\b", "Flink": r"\bflink\b", "Kafka": r"\bkafka\b",
    "Airflow": r"airflow|dagster|prefect", "SQL": r"\bsql\b", "Data Warehouse": r"数仓|data warehouse",
    "Kubernetes": r"kubernetes|\bk8s\b", "Docker": r"\bdocker\b", "Terraform": r"terraform",
    "AWS": r"\baws\b", "GCP": r"\bgcp\b|google cloud", "Azure": r"\bazure\b", "阿里云": r"阿里云|aliyun",
    "Microservices": r"microservice|微服务", "Distributed": r"distributed|分布式",
    "Performance": r"performance|性能优化|低延迟|latency",
    "Observability": r"observability|可观测|monitoring|监控",
}
