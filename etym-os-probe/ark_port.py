# ark_port.py -- MicroPython port of the ARK ledger core (academic_research_kernel)
#
# Faithful surfaces ported from the real implementation:
#   * canonical_json / sha256_hex            (_stdlib.py: canonical_json, sha256_hex)
#   * lineage-receipt-1.0 construction and   (_state_validators.py: validate_lineage_receipt_semantics)
#     semantic verification (schema, digests, DAG, endpoints, statuses)
#   * claim-evidence graph validation        (_state_validators.py: validate_ceg_semantics)
#     (duplicate ids, receipt refs resolve, receipt digests match, no broken chains)
#   * append-only ledger with per-record hash chain and a rebuilt digest index
#
# Deliberate substitutions (documented, semantics preserved):
#   sqlite3          -> append-only JSONL ledger + rebuilt digest index (btree when available)
#   argparse         -> plain function arguments / keyword arguments
#   subprocess       -> none needed on-device
#   canonical JSON   -> canon() below: sorted keys, UTF-8, compact separators, no ASCII escaping
#
# Every hash is SHA-256 over the canonical bytes. The ledger is authoritative; the
# index is derived and may be rebuilt.

import json as _json

try:
    import uhashlib as _hashlib
except ImportError:  # host
    import hashlib as _hashlib

try:
    import ujson as _jsonmod
except ImportError:  # host
    import json as _jsonmod


PROTOCOL = "ark-port-1.0"
LINEAGE_PROTOCOL = "lineage-receipt-1.0"
AUDIT_PROTOCOL = "ark-audit-receipt/1"
HEX64 = set("0123456789abcdef")


# --------------------------------------------------------------------------- #
# canonical JSON + digests (matches _stdlib.canonical_json key order/separators)
# --------------------------------------------------------------------------- #
def _jstr(s):
    out = ['"']
    for ch in s:
        o = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\f":
            out.append("\\f")
        elif o < 0x20:
            out.append("\\u%04x" % o)
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def canon(v):
    """Deterministic JSON text: sorted object keys, compact separators, UTF-8 chars kept."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, str):
        return _jstr(v)
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(canon(x) for x in v) + "]"
    if isinstance(v, dict):
        keys = sorted(v.keys())
        return "{" + ",".join(_jstr(str(k)) + ":" + canon(v[k]) for k in keys) + "}"
    raise TypeError("cannot canonicalize %r" % (v,))


def _hexdigest(h):
    """Portable digest -> hex.

    CPython's hashlib objects have .hexdigest(). MicroPython's uhashlib objects do NOT -
    calling it raises AttributeError, which is the single thing that stopped this module
    running on the small end. Try both so one file serves every runtime.
    """
    try:
        return h.hexdigest()
    except AttributeError:
        try:
            import ubinascii as _b
        except ImportError:
            import binascii as _b
        return _b.hexlify(h.digest()).decode()


def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return _hexdigest(_hashlib.sha256(data))


def digest_of(obj):
    return sha256_hex(canon(obj))


def _hex64(s):
    return isinstance(s, str) and len(s) == 64 and all(c in HEX64 for c in s.lower())


# --------------------------------------------------------------------------- #
# append-only ledger
# --------------------------------------------------------------------------- #
class Ledger:
    """Append-only JSONL ledger.

    Each line: {"seq": int, "prev": hex64|"", "type": str, "payload": obj, "hash": hex64}
    hash = sha256(canon(line without "hash")). seq is contiguous from 0, prev is the
    previous line's hash. Rewriting, deleting, reordering or inserting a line breaks
    verification; the log is never updated in place.
    """

    def __init__(self, path, index_path=None, use_index=True):
        self.path = path
        self.index_path = index_path or (path + ".idx")
        self.use_index = use_index
        self.lines = []          # parsed lines (memory: whole ledger)
        self.head_hash = ""
        self.head_seq = -1
        self._load()

    # -- storage helpers --------------------------------------------------- #
    def _read_lines(self):
        try:
            f = open(self.path, "rb")
        except OSError:
            return []
        try:
            raw = f.read()
        finally:
            f.close()
        out = []
        for line in raw.split(b"\n"):
            line = line.strip()
            if line:
                out.append(_jsonmod.loads(line.decode("utf-8")))
        return out

    def _load(self):
        self.lines = self._read_lines()
        self.head_seq = -1
        self.head_hash = ""
        for ln in self.lines:
            if not self._verify_line(ln, self.head_hash):
                raise ValueError("ledger tamper detected at seq %s" % ln.get("seq"))
            self.head_seq = ln["seq"]
            self.head_hash = ln["hash"]
        if self.use_index:
            self._rebuild_index()

    def _verify_line(self, ln, prev):
        if not isinstance(ln, dict):
            return False
        h = ln.get("hash")
        body = dict(ln)
        body.pop("hash", None)
        if not _hex64(h):
            return False
        if sha256_hex(canon(body)) != h:
            return False
        if ln.get("prev") != prev:
            return False
        if ln.get("seq") != self.head_seq + 1:
            return False
        return True

    def _rebuild_index(self):
        # digest -> JSON string {locator,size,etype,first_seq}
        idx = {}
        for ln in self.lines:
            if ln.get("type") == "artifact":
                p = ln["payload"]
                idx[p["id"]] = canon({"locator": p.get("locator"), "size": p.get("size"),
                                      "etype": p.get("etype"), "first_seq": ln["seq"]})
        try:
            f = open(self.index_path, "wb")
            try:
                f.write(canon(idx).encode("utf-8"))
            finally:
                f.close()
        except OSError:
            pass

    # -- writes ------------------------------------------------------------ #
    def append(self, etype, payload):
        body = {"seq": self.head_seq + 1, "prev": self.head_hash, "type": etype,
                "payload": payload}
        body["hash"] = sha256_hex(canon(body))
        line = canon(body) + "\n"
        try:
            f = open(self.path, "ab")
            try:
                f.write(line.encode("utf-8"))
            finally:
                f.close()
        except OSError as e:
            return {"ok": False, "error": "ENOSPC_or_IO: %s" % e}
        self.lines.append(body)
        self.head_seq = body["seq"]
        self.head_hash = body["hash"]
        if self.use_index and etype == "artifact":
            try:
                f = open(self.index_path, "rb")
                try:
                    idx = _jsonmod.loads(f.read().decode("utf-8"))
                except Exception:
                    idx = {}
                finally:
                    f.close()
                p = payload
                idx[p["id"]] = canon({"locator": p.get("locator"), "size": p.get("size"),
                                      "etype": p.get("etype"), "first_seq": body["seq"]})
                f = open(self.index_path, "wb")
                try:
                    f.write(canon(idx).encode("utf-8"))
                finally:
                    f.close()
            except OSError:
                pass
        return {"ok": True, "seq": body["seq"], "hash": body["hash"]}

    # -- reads ------------------------------------------------------------- #
    def all(self):
        return list(self.lines)

    def types(self, etype):
        return [ln["payload"] for ln in self.lines if ln.get("type") == etype]

    def artifacts(self):
        return self.types("artifact")

    def claims(self):
        return self.types("claim")

    def receipts(self):
        return self.types("lineage_receipt")

    def index(self):
        try:
            f = open(self.index_path, "rb")
            try:
                return _jsonmod.loads(f.read().decode("utf-8"))
            finally:
                f.close()
        except Exception:
            return {}

    def artifact_by_id(self, aid):
        if self.use_index:
            idx = self.index()
            if aid in idx:
                return _jsonmod.loads(idx[aid])
        for p in self.artifacts():
            if p.get("id") == aid:
                return p
        return None

    def verify(self):
        """Full re-read verification: chain, seq, hashes, duplicate ids."""
        errs = []
        prev = ""
        seq = 0
        seen = set()
        for ln in self._read_lines():
            if ln.get("seq") != seq:
                errs.append("seq gap/rewrite at line %d: got %s want %d" %
                            (seq, ln.get("seq"), seq))
            if ln.get("prev") != prev:
                errs.append("prev-hash break at seq %s" % ln.get("seq"))
            body = dict(ln)
            body.pop("hash", None)
            if sha256_hex(canon(body)) != ln.get("hash"):
                errs.append("hash mismatch at seq %s" % ln.get("seq"))
            if ln.get("type") == "artifact":
                if ln["payload"].get("id") in seen:
                    errs.append("duplicate artifact id %s" % ln["payload"].get("id"))
                seen.add(ln["payload"].get("id"))
            prev = ln.get("hash")
            seq += 1
        return {"ok": not errs, "errors": errs, "records": len(self.lines),
                "head_seq": seq - 1, "head_hash": prev}


# --------------------------------------------------------------------------- #
# lineage-receipt-1.0 (schema and rules from _state_validators.validate_lineage_receipt_semantics)
# --------------------------------------------------------------------------- #
VALID_TOPOLOGY = ("valid_dag", "cycle_detected", "missing_input", "broken_chain")
VALID_VERIF = ("intact", "partial", "unchecked", "broken_chain", "hash_mismatch",
               "missing_artifact", "missing_input", "cycle_detected")
VALID_CONTENT = ("fully_verified", "partially_verified", "unverified", "unchecked",
                "hash_mismatch", "missing_artifact")


def _edge_key(e):
    return (str(e.get("type", "")), str(e.get("source_id", "")), str(e.get("target_id", "")),
            str(e.get("activity_id") or ""), canon(e.get("metadata", {})))


def _lineage_payload(doc):
    ents = sorted(doc.get("entities") or [], key=lambda x: str(x.get("id")))
    acts = sorted(doc.get("activities") or [], key=lambda x: str(x.get("id")))
    edges = sorted(doc.get("edges") or [], key=_edge_key)
    return {
        "protocol": LINEAGE_PROTOCOL,
        "target_id": str(doc.get("target_id") or ""),
        "root_ancestors": sorted(str(x) for x in (doc.get("root_ancestors") or [])),
        "entities": ents,
        "activities": acts,
        "edges": edges,
        "trace_steps": list(doc.get("trace_steps") or []),
    }


def _acyclic(nodes, parents):
    WHITE, GREY, BLACK = 0, 1, 2
    color = dict((n, WHITE) for n in nodes)
    for start in sorted(nodes):
        if color[start] != WHITE:
            continue
        stack = [(start, iter(sorted(parents.get(start, ()))))]
        color[start] = GREY
        while stack:
            node, it = stack[-1]
            advanced = False
            for nxt in it:
                if color[nxt] == GREY:
                    return False
                if color[nxt] == WHITE:
                    color[nxt] = GREY
                    stack.append((nxt, iter(sorted(parents.get(nxt, ())))))
                    advanced = True
                    break
            if not advanced:
                color[node] = BLACK
                stack.pop()
    return True


def _parents_map(ents, acts, eds):
    """Parent map + endpoint/cycle bookkeeping, identical to the real validator's loop.

    Returns (parents, endpoint_broken, self_loop, used_by_act, gen_by_act) where
    parents maps every node to its upstream nodes (entities, activities and the
    code_file entities a script_id points at), used_by_act/gen_by_act collect the
    per-activity entity edges used by trace_steps.
    """
    ent_by = {str(e.get("id")): e for e in ents if isinstance(e, dict) and "id" in e}
    act_by = {str(a.get("id")): a for a in acts if isinstance(a, dict) and "id" in a}
    parents = {}
    endpoint_broken = False
    self_loop = False
    used_by_act, gen_by_act = {}, {}
    for e in eds:
        if not isinstance(e, dict):
            endpoint_broken = True
            continue
        et = str(e.get("type", ""))
        src = str(e.get("source_id", ""))
        tgt = str(e.get("target_id", ""))
        if et == "used":
            if src not in act_by or tgt not in ent_by:
                endpoint_broken = True
            else:
                parents.setdefault(src, set()).add(tgt)
                used_by_act.setdefault(src, set()).add(tgt)
        elif et == "generated":
            if src not in act_by or tgt not in ent_by:
                endpoint_broken = True
            else:
                parents.setdefault(tgt, set()).add(src)
                gen_by_act.setdefault(src, set()).add(tgt)
        elif et == "derived_from":
            if src not in ent_by or tgt not in ent_by:
                endpoint_broken = True
            elif src == tgt:
                self_loop = True
            else:
                parents.setdefault(src, set()).add(tgt)
            aid = e.get("activity_id")
            if aid:
                if str(aid) not in act_by:
                    endpoint_broken = True
                else:
                    parents.setdefault(src, set()).add(str(aid))
        else:
            endpoint_broken = True
    for aid, a in act_by.items():
        sid = a.get("script_id")
        if sid:
            if str(sid) not in ent_by or ent_by[str(sid)].get("type") != "code_file":
                endpoint_broken = True
            else:
                parents.setdefault(aid, set()).add(str(sid))
    return parents, endpoint_broken, self_loop, used_by_act, gen_by_act


def _has_entity_ancestor(node, ent_by, parents):
    """True when walking parents from node reaches any entity other than node."""
    seen = set()
    q = list(parents.get(node, ()))
    while q:
        u = q.pop()
        if u in seen:
            continue
        seen.add(u)
        if u in ent_by and u != node:
            return True
        q.extend(parents.get(u, ()))
    return False


ALLOWED_TOP_KEYS = {"protocol", "receipt_id", "lineage_digest", "receipt_digest",
                  "content_digest", "timestamp", "target_id", "verification_status",
                  "topology_status", "content_verification", "error_detail",
                  "root_ancestors", "entities", "activities", "edges", "trace_steps"}
ALLOWED_ENT_KEYS = {"id", "type", "sha256", "locator", "metadata"}
ALLOWED_ACT_KEYS = {"id", "type", "command", "script_id", "commit_sha", "parameters",
                  "environment", "timestamp"}
ALLOWED_EDGE_KEYS = {"type", "source_id", "target_id", "activity_id", "metadata"}
ALLOWED_TS_KEYS = {"step_number", "activity_id", "inputs", "outputs"}
ENTITY_TYPES = {"data_snapshot", "code_file", "environment_spec", "statistic_artifact",
               "table_cell", "figure_artifact", "generic_entity"}
ACTIVITY_TYPES = {"data_cleaning", "computation_run", "statistical_analysis",
                "table_extraction", "render_run", "generic_activity"}
EDGE_TYPES = {"used", "generated", "derived_from"}


def _schema_errors(doc):
    """Schema-level rules of lineage-receipt.schema.json (draft 2020-12), enough to
    reproduce it without jsonschema: closed objects, enums, required keys, types."""
    errs = []
    if not isinstance(doc, dict):
        return ["lineage receipt must be a JSON object"]
    for k in sorted(set(doc) - ALLOWED_TOP_KEYS):
        errs.append("additional property not allowed: %s" % k)
    for k in ("protocol", "receipt_id", "lineage_digest", "receipt_digest",
              "timestamp", "target_id", "verification_status", "topology_status",
              "content_verification", "root_ancestors", "entities", "activities",
              "edges"):
        if k not in doc:
            errs.append("missing required property: %s" % k)
    if not isinstance(doc.get("root_ancestors"), list):
        errs.append("root_ancestors must be an array of strings")
    elif not all(isinstance(x, str) for x in doc["root_ancestors"]):
        errs.append("root_ancestors must contain only strings")
    for key, allowed in (("verification_status", VALID_VERIF),
                        ("topology_status", VALID_TOPOLOGY),
                        ("content_verification", VALID_CONTENT)):
        if doc.get(key) not in allowed:
            errs.append("%s must be one of %s" % (key, sorted(allowed)))
    if not isinstance(doc.get("entities"), list):
        errs.append("entities must be an array")
        doc_entities = []
    else:
        doc_entities = doc["entities"]
    if not isinstance(doc.get("activities"), list):
        errs.append("activities must be an array")
        doc_acts = []
    else:
        doc_acts = doc["activities"]
    if not isinstance(doc.get("edges"), list):
        errs.append("edges must be an array")
        doc_edges = []
    else:
        doc_edges = doc["edges"]
    if not isinstance(doc.get("trace_steps", []), list):
        errs.append("trace_steps must be an array")
        doc_ts = []
    else:
        doc_ts = doc["trace_steps"]
    for i, e in enumerate(doc_entities):
        if not isinstance(e, dict):
            errs.append("entities[%d] must be an object" % i)
            continue
        for k in sorted(set(e) - ALLOWED_ENT_KEYS):
            errs.append("entities[%d] additional property not allowed: %s" % (i, k))
        if "id" not in e or "type" not in e:
            errs.append("entities[%d] missing required id/type" % i)
            continue
        if not isinstance(e["id"], str) or not e["id"]:
            errs.append("entities[%d].id must be a non-empty string" % i)
        if e["type"] not in ENTITY_TYPES:
            errs.append("entities[%d].type %r not allowed" % (i, e["type"]))
        if "sha256" in e and not _hex64(e["sha256"]):
            errs.append("entities[%d].sha256 must be 64 hex chars" % i)
        if "locator" in e and not isinstance(e["locator"], str):
            errs.append("entities[%d].locator must be a string" % i)
        if "metadata" in e and not isinstance(e["metadata"], dict):
            errs.append("entities[%d].metadata must be an object" % i)
    for i, a in enumerate(doc_acts):
        if not isinstance(a, dict):
            errs.append("activities[%d] must be an object" % i)
            continue
        for k in sorted(set(a) - ALLOWED_ACT_KEYS):
            errs.append("activities[%d] additional property not allowed: %s" % (i, k))
        if "id" not in a or "type" not in a:
            errs.append("activities[%d] missing required id/type" % i)
            continue
        if not isinstance(a["id"], str) or not a["id"]:
            errs.append("activities[%d].id must be a non-empty string" % i)
        if a["type"] not in ACTIVITY_TYPES:
            errs.append("activities[%d].type %r not allowed" % (i, a["type"]))
        if "script_id" in a and not isinstance(a["script_id"], str):
            errs.append("activities[%d].script_id must be a string" % i)
        if "parameters" in a and not isinstance(a["parameters"], dict):
            errs.append("activities[%d].parameters must be an object" % i)
        if "environment" in a and not isinstance(a["environment"], dict):
            errs.append("activities[%d].environment must be an object" % i)
    for i, e in enumerate(doc_edges):
        if not isinstance(e, dict):
            errs.append("edges[%d] must be an object" % i)
            continue
        for k in sorted(set(e) - ALLOWED_EDGE_KEYS):
            errs.append("edges[%d] additional property not allowed: %s" % (i, k))
        if "type" not in e or "source_id" not in e or "target_id" not in e:
            errs.append("edges[%d] missing required type/source_id/target_id" % i)
            continue
        if e["type"] not in EDGE_TYPES:
            errs.append("edges[%d].type %r not allowed" % (i, e["type"]))
        if not isinstance(e["source_id"], str) or not isinstance(e["target_id"], str):
            errs.append("edges[%d] source_id/target_id must be strings" % i)
        if "activity_id" in e and not isinstance(e["activity_id"], str):
            errs.append("edges[%d].activity_id must be a string" % i)
        if "metadata" in e and not isinstance(e["metadata"], dict):
            errs.append("edges[%d].metadata must be an object" % i)
    for i, ts in enumerate(doc_ts):
        if not isinstance(ts, dict):
            errs.append("trace_steps[%d] must be an object" % i)
            continue
        for k in sorted(set(ts) - ALLOWED_TS_KEYS):
            errs.append("trace_steps[%d] additional property not allowed: %s" % (i, k))
        for k in ("step_number", "activity_id", "inputs", "outputs"):
            if k not in ts:
                errs.append("trace_steps[%d] missing required %s" % (i, k))
        if not isinstance(ts.get("step_number"), int) or isinstance(ts.get("step_number"), bool):
            errs.append("trace_steps[%d].step_number must be an integer" % i)
        if not isinstance(ts.get("activity_id"), str):
            errs.append("trace_steps[%d].activity_id must be a string" % i)
        for k in ("inputs", "outputs"):
            if not isinstance(ts.get(k), list) or not all(isinstance(x, str) for x in ts.get(k, [])):
                errs.append("trace_steps[%d].%s must be an array of strings" % (i, k))
    return errs


def build_lineage_receipt(target_id, entities, activities, edges, *,
                          verification_status="intact",
                          topology_status="valid_dag",
                          content_verification="fully_verified",
                          root_ancestors=None,
                          timestamp="",
                          error_detail=""):
    """Build a lineage-receipt-1.0 document with both digests recomputed.

    Mirrors the real builder's conventions: root_ancestors are entities with no
    entity parent (script_id code files are dependencies, not roots); a
    content_verification of hash_mismatch/missing_artifact pins verification_status
    to the same value and root_ancestors to []; missing_input is the empty-graph,
    all-zero-lineage form.
    """
    ents = list(entities or [])
    acts = list(activities or [])
    eds = list(edges or [])
    if content_verification in ("hash_mismatch", "missing_artifact"):
        verification_status = content_verification
    if topology_status == "missing_input":
        verification_status = "missing_input"
        content_verification = "unchecked"
        root_ancestors = []
        ents, acts, eds = [], [], []
    if root_ancestors is None:
        ent_by = {str(e.get("id")): e for e in ents if isinstance(e, dict) and "id" in e}
        parents, _eb, _sl, _uba, _gba = _parents_map(ents, acts, eds)
        root_ancestors = sorted(eid for eid in ent_by
                                if not _has_entity_ancestor(eid, ent_by, parents))
    if content_verification in ("hash_mismatch", "missing_artifact"):
        root_ancestors = []
    if topology_status in ("cycle_detected", "broken_chain"):
        # the real validator requires empty roots/steps and pinned statuses here
        verification_status = topology_status
        content_verification = "unchecked"
        root_ancestors = []
    doc = {
        "protocol": LINEAGE_PROTOCOL,
        "receipt_id": "",
        "lineage_digest": "",
        "receipt_digest": "",
        "timestamp": timestamp,
        "target_id": str(target_id),
        "verification_status": verification_status,
        "topology_status": topology_status,
        "content_verification": content_verification,
        "error_detail": error_detail,
        "root_ancestors": sorted(str(x) for x in root_ancestors),
        "entities": ents,
        "activities": acts,
        "edges": eds,
        "trace_steps": [],
    }
    # trace steps cover every activity and must match used/generated edges
    steps = []
    for i, a in enumerate(sorted(acts, key=lambda x: str(x.get("id"))), 1):
        aid = str(a.get("id"))
        ins = sorted(str(e.get("target_id")) for e in eds
                     if str(e.get("type")) == "used" and str(e.get("source_id")) == aid)
        outs = sorted(str(e.get("target_id")) for e in eds
                     if str(e.get("type")) == "generated" and str(e.get("source_id")) == aid)
        steps.append({"step_number": i, "activity_id": aid, "inputs": ins, "outputs": outs})
    if topology_status in ("cycle_detected", "broken_chain"):
        steps = []
    doc["trace_steps"] = steps
    pay = _lineage_payload(doc)
    doc["lineage_digest"] = sha256_hex(canon(pay))
    if (topology_status == "missing_input" and not ents and not acts and not eds
            and not steps):
        doc["lineage_digest"] = "0" * 64
    base = {
        "lineage_digest": doc["lineage_digest"],
        "target_id": doc["target_id"],
        "verification_status": doc["verification_status"],
        "topology_status": doc["topology_status"],
        "content_verification": doc["content_verification"],
        "error_detail": doc["error_detail"],
        "check_on_disk_hashes": False,
    }
    doc["receipt_digest"] = sha256_hex(canon(base))
    doc["receipt_id"] = "rec-" + doc["receipt_digest"][:32]
    return doc


def verify_lineage_receipt(doc):
    """Return (ok, errors).

    Mirrors academic_research_kernel._state_validators.validate_lineage_receipt_semantics:
    schema (closed objects/enums/required), dual digests, the all-zero missing_input
    form, topology consistency (cycle_detected/broken_chain vs valid_dag), trace_steps
    coverage and per-step edge agreement, root_ancestors recomputation, and
    fully_verified sha256 completeness. Returns (ok, errors)."""
    errs = []
    if not isinstance(doc, dict):
        return False, ["lineage receipt must be an object"]
    errs += _schema_errors(doc)
    if errs:
        return False, errs

    ents = list(doc.get("entities") or [])
    acts = list(doc.get("activities") or [])
    eds = list(doc.get("edges") or [])
    ts_steps = list(doc.get("trace_steps") or [])
    ent_by, act_by = {}, {}
    for i, e in enumerate(ents):
        if not isinstance(e, dict) or "id" not in e:
            errs.append("entities[%d] missing id" % i)
            continue
        if e["id"] in ent_by:
            errs.append("duplicate entity id %r" % e["id"])
        ent_by[e["id"]] = e
    for i, a in enumerate(acts):
        if not isinstance(a, dict) or "id" not in a:
            errs.append("activities[%d] missing id" % i)
            continue
        if a["id"] in act_by or a["id"] in ent_by:
            errs.append("duplicate/activity-colliding id %r" % a["id"])
        act_by[a["id"]] = a
    if errs:
        return False, errs

    # canonical closure digest (missing_input uses the all-zero sentinel form)
    pay = _lineage_payload(doc)
    recomputed_lineage = sha256_hex(canon(pay))
    declared_lineage = str(doc.get("lineage_digest") or "").lower()
    missing_input_form = (
        declared_lineage == "0" * 64
        and doc["verification_status"] == "missing_input"
        and doc["topology_status"] == "missing_input"
        and doc["content_verification"] == "unchecked"
        and not doc["root_ancestors"] and not ents and not acts and not eds and not ts_steps
    )
    exp_lineage = declared_lineage if missing_input_form else recomputed_lineage
    if declared_lineage != exp_lineage:
        errs.append("Lineage digest mismatch: declared %r, recomputed %r" % (declared_lineage, exp_lineage))
    if doc.get("content_digest") is not None and str(doc["content_digest"]).lower() != exp_lineage:
        errs.append("Lineage content_digest alias disagrees with lineage_digest")

    receipt_base = {
        "lineage_digest": exp_lineage,
        "target_id": str(doc["target_id"]),
        "verification_status": doc["verification_status"],
        "topology_status": doc["topology_status"],
        "content_verification": doc["content_verification"],
        "error_detail": str(doc.get("error_detail") or ""),
    }
    modes = {m: sha256_hex(canon(dict(receipt_base, check_on_disk_hashes=m)))
             for m in (False, True)}
    declared_receipt = str(doc.get("receipt_digest") or "").lower()
    if declared_receipt not in modes.values():
        errs.append("Lineage receipt_digest does not match canonical verification metadata digest")
    if doc.get("receipt_id") != "rec-" + declared_receipt[:32]:
        errs.append("Lineage receipt_id != expected 'rec-<first32(receipt_digest)>'")

    t = str(doc["target_id"])
    if doc["topology_status"] != "missing_input" and t not in ent_by:
        errs.append("Lineage target_id %r missing from entities while topology_status=%r" % (t, doc["topology_status"]))
        return False, errs

    if doc["topology_status"] == "missing_input":
        if (doc["verification_status"] != "missing_input"
                or doc["content_verification"] != "unchecked"
                or doc["root_ancestors"] or ts_steps):
            errs.append("missing_input topology requires verification_status='missing_input', content_verification='unchecked', and empty roots/steps")
        return (not errs), errs

    # endpoints, parent map, per-activity used/generated sets
    parents = {}
    endpoint_broken = False
    self_loop = False
    used_by_act, gen_by_act = {}, {}
    for e in eds:
        et = str(e.get("type", ""))
        src = str(e.get("source_id", ""))
        tgt = str(e.get("target_id", ""))
        if et == "used":
            if src not in act_by or tgt not in ent_by:
                endpoint_broken = True
            else:
                parents.setdefault(src, set()).add(tgt)
                used_by_act.setdefault(src, set()).add(tgt)
        elif et == "generated":
            if src not in act_by or tgt not in ent_by:
                endpoint_broken = True
            else:
                parents.setdefault(tgt, set()).add(src)
                gen_by_act.setdefault(src, set()).add(tgt)
        elif et == "derived_from":
            if src not in ent_by or tgt not in ent_by:
                endpoint_broken = True
            elif src == tgt:
                self_loop = True
            else:
                parents.setdefault(src, set()).add(tgt)
            aid = e.get("activity_id")
            if aid:
                if str(aid) not in act_by:
                    endpoint_broken = True
                else:
                    parents.setdefault(src, set()).add(str(aid))
    for aid, a in act_by.items():
        sid = a.get("script_id")
        if sid:
            if str(sid) not in ent_by or ent_by[str(sid)].get("type") != "code_file":
                endpoint_broken = True
            else:
                parents.setdefault(aid, set()).add(str(sid))

    # global cycle detection over every declared node (incl. disconnected components)
    color = dict((n, 0) for n in set(ent_by) | set(act_by))
    has_cycle = self_loop
    for start in sorted(color):
        if has_cycle:
            break
        if color[start] != 0:
            continue
        stack = [(start, iter(sorted(parents.get(start, ()))))]
        color[start] = 1
        while stack and not has_cycle:
            node, it = stack[-1]
            advanced = False
            for nxt in it:
                if color[nxt] == 1:
                    has_cycle = True
                    break
                if color[nxt] == 0:
                    color[nxt] = 1
                    stack.append((nxt, iter(sorted(parents.get(nxt, ())))))
                    advanced = True
                    break
            if not advanced:
                color[node] = 2
                stack.pop()

    if doc["topology_status"] != "valid_dag":
        t_status = doc["topology_status"]
        if t_status == "cycle_detected" and not has_cycle:
            errs.append("Lineage declares topology_status='cycle_detected' on an acyclic graph")
        elif t_status == "broken_chain" and not endpoint_broken:
            errs.append("Lineage declares topology_status='broken_chain' without broken references")
        if doc["verification_status"] != t_status:
            errs.append("Invalid lineage topology %r requires verification_status=%r, got %r" % (t_status, t_status, doc["verification_status"]))
        if doc["content_verification"] != "unchecked":
            errs.append("Invalid lineage topology %r requires content_verification='unchecked', got %r" % (t_status, doc["content_verification"]))
        if doc["root_ancestors"] or ts_steps:
            errs.append("Invalid lineage topology %r must have empty root_ancestors and trace_steps" % t_status)
    else:
        if endpoint_broken:
            errs.append("Lineage declares topology_status='valid_dag' despite broken entity/activity references")
        if has_cycle:
            errs.append("Lineage declares topology_status='valid_dag' despite cycle in lineage graph")
        # reachable closure from the target
        seen = {t}
        stack = [t]
        while stack:
            n = stack.pop()
            for p in parents.get(n, ()):
                if p not in seen:
                    seen.add(p)
                    stack.append(p)
        all_nodes = set(ent_by) | set(act_by)
        if all_nodes - seen:
            errs.append("Lineage declares disconnected nodes outside target closure: %s" % sorted(all_nodes - seen))
        seen_ts = set()
        for idx, ts in enumerate(ts_steps, 1):
            if not isinstance(ts, dict):
                errs.append("trace_steps[%d] must be an object" % (idx - 1))
                continue
            sn = ts.get("step_number")
            ts_aid = str(ts.get("activity_id") or "")
            inps = list(ts.get("inputs") or [])
            outs = list(ts.get("outputs") or [])
            if type(sn) is not int or sn != idx:
                errs.append("trace_steps[%d] step_number %r != expected %d" % (idx - 1, sn, idx))
            if ts_aid not in act_by or ts_aid in seen_ts:
                errs.append("trace_steps[%d] references unknown or duplicate activity_id %r" % (idx - 1, ts_aid))
                continue
            seen_ts.add(ts_aid)
            if any(x not in ent_by for x in inps) or any(x not in ent_by for x in outs):
                errs.append("trace_steps[%d] inputs/outputs reference unknown entity" % (idx - 1))
            if sorted(inps) != sorted(used_by_act.get(ts_aid, ())):
                errs.append("trace_steps[%d] inputs mismatch used edges for %r" % (idx - 1, ts_aid))
            if sorted(outs) != sorted(gen_by_act.get(ts_aid, ())):
                errs.append("trace_steps[%d] outputs mismatch generated edges for %r" % (idx - 1, ts_aid))
        if act_by and seen_ts != set(act_by):
            errs.append("Lineage valid_dag trace_steps must cover every declared activity")
        c_status = doc["content_verification"]
        v_status = doc["verification_status"]
        if c_status == "hash_mismatch" and v_status != "hash_mismatch":
            errs.append("content_verification='hash_mismatch' requires verification_status='hash_mismatch', got %r" % v_status)
        if c_status == "missing_artifact" and v_status != "missing_artifact":
            errs.append("content_verification='missing_artifact' requires verification_status='missing_artifact', got %r" % v_status)
        if v_status == "intact" and c_status != "fully_verified":
            errs.append("Lineage declares verification_status='intact' with incompatible content_verification=%r" % c_status)
        if c_status == "fully_verified" and v_status != "intact":
            errs.append("Lineage declares content_verification='fully_verified' with incompatible verification_status=%r" % v_status)
        if not errs:
            def _has_up_ent(en):
                seen_q = set()
                q = list(parents.get(en, ()))
                while q:
                    u = q.pop()
                    if u in seen_q:
                        continue
                    seen_q.add(u)
                    if u in ent_by and u != en:
                        return True
                    q.extend(parents.get(u, ()))
                return False

            closure_ents = sorted(n for n in seen if n in ent_by)
            exp_roots = [] if c_status in ("hash_mismatch", "missing_artifact") else sorted(
                n for n in closure_ents if not _has_up_ent(n))
            if list(doc["root_ancestors"]) != exp_roots:
                errs.append("Lineage root_ancestors mismatch: declared %r, expected %r" % (doc["root_ancestors"], exp_roots))
            ents_with_sha = [n for n in closure_ents if ent_by[n].get("sha256")]
            if c_status == "fully_verified" and (not closure_ents or len(ents_with_sha) != len(closure_ents)):
                errs.append("Lineage declares content_verification='fully_verified' without sha256 on all closure entities")
    return (not errs), errs


# --------------------------------------------------------------------------- #
# claim records and CEG validation
# --------------------------------------------------------------------------- #
def make_claim(claim_id, text, refs=None, speaker="", turn_index=0, note=""):
    return {"id": str(claim_id), "text": str(text), "refs": list(refs or []),
            "speaker": str(speaker), "turn_index": int(turn_index), "note": str(note)}


def _ref_problems(ref, receipts, artifacts=None):
    if not isinstance(ref, dict):
        return ["reference is not an object"]
    kind = ref.get("kind")
    if kind == "lineage":
        if ref.get("schema_version") != LINEAGE_PROTOCOL:
            return ["lineage ref requires schema_version='lineage-receipt-1.0'"]
        rid = ref.get("receipt_id")
        rdig = str(ref.get("receipt_digest") or "").lower()
        if not rid or not _hex64(rdig):
            return ["lineage ref missing receipt_id/receipt_digest"]
        doc = receipts.get(rid)
        if doc is None:
            return ["lineage receipt %s not in ledger" % rid]
        if str(doc.get("receipt_digest", "")).lower() != rdig:
            return ["lineage receipt digest mismatch for %s" % rid]
        ok, errs = verify_lineage_receipt(doc)
        if not ok:
            return ["lineage receipt %s failed verification: %s" % (rid, "; ".join(errs[:3]))]
        if doc.get("verification_status") in ("broken_chain", "hash_mismatch",
                                             "missing_artifact", "cycle_detected"):
            return ["lineage receipt %s has status %s" % (rid, doc.get("verification_status"))]
        if doc.get("topology_status") in ("broken_chain", "cycle_detected"):
            return ["lineage receipt %s has topology %s" % (rid, doc.get("topology_status"))]
        return []
    if kind == "academic_evidence":
        cdig = str(ref.get("claim_digest") or "").lower()
        psha = str(ref.get("payload_sha256") or "").lower()
        if not _hex64(cdig) or not _hex64(psha):
            return ["academic_evidence ref needs 64-hex claim_digest and payload_sha256"]
        # payload must be a registered artifact whose content hashes to psha and
        # which carries the claim digest in its text/metadata
        art = None
        for p in (artifacts if artifacts is not None else _ARTIFACT_LOOKUP.get("all", [])):
            if p.get("sha256") == psha:
                art = p
                break
        if art is None:
            return ["academic_evidence payload %s... not a registered artifact" % psha[:12]]
        if cdig not in str(art.get("text", "")) and cdig not in canon(art).lower():
            return ["academic_evidence claim_digest %s... not bound to payload" % cdig[:12]]
        return []
    return ["unknown reference kind %r" % (kind,)]


_ARTIFACT_LOOKUP = {"all": []}


def check_ceg(claims, receipts, artifacts=None):
    """Validate a claim-evidence graph.

    Mirrors the referential/digest rules of validate_ceg_semantics: unique claim ids,
    every reference must resolve to a real receipt/artifact with a matching digest,
    and referenced lineage receipts must themselves verify intact. Claims without
    references are reported as orphans (unsupported), not as silent passes.
    """
    if artifacts is not None:
        _ARTIFACT_LOOKUP["all"] = artifacts
    errors = []
    orphans = []
    seen = set()
    n_refs = 0
    for c in claims:
        if not isinstance(c, dict) or "id" not in c:
            errors.append("claim missing id")
            continue
        cid = str(c["id"])
        if cid in seen:
            errors.append("duplicate claim id %r" % cid)
        seen.add(cid)
        refs = c.get("refs") or []
        if not refs:
            orphans.append(cid)
            continue
        for ref in refs:
            n_refs += 1
            for e in _ref_problems(ref, receipts, artifacts):
                errors.append("%s: %s" % (cid, e))
    return {"valid": not errors, "errors": errors, "orphans": orphans,
            "n_claims": len(claims), "n_refs": n_refs}


# --------------------------------------------------------------------------- #
# audit receipts (SHA-bound envelopes, chained)
# --------------------------------------------------------------------------- #
def make_audit_receipt(action, counts=None, result="ok", errors=None, *,
                      ledger=None, prev_receipt=None, timestamp=""):
    body = {
        "protocol": AUDIT_PROTOCOL,
        "action": str(action),
        "tool": "ark-port-1.0",
        "ledger": str(ledger or ""),
        "counts": counts or {},
        "result": str(result),
        "errors": list(errors or []),
        "prev_receipt": prev_receipt,
        "timestamp": timestamp,
    }
    rdig = sha256_hex(canon(body))
    doc = dict(body)
    doc["receipt_digest"] = rdig
    doc["receipt_id"] = "rec-" + rdig[:32]
    return doc


def verify_audit_receipt(doc, prev=None):
    errs = []
    if not isinstance(doc, dict):
        return False, ["not an object"]
    body = dict(doc)
    rd = body.pop("receipt_digest", None)
    body.pop("receipt_id", None)
    if not _hex64(rd):
        return False, ["bad receipt_digest"]
    if sha256_hex(canon(body)) != rd:
        errs.append("receipt digest mismatch")
    if doc.get("receipt_id") != "rec-" + rd[:32]:
        errs.append("receipt_id mismatch")
    if prev is not None and doc.get("prev_receipt") != prev:
        errs.append("prev_receipt mismatch")
    return (not errs), errs