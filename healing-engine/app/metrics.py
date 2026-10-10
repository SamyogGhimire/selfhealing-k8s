import httpx

from . import config

CPU_LIMIT_CORES = 0.5

# Windows are deliberately short (~4x the 5s scrape interval) so a fix shows up
# within the verifier's window. Only app-level series are used: they are scraped
# at 5s, whereas kubelet/cAdvisor cadence is too sparse for short rate windows.
RATE_WINDOW = "20s"
RATE_WINDOW_S = 20


async def _query(client: httpx.AsyncClient, promql: str):
    """Instant value, or None when Prometheus has no series in the window yet."""
    resp = await client.get(
        f"{config.PROMETHEUS_URL}/api/v1/query", params={"query": promql}, timeout=10
    )
    resp.raise_for_status()
    result = resp.json().get("data", {}).get("result", [])
    if not result:
        return None
    try:
        value = float(result[0]["value"][1])
    except (KeyError, IndexError, ValueError, TypeError):
        return None
    return value if value == value else None


async def snapshot(service: str, client: httpx.AsyncClient) -> dict:
    cpu_cores = await _query(
        client,
        f'avg(rate(process_cpu_seconds_total{{service="{service}"}}[{RATE_WINDOW}]))',
    )
    mem_bytes = await _query(
        client, f'avg(process_resident_memory_bytes{{service="{service}"}})'
    )
    restart_recent = await _query(
        client,
        f'sum(changes(process_start_time_seconds{{service="{service}"}}[{RATE_WINDOW}]))',
    )
    err_num = await _query(
        client,
        f'sum(rate(http_requests_total{{service="{service}", status=~"5.."}}[{RATE_WINDOW}]))',
    )
    err_den = await _query(
        client, f'sum(rate(http_requests_total{{service="{service}"}}[{RATE_WINDOW}]))'
    )
    p95_s = await _query(
        client,
        f'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket'
        f'{{service="{service}"}}[{RATE_WINDOW}])) by (le))',
    )
    mem_leak_bytes = await _query(
        client, f'sum(app_chaos_mem_leak_bytes{{service="{service}"}})'
    )

    err_num = err_num or 0.0
    err_den = err_den or 0.0
    error_rate = (err_num / err_den) if err_den > 0 else 0.0

    return {
        "service": service,
        "has_data": cpu_cores is not None and mem_bytes is not None,
        "cpu_pct": round(((cpu_cores or 0.0) / CPU_LIMIT_CORES) * 100.0, 1),
        "mem_mb": round((mem_bytes or 0.0) / (1024 * 1024), 1),
        "mem_leak_mb": round((mem_leak_bytes or 0.0) / (1024 * 1024), 1),
        "restarts_5m": restart_recent or 0.0,
        "error_rate": round(error_rate, 4),
        "p95_latency_ms": round((p95_s or 0.0) * 1000.0, 1),
        "request_rate": round(err_den, 3),
    }


async def snapshot_all(services) -> dict:
    async with httpx.AsyncClient() as client:
        out = {}
        for svc in services:
            out[svc] = await snapshot(svc, client)
        return out
