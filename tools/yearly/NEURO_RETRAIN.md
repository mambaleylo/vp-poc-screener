# Neuro yearly candidate runner
No Binance account, credentials, HTTP requests, Git commands, or bot import.
Requires Python 3.12, numpy, lightgbm; repository files vp_poc_screener.py, vp_neuro_model.json, tools/neuro_model/{nx_feat,lgbpure}.py, tools/winrate/treevec.py, tools/zones_model/dl.py. The script reconstructs the old label directly rather than importing the trading module / creating 24+ unused target arrays. Existing repo code supplies pure feature recipe and compact tree encoder.
Input DATA/1h/SYMUSDT.csv[.gz] = t,o,h,l,c,quote volume (UTC seconds); DATA/funding/SYMUSDT.csv[.gz] = time,rate. Fixed 127 Binance research symbols from the downloader.

    python3 -m pip install numpy lightgbm
    python3 yearly_neuro.py --repo "$REPO" --data "$DATA" --cut-at 2026-12-31 --out "$OUT"
    # optional --train-to 2026-11-30 with --cut-at 2027-01-31 for exact-model forward validation;
    # by default candidate trained through cut-at; qualification is a proxy model trained
    # before a disjoint 45d validation window (report labels this explicitly).
    python3 test_yearly_neuro.py "$REPO/vp_poc_screener.py" "$REPO/tools/neuro_model/nx_feat.py"

The published v5 has identical trees/thresholds to v2, so recreate that 48h training label and retain v5 execution: limit 0.3 ATR within 3h, SL 1 ATR, TP 3R, 12h, ADX<30, BTC1h filter, top q0.995, cap12. Original export uses 400 rounds, 3 seeds/side; the nx_lab3 label requires the grid's full 120h horizon, even for the 48h label. Old cutoff is checked against the sampled data end. Current old trained_to is 2026-09-30 22:00 UTC.

Report (same folder) starts with ok=false and candidate is removed on refusal. On success, candidate JSON uses the bot filename but is only a candidate outside the repo, and report explicitly describes that the portfolio-level check and human approval remain.
Validation requires ≥60 days new data; old model correlation ≥.99 across both sides, Jaccard of top-0.5% signals ≥.80, threshold drift ≤15%; exact runtime feature parity; prospective evaluation with 45d holdout, at least 15 completed trades each model and 3 each direction, net/average R no worse, drawdown max 110% of incumbent, signal volume within ×0.5..2, and extra 0.1% round-trip cost stress; export-native and bot-tree parity. A thin sample is a rejection, not permission to lower the threshold. Do not report simulated performance as actual results.
The final annual candidate trained through all data cannot genuinely be OOS on the same data; the holdout result is for the proxy. Portfolio replay and final shadow evaluation are needed before a decision. Existing historical research metrics are marked as historical instead of regenerated with in-sample predictions.
No model training was executed here: full downloaded data and LightGBM weren't available in the local environment. Only synthetic unit/AST checks and fail-closed missing-dependency path were tested.
