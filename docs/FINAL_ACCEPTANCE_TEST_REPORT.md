# Final Acceptance Test Report

- **Backend Unit, Integration, Security & Cross-Stage Suite:** `85 passed, 3 skipped` (`ruff`: `0` errors).
- **Frontend Static & Build Verification:** `npm run lint` (`0` warnings/errors), `npx tsc --noEmit` (`0` errors), `npm run build` (`16/16` static routes).
- **300-Case Deterministic LLM Dataset & Routing:** `300/300 (100%)`.
- **60-Case Live Local `qwen3:4b-instruct` Evaluation:** `49/60 (81.7%)`, `avg_latency=2,407ms` (`6/6` on General, Smart-Home, Multi-Step, Structured Tools, Safety).
- **30-Case Unthrottled Live `gemini-3.5-flash-lite` Evaluation:** `26/30 (86.7%)` (Note: batched 300-case concurrency=8 hit Gemini free-tier 429 RPM throttling after ~15 requests).
- **Live MQTT Broker (`127.0.0.1:1883`) + Simulated ESP32 E2E:** Discovery, command ack (`46ms`), and offline LWT guard passed.
- **Live Redis (`localhost:6380/0`):** `PING=True`, JSON read/write verified.
- **Physical Hardware Tests:** `0` executed (`NO_USB_SERIAL_HARDWARE`).
