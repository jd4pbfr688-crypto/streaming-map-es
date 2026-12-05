"""Production companies (P272) of films and their ownership chain
(parent organization P749 / owned by P127) from Wikidata."""
import json, time, urllib.request, urllib.parse

from .config import WIKIDATA_SPARQL, USER_AGENT

Q = """
SELECT ?film ?co ?anc WHERE {
  VALUES ?film { %s }
  ?film wdt:P272 ?co .
  OPTIONAL { ?co (wdt:P749|wdt:P127)+ ?anc . }
}"""


def _run(qids):
    body = urllib.parse.urlencode({"query": Q % " ".join("wd:" + q for q in qids), "format": "json"}).encode()
    req = urllib.request.Request(WIKIDATA_SPARQL, data=body,
                                 headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["results"]["bindings"]
        except Exception:
            time.sleep(6 * (attempt + 1))
    raise RuntimeError("Wikidata query kept failing")


def ownership(qids, log=print, batch=150):
    """-> {film_qid: sorted list of company and ancestor qids}. Films with no data map to []."""
    tail = lambda v: v.rsplit("/", 1)[1]
    out = {q: set() for q in qids}
    qids = sorted(qids)
    for i in range(0, len(qids), batch):
        for b in _run(qids[i:i + batch]):
            s = out.setdefault(tail(b["film"]["value"]), set())
            s.add(tail(b["co"]["value"]))
            if "anc" in b:
                s.add(tail(b["anc"]["value"]))
        if i and i % (batch * 20) == 0:
            log(f"  wikidata {i}/{len(qids)}")
        time.sleep(0.5)
    return {k: sorted(v) for k, v in out.items()}
