# Redis Reliability Report

## 1. Implementation ([redis_client.py](file:///home/system/Desktop/AMBIENT/backend/app/core/redis_client.py))
- Async `redis.asyncio` client with `socket_connect_timeout=2.0`, `socket_timeout=2.0`, `retry_on_timeout=True`, `health_check_interval=30`, `max_connections=20`.
- Bounded `30s` reconnect cooldown in `ping()`.
- Credential redaction (`_redact_redis_url`) in all logs.
- TTL-enforced in-memory fallback (`_memory_cache`) when Redis is unreachable.
- Distinct `/health` reporting: `managed_connected` vs `local_connected` vs `fallback_memory`.

## 2. Verification
- **Local Redis (`redis://localhost:6380/0`):** Connected, pinged, set/get JSON with TTL, and reported `health_label() == "local_connected"` in `test_redis_manager_health_labels_and_local_redis_if_running`.
- **Fallback & Fault Injection:** `test_fault_injection_mqtt_redis_and_offline_device` and `test_redis_manager_health_labels_and_local_redis_if_running` passed.

## 3. Managed Cloud Redis (Preview Blocker)
- Vercel Preview `/health` reports `redis: "fallback_memory"` because no managed `REDIS_URL` is configured.
- **Economical Option:** Upstash Redis (free tier: 10,000 commands/day, \$0/month; pay-as-you-go \$0.20 per 100k commands) — configure `REDIS_URL=rediss://default:<token>@<endpoint>.upstash.io:6379` in Vercel **Preview** only.
