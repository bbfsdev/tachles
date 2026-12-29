"""One question to a Postgres, read only: JSON on stdin -> JSON on stdout. A process of its own: an answer too big for it ends only this."""
import json
import os
import resource
import sys

from psycopg import conninfo, pq


def ask(q):
    con = pq.PGconn.connect(conninfo.make_conninfo(**q["to"]).encode())
    if con.status != pq.ConnStatus.OK:
        return {"error": con.error_message.decode(errors="replace")}
    for x in (b"begin read only", b"set local statement_timeout = '30s'", b"set local lock_timeout = '3s'"):
        if (r := con.exec_(x)).status != pq.ExecStatus.COMMAND_OK:
            return {"error": r.error_message.decode(errors="replace")}
    con.send_query_params(q["question"].encode(), None)  # this way one statement only: none can end the read-only transaction and go on
    con.set_single_row_mode()
    head, rows, size = [], [], 0
    while r := con.get_result():
        if r.status not in (pq.ExecStatus.SINGLE_TUPLE, pq.ExecStatus.TUPLES_OK, pq.ExecStatus.COMMAND_OK):
            return {"error": r.error_message.decode(errors="replace") or "COPY isn't possible here"}
        head = head or [r.fname(i).decode() for i in range(r.nfields)]
        for n in range(r.ntuples):
            rows.append([None if (v := r.get_value(n, i)) is None else v[:20000].decode(errors="replace") for i in range(r.nfields)])
            size += sum(len(v or "") for v in rows[-1])
        if len(rows) >= q["rows"] or size > q["size"]:
            return {"head": head, "rows": rows, "more": True}
    return {"head": head, "rows": rows, "more": False}


resource.setrlimit(resource.RLIMIT_AS, (600 << 20, 600 << 20))
print(json.dumps(ask(json.load(sys.stdin))), flush=True)
os._exit(0)  # at once, also in the middle of an answer
