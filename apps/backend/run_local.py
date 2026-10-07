import argparse
import json
import os

import uvicorn


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="银行流水分析本地服务")
    parser.add_argument("--self-test", action="store_true", help="初始化数据库并检查核心运行库后退出")
    return parser.parse_args()


def run_self_test() -> None:
    from app.core.config import settings
    from app.main import app

    import duckdb
    import polars

    print(json.dumps({
        "status": "ok",
        "app": app.title,
        "root_dir": str(settings.root_dir),
        "duckdb": duckdb.__version__,
        "polars": polars.__version__,
    }, ensure_ascii=False))


if __name__ == "__main__":
    args = parse_args()
    if args.self_test:
        run_self_test()
        raise SystemExit(0)
    reload_enabled = os.getenv("BANK_FLOW_RELOAD", "0") == "1"
    host = os.getenv("BANK_FLOW_HOST", "127.0.0.1")
    port = int(os.getenv("BANK_FLOW_PORT", "8710"))
    uvicorn.run("app.main:app", host=host, port=port, reload=reload_enabled)
