"""Run the agent on the demo morning and print its notebook.

Run from the backend folder:  python -m tests.try_agent
(uses the LLM if GROQ_API_KEY is set, otherwise the rule-based playbook)
"""
from app.agent.agent import run
from app.agent.state import Session

s = Session.demo()
out = run(s)
print(f"driver: {out['driver']}   ({out['ms']} ms, {len(out['steps'])} steps)")
if out.get("fallback_reason"):
    print(f"why not the LLM: {out['fallback_reason']}")
print()
for st in out["steps"]:
    if st["kind"] == "tool":
        r = st["result"]
        brief = (("ERROR: " + r["error"][:70]) if r.get("error") else "") or (r.get("status") or r.get("engine_pick") or (f"{len(r['stuck'])} stuck" if "stuck" in r else "")
                 or (f"{len(r['at_risk'])} bookings at risk" if "at_risk" in r else "") or r.get("stock", ""))
        print(f"  {st['t_ms']:>6} ms  {st['tool']}({', '.join(f'{v}' for v in st['args'].values())[:40]}) -> {brief}")
    else:
        text = st.get("summary") or st.get("text") or st.get("why") or ""
        print(f"  {st['t_ms']:>6} ms  [{st['kind']}] {text[:300]}")
print("\nDECISIONS")
for d in out["decisions"]:
    o = d["option"]
    print(f"  {d['ro']}  {d['status']:<18} {o['title'][:60]:<60} ready {o['ready']:<15} ${o['true_cost_usd']}")
    if d["message"]:
        print(f"      SMS ({d['message']['by']}): {d['message']['text']}")
print("\nSUMMARY (from code):", out["summary"])
if out.get("agent_notes"):
    print("\nAGENT'S NOTES (LLM):", out["agent_notes"][:600])
