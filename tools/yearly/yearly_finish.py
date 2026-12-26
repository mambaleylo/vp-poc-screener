"""The yearly fallback's last step: each model's artifact (<arts>/<model>/<model>_report.json, its vp_*_model.json when accepted)
-> the accepted files into the checkout's root (the workflow commits them to main), a line per model into YEARLY_LOG.md, and the
report (markdown, Russian; its first line — the summary) on stdout. usage: yearly_finish.py <arts dir> "<the gate's reason>" """
import os, sys, json, time, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
ARTS, WHY = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
NAMES = {"cfl": ("🔄 Классика", "vp_cfl_model.json"), "dlm": ("⚡ Лимитки 4ч", "vp_dlm_model.json"), "smc": ("🧱 SMC", "vp_smc_model.json"),
         "htf": ("📏 HTF", "vp_htf_model.json"), "ema": ("📐 EMA", "vp_ema_model.json"),
         "dlm2h": ("⚡ Лимитки 2ч", "vp_dlm_model.json")}   # after "dlm": its file carries the 4h streams of that step when they were accepted
DONE = ("cfl", "smc", "htf", "ema", "dlm", "dlm2h")   # the models whose recipe the fallback runs (the rest: not moved here yet — they stay)
# A failed (or skipped) producer can still upload a partial model artifact.
# Use the Actions dependency results, not presence of a folder, as job proof.
JOBS = {"cfl":"cfl", "smc":"smc_htf", "htf":"smc_htf", "ema":"ema", "dlm":"dlm", "dlm2h":"dlm"}
try:
    outcomes = json.loads(os.environ.get("YEARLY_JOB_RESULTS", "{}"))
except (TypeError, ValueError):
    outcomes = {}
rows, acc = [], []
report_selected = []  # informational only; actual existing copy decisions
for k, (nm, fn) in NAMES.items():
    import glob
    rp = (glob.glob(os.path.join(ARTS, "*", f"{k}_report.json")) + [os.path.join(ARTS, k, f"{k}_report.json")])[0]
    adir = os.path.dirname(rp)
    if k not in DONE:
        rows.append((nm, "—", "рецепт ещё не перенесён в запасной вариант — модель прежняя")); continue
    if not os.path.exists(rp):
        rows.append((nm, "❌", "нет отчёта (шаг не запускался или сломался) — модель прежняя")); continue
    r = json.load(open(rp))
    # Fitters write ok=True before the shell runner tests the new model in
    # the bot. Failed jobs still upload their partial artifacts (always()).
    checks = r.get("checks")
    final = checks.get("C") if isinstance(checks, dict) else None
    if r.get("ok") is True and not (isinstance(final, dict) and final.get("failed") == []):
        rows.append((nm, "❌", "итоговые тесты бота не подтверждены — модель прежняя")); continue
    job = outcomes.get(JOBS[k], {}) if isinstance(outcomes, dict) else {}
    if r.get("ok") is True and not (isinstance(job, dict) and job.get("result") == "success"):
        rows.append((nm, "❌", "успешное завершение задания не подтверждено — модель прежняя")); continue
    if r.get("ok") is True and os.path.exists(os.path.join(adir, fn)):
        shutil.copy(os.path.join(adir, fn), os.path.join(ROOT, fn)); acc.append(nm)
        report_selected.append(k)
        rows.append((nm, "✅", r.get("why", "")))
    else:
        rows.append((nm, "⏸", (r.get("why") or "не принято") + " — модель прежняя"))
head = (f"переобучены: {', '.join(acc)}" if acc else "ничего не переобучено") + f" ({len(acc)} из {len(NAMES)})"
out = [head, "", f"Почему запасной вариант: {WHY}", "", "| Модель | Итог | Подробности |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in rows]
out += ["", "Принятые модели бот возьмёт из main в течение суток и напишет в Telegram. Остальные работают как раньше.",
        "Строгие правила: нынешняя модель воспроизвелась её рецептом, есть новый год данных, новая модель не сломана, тесты бота прошли."]
log = os.path.join(HERE, "YEARLY_LOG.md")
with open(log, "a") as f:
    f.write(f"\n## {time.strftime('%Y-%m-%d %H:%M', time.gmtime())} UTC — {head}\n" + "\n".join(f"- {a}: {b} {c}" for a, b, c in rows) + "\n")
# Optional status sidecar for report-only publisher. No changes to decisions.
if os.environ.get("YEARLY_SELECTED_REPORT"):
    try:
        dst = os.environ["YEARLY_SELECTED_REPORT"]
        with open(dst + ".tmp", "w") as f:
            json.dump({"selected": report_selected}, f)
        os.replace(dst + ".tmp", dst)
    except OSError:
        print("::warning::could not write report-only selection sidecar", file=sys.stderr)
print("\n".join(out))
