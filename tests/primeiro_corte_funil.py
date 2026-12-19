"""Preview-only funnel aggregation. No production collector, persistence, or identifiers."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from unittest import TestCase, main

STEPS = ("visit", "signup", "own_upload", "export", "checkout", "purchase")
OPTIONS = ({"organico", "meta", "google", "tiktok", "direto"}, {"rivn30", "sem_parceiro"},
           {"atual", "primeiro_corte"}, {"a", "b", "sem_anuncio"})
SERVER_ONLY = {"signup", "own_upload", "export", "purchase"}

def aggregate(events, start, end, as_of, days=7):
    """Fictional IDs identify entities only within this isolated dataset."""
    window=timedelta(days=days)
    data=sorted((e for e in events if e.get("fixture") is True and e.get("consent") is True
                 and not e.get("internal") and not e.get("example") and e["at"]<=as_of),key=lambda e:e["at"])
    cohorts={}
    result=defaultdict(lambda:{s:0 for s in (*STEPS, "repeat_purchase")})
    claimed_orders=set()
    for e in data:
        person, name=e["fixture_actor"], e["event"]
        if name=="visit":
            bucket=tuple(e.get(k) for k in ("source","partner","page","ad"))
            if all(v in valid for v,valid in zip(bucket,OPTIONS)):
                cohorts.setdefault(person,(e["at"],bucket,set(),set()))
        if person not in cohorts:continue
        at,bucket,seen,payments=cohorts[person]
        if not(start<=at<end and at+window<=as_of and e["at"]<=at+window):continue
        if name in SERVER_ONLY and not e.get("server_confirmed"):continue
        if name=="purchase":
            order=e.get("fixture_order")
            if not order or order in claimed_orders:continue
            claimed_orders.add(order)
            payments.add(order)
            if len(payments)==2:result[bucket]["repeat_purchase"]+=1
        if name in STEPS and name not in seen:
            seen.add(name);result[bucket][name]+=1
    return dict(result)

class Funnel(TestCase):
    def test_isolated_confirmed_and_deduped(self):
        at=datetime(2026,12,19,tzinfo=timezone.utc)
        base=dict(at=at,fixture=True,consent=True,fixture_actor="f1",source="organico",partner="rivn30",page="primeiro_corte",ad="a")
        def event(name,**kw):return base|dict(event=name)|kw
        bought=dict(server_confirmed=True,fixture_order="paid-a")
        rows=[event("visit"),event("visit"),event("signup",server_confirmed=True),event("own_upload",server_confirmed=True),
              event("export",example=True,server_confirmed=True),event("checkout"),event("purchase",fixture_order="pending"),
              event("purchase",**bought),event("purchase",**bought),
              event("purchase",server_confirmed=True,fixture_order="paid-b"),
              event("purchase",server_confirmed=True,fixture_order="not-consented",consent=False),
              event("purchase",server_confirmed=True,fixture_order="outside",at=at+timedelta(days=8))]
        actual=aggregate(rows,at,at+timedelta(days=1),at+timedelta(days=8))
        expect={"visit":1,"signup":1,"own_upload":1,"export":0,"checkout":1,"purchase":1,"repeat_purchase":1}
        self.assertEqual(actual,{("organico","rivn30","primeiro_corte","a"):expect})
        self.assertEqual(aggregate(rows,at,at+timedelta(days=1),at+timedelta(days=3)),{})

if __name__=="__main__":main()
