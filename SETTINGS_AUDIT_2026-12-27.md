# Settings audit — v0.99.813 (2026-12-27)
Base: v0.99.812 / 635235943ed74c9c9141d8dd20df029eedb5e571.

## Scope
Audit of visible settings, header actions, and settings located on other tabs. No changes to live trading permissions, risk defaults, strategy signals, order placement, stops or model weights. No API keys or actual exchange requests were used for testing.

| Area | Result |
|---|---|
| ⚡ DLM 4h/2h, more coins, P/R, SMC, EMA, Classic, HTF, Neuro, 📈 RBX, Cascade, 🚀 RBS | Configured scanner switches are present; the current scanners read their existing enable flags. RBS is virtual only. |
| Zones | Ordinary Telegram zones are event-driven; own search enables both own finder and OC model, Strong Zones have independent scan, entry and notification flags. Ordinary/own zones entry requires existing parent permission. The common max-age setting affects waiting and open ladders, including strong zones; corrected help text. |
| Zones fine candle learning and pullback TG | Real options formerly available only in analytically heavy subpanels. Now canonical settings under Indicators and Notifications, with links from the old displays. Read only two booleans via /api/zones/settings; valid POSTs preserve previous state file and training trigger. Invalid payload or state failure is explicit; failed durable save is not reported as success. Pullback alerts also need ordinary zone TG permission; no real orders. |
| Risk and exchange | Existing per-module risks, dry-run, exchange routing, liquidity cap, boost, auto-risk (ordinary zones only among current automated strategies) inspected. No settings values changed. Hedge stays in its dedicated configuration form with a Settings link; no activation. |
| Notifications | Active module alerts, trade outcomes, network, watchdog, reporting, archive, and withdrawal advice remain available and bound. Hourly statistics only reported retired Volume and scalp, not current models; removed from normal UI and skip work when both disabled. No changes to critical notifications. |
| P/R Neuro filter | Old per-coin backtest/filter loop no longer started; not used by prx_loop. Hide legacy switch, retain stored setting for backward compatibility. |
| CPU worker counts | Old per-coin Neuro/P/R/EMA/SNR and other legacy optimizers used calc_run; current loop entry points do not. Hide group; preserve existing API settings and values. |
| Header actions | Old Neuro/P/R/SNR resets and restarts operated historical stores/triggers, not current models. Hidden even when current Neuro/P/R enabled. Old risk auto-tune reset also hidden. Volume tab starts hidden and only shows on explicit server-enabled status. |
| Legacy tuners | Volume tuning already guarded by VOLUME_PROFILE_ENABLED=False. Historical risk tuner only adjusts scalp RR/SL-buffer and FT5 inversion, not the current ensemble; skip inactive modules individually, suppress stale tuning log. Historic records not deleted. |
| Resource waste | Old main scan no longer fetches Gate universe when retired Volume is off. Scalp batch no longer ranks and fetches hundreds of candles when scalp signals are disabled; shared Gate risk-tier cache still refreshes at existing cadence and retains prior cache if response is empty. Existing direct pre-entry tier query untouched. Simulation sweep/save/heartbeat remain. |
| Settings resource usage | Status loads for monthly report, withdrawal advice, model age, backup, watcher, liquidity and boost only on opening their groups; prevents expensive monthly preview on unrelated settings visits. |

85 visible setting inputs audited in Chromium; normal inputs matched get_settings, apply_settings and input mapping; local theme/credentials and the two zone state fields checked separately. The main settings mapping is unchanged. New tests run actual isolated Flask routes, legacy loops with network mocked, and Chromium. Compare AST of all matched active scanner, order and management functions against v812. Legacy code and history retained; explicit legacy configuration otherwise still respected. No live device/Binance verification, and no actual model retraining run.
