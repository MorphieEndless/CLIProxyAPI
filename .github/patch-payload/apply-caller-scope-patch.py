#!/usr/bin/env python3
"""Idempotent patch (upstream v8.1.8 layout): inject caller_scope as an internal
match-only header for payload rule evaluation in helps/payload_finalizer.go.

The header x-cpa-internal-caller-scope is ONLY used inside the payload
finalizer's rule matching (headers snapshot). It never leaves the process
and is never written into upstream requests.
"""
import sys

PATH = "internal/runtime/executor/helps/payload_finalizer.go"
MARKER = "internalCallerScopeHeader"

src = open(PATH, encoding="utf-8").read()

if MARKER in src:
    print("patch already applied, skipping")
    sys.exit(0)

# 1) add net/http to imports (strings is already imported upstream)
if '"net/http"' not in src:
    import_anchor = '\t"context"\n'
    import_replacement = '\t"context"\n\t"net/http"\n'
    if import_anchor not in src:
        print("FATAL: import anchor not found", file=sys.stderr)
        sys.exit(1)
    src = src.replace(import_anchor, import_replacement, 1)

# 2) inject caller scope header extraction after headers clone
inject_anchor = "\theaders := opts.Headers.Clone()\n"
inject_replacement = (
    "\theaders := opts.Headers.Clone()\n"
    "\tif headers == nil {\n"
    "\t\theaders = make(http.Header)\n"
    "\t}\n"
    "\tif callerScope := callerScopeString(opts.Metadata); callerScope != \"\" {\n"
    "\t\theaders.Set(internalCallerScopeHeader, callerScope)\n"
    "\t}\n"
)
if inject_anchor not in src:
    print("FATAL: inject anchor not found", file=sys.stderr)
    sys.exit(1)
src = src.replace(inject_anchor, inject_replacement, 1)

# 3) declare package-level helpers before newPayloadFinalizer
helper_anchor = "func newPayloadFinalizer("
helpers = (
    "// internalCallerScopeHeader is a match-only synthetic header carrying the\n"
    "// authenticated caller's irreversible scope hash. Payload rules may match on\n"
    "// it to apply per-caller overrides. It is never forwarded upstream.\n"
    "const internalCallerScopeHeader = \"x-cpa-internal-caller-scope\"\n\n"
    "func callerScopeString(metadata map[string]any) string {\n"
    "\tif metadata == nil {\n"
    "\t\treturn \"\"\n"
    "\t}\n"
    "\tvalue, _ := metadata[cliproxyexecutor.CallerScopeMetadataKey].(string)\n"
    "\treturn strings.TrimSpace(value)\n"
    "}\n\n"
    "func newPayloadFinalizer("
)
if helper_anchor not in src:
    print("FATAL: helper anchor not found", file=sys.stderr)
    sys.exit(1)
src = src.replace(helper_anchor, helpers, 1)

open(PATH, "w", encoding="utf-8").write(src)
print("patch applied")
