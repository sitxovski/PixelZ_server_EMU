"""Request journal: every API call is stored decrypted in the `requests` table.

Categories (each also appended to its own JSONL file in data/logs/ for quick grepping):
  ok              normal call
  unknown_method  method we have no handler for (answered with {"time"} only) -> logs/unknown_methods.jsonl
  unknown_params  handled, but the client sent keys the handler does not declare -> logs/unknown_params.jsonl
  error           handler raised an unexpected exception (traceback kept)   -> logs/errors.jsonl
  api_error       handler returned a protocol error code (-994 …)          -> logs/api_errors.jsonl
  bad_signature   herot1 mismatch                                          -> logs/bad_signature.jsonl
  bad_token       unknown / expired / superseded token                      -> logs/bad_token.jsonl
  decode_error    body could not be decrypted / parsed                       -> logs/decode_errors.jsonl
  non_api         any other HTTP request (GET /, SDK callbacks …)            -> logs/non_api.jsonl
"""
import json
import os
import threading
import time

from . import config, db

FILES = {
    "unknown_method": "unknown_methods.jsonl", "unknown_params": "unknown_params.jsonl", "error": "errors.jsonl",
    "api_error": "api_errors.jsonl", "bad_signature": "bad_signature.jsonl", "bad_token": "bad_token.jsonl",
    "decode_error": "decode_errors.jsonl", "non_api": "non_api.jsonl",
}
_flock = threading.Lock()


def record(entry: dict) -> int:
    e = dict(entry)
    e.setdefault("ts", time.time())
    rid = db.x(
        "INSERT INTO requests(ts,method,http_method,path,ip,user_id,category,http_status,req_headers,req_body,req_plain,"
        "params,resp_json,resp_code,duration_ms,error,note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (e["ts"], e.get("method"), e.get("http_method"), e.get("path"), e.get("ip"), e.get("user_id"), e["category"],
         e.get("http_status"), db.jdump(e.get("req_headers")) if e.get("req_headers") is not None else None,
         e.get("req_body"), e.get("req_plain"), db.jdump(e.get("params")) if e.get("params") is not None else None,
         e.get("resp_json"), e.get("resp_code"), e.get("duration_ms"), e.get("error"), e.get("note")))
    fname = FILES.get(e["category"])
    if fname:
        e["id"] = rid
        line = json.dumps(e, ensure_ascii=False, default=str)
        with _flock, open(os.path.join(config.LOG_DIR, fname), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return rid
