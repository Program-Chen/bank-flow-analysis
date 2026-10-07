import logging
from time import perf_counter

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware

from app.api import analysis, bank_identifiers, entities, files, flows, graph, health, nl_query, projects, reports, review, risks, search, settings as settings_api, tags, tasks, templates, transactions
from app.core.config import settings
from app.core.logging import configure_logging
from app.db.init_db import init_databases

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    configure_logging()
    init_databases()
    app = FastAPI(title="银行流水智能分析系统", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["tauri://localhost"],
        allow_origin_regex=r"^http://(localhost|127\.0\.0\.1):\d+$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # 风险线索、账户清单和统计结果的 JSON 重复字段较多，本地传输同样会占用
    # Python 序列化、WebView 解析和内存。统一压缩大响应，小响应保持原样。
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)

    @app.middleware("http")
    async def monitor_slow_requests(request, call_next):
        started_at = perf_counter()
        response = await call_next(request)
        duration_ms = (perf_counter() - started_at) * 1000
        response.headers["Server-Timing"] = f"app;dur={duration_ms:.1f}"
        if duration_ms >= 1000:
            # 只记录路由路径，避免查询参数中的账号等敏感信息进入日志。
            logger.warning(
                "slow_api method=%s path=%s status=%s duration_ms=%.1f",
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
            )
        return response

    app.include_router(health.router, prefix=settings.api_prefix)
    app.include_router(projects.router, prefix=settings.api_prefix)
    app.include_router(files.router, prefix=settings.api_prefix)
    app.include_router(transactions.router, prefix=settings.api_prefix)
    app.include_router(review.router, prefix=settings.api_prefix)
    app.include_router(analysis.router, prefix=settings.api_prefix)
    app.include_router(risks.router, prefix=settings.api_prefix)
    app.include_router(flows.router, prefix=settings.api_prefix)
    app.include_router(graph.router, prefix=settings.api_prefix)
    app.include_router(reports.router, prefix=settings.api_prefix)
    app.include_router(search.router, prefix=settings.api_prefix)
    app.include_router(templates.router, prefix=settings.api_prefix)
    app.include_router(entities.router, prefix=settings.api_prefix)
    app.include_router(nl_query.router, prefix=settings.api_prefix)
    app.include_router(tags.router, prefix=settings.api_prefix)
    app.include_router(tasks.router, prefix=settings.api_prefix)
    app.include_router(settings_api.router, prefix=settings.api_prefix)
    app.include_router(bank_identifiers.router, prefix=settings.api_prefix)
    return app


app = create_app()
