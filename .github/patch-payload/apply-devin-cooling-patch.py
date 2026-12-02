#!/usr/bin/env python3
"""Idempotently apply Devin model-level-cooling patch (PR #7495 adapted to v8.1.8)."""
import pathlib
import sys


def replace_once(path: pathlib.Path, old: str, new: str, marker: str) -> None:
    text = path.read_text(encoding="utf-8")
    if marker in text:
        print(f"{path} already patched ({marker}).")
        return
    count = text.count(old)
    assert count == 1, f"{path}: expected 1 match for snippet, found {count}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"Patched {path} ({marker}).")


def patch_config_types() -> None:
    p = pathlib.Path("internal/config/config_types.go")
    old = (
        "\t// SensitivePatternsReplace defines ordered Go RE2 regex replacement rules for system prompts.\n"
        "\tSensitivePatternsReplace []SensitivePatternRule `yaml:\"sensitive-patterns-replace,omitempty\" json:\"sensitive-patterns-replace,omitempty\"`\n"
        "}"
    )
    new = (
        "\t// SensitivePatternsReplace defines ordered Go RE2 regex replacement rules for system prompts.\n"
        "\tSensitivePatternsReplace []SensitivePatternRule `yaml:\"sensitive-patterns-replace,omitempty\" json:\"sensitive-patterns-replace,omitempty\"`\n\n"
        "\t// ModelLevelCooling scopes Devin daily/weekly usage quota cooldowns to the requested model\n"
        "\t// rather than cooling down the entire credential. Devin keeps serving unmetered models\n"
        "\t// after the usage quota is exhausted, so a credential-wide cooldown also blocks models\n"
        "\t// that would still answer.\n"
        "\tModelLevelCooling bool `yaml:\"model-level-cooling,omitempty\" json:\"model-level-cooling,omitempty\"`\n"
        "}"
    )
    replace_once(p, old, new, "ModelLevelCooling scopes Devin daily/weekly usage quota cooldowns")


def patch_clone_test() -> None:
    p = pathlib.Path("internal/config/clone_test.go")
    text = p.read_text(encoding="utf-8")
    marker = "TestV8Validate_DevinModelLevelCooling"
    if marker in text:
        print(f"{p} already patched ({marker}).")
        return
    addition = (
        "\nfunc TestV8Validate_DevinModelLevelCooling(t *testing.T) {\n"
        "\tv8YAML := []byte(`config-version: 8\n"
        "oauth:\n"
        "  providers:\n"
        "    devin:\n"
        "      model-level-cooling: true\n"
        "`)\n"
        "\tif err := ValidateV8Config(v8YAML); err != nil {\n"
        "\t\tt.Fatalf(\"ValidateV8Config() error = %v\", err)\n"
        "\t}\n"
        "\tcfg, errParse := ParseConfigBytes(v8YAML)\n"
        "\tif errParse != nil {\n"
        "\t\tt.Fatalf(\"ParseConfigBytes() error = %v\", errParse)\n"
        "\t}\n"
        "\tif !cfg.Devin.ModelLevelCooling {\n"
        "\t\tt.Fatal(\"Devin.ModelLevelCooling = false, want true\")\n"
        "\t}\n\n"
        "\tcfgDefault, errDefault := ParseConfigBytes([]byte(\"config-version: 8\\n\"))\n"
        "\tif errDefault != nil {\n"
        "\t\tt.Fatalf(\"ParseConfigBytes() error = %v\", errDefault)\n"
        "\t}\n"
        "\tif cfgDefault.Devin.ModelLevelCooling {\n"
        "\t\tt.Fatal(\"Devin.ModelLevelCooling defaults to true, want false\")\n"
        "\t}\n"
        "}\n"
    )
    p.write_text(text.rstrip() + "\n" + addition, encoding="utf-8")
    print(f"Patched {p} ({marker}).")


def patch_devin_executor() -> None:
    p = pathlib.Path("internal/runtime/executor/devin_executor.go")
    text = p.read_text(encoding="utf-8")
    if "func (e *DevinExecutor) modelScopedQuotaError(" in text:
        print(f"{p} already patched.")
        return

    old_exec_http = "\t\treturn resp, newDevinStatusErrorForAuth(httpResp.StatusCode, httpResp.Header, errData, auth)"
    new_exec_http = "\t\treturn resp, e.modelScopedQuotaError(newDevinStatusErrorForAuth(httpResp.StatusCode, httpResp.Header, errData, auth))"
    assert text.count(old_exec_http) == 1, f"exec_http count={text.count(old_exec_http)}"
    text = text.replace(old_exec_http, new_exec_http, 1)

    old_consume = "\tinteractionsJSON, respLog, errConsume := consumeDevinFramesToInteractionsForAuth(httpResp.Body, req.Model, chatModelUID, auth, helps.ApplyPatchOriginalRequest(req, opts))"
    new_consume = (
        "\tinteractionsJSON, respLog, errConsume := consumeDevinFramesToInteractionsForAuth(httpResp.Body, req.Model, chatModelUID, auth, helps.ApplyPatchOriginalRequest(req, opts))\n"
        "\tif quotaErr, ok := errConsume.(statusErr); ok {\n"
        "\t\terrConsume = e.modelScopedQuotaError(quotaErr)\n"
        "\t}"
    )
    assert text.count(old_consume) == 1, f"consume count={text.count(old_consume)}"
    text = text.replace(old_consume, new_consume, 1)

    old_stream_http = "\t\treturn nil, newDevinStatusErrorForAuth(httpResp.StatusCode, httpResp.Header, errData, auth)"
    new_stream_http = "\t\treturn nil, e.modelScopedQuotaError(newDevinStatusErrorForAuth(httpResp.StatusCode, httpResp.Header, errData, auth))"
    assert text.count(old_stream_http) == 1, f"stream_http count={text.count(old_stream_http)}"
    text = text.replace(old_stream_http, new_stream_http, 1)

    old_trailer = "\t\t\t\ttrailerErr := devinTrailerStatusError(code, errTrailer.Error(), auth)"
    new_trailer = "\t\t\t\ttrailerErr := e.modelScopedQuotaError(devinTrailerStatusError(code, errTrailer.Error(), auth))"
    assert text.count(old_trailer) == 1, f"trailer count={text.count(old_trailer)}"
    text = text.replace(old_trailer, new_trailer, 1)

    old_anchor = "func (e *DevinExecutor) getSensitiveWords() []string {"
    new_methods = (
        "func (e *DevinExecutor) modelLevelCooling() bool {\n"
        "\treturn e != nil && e.cfg != nil && e.cfg.Devin.ModelLevelCooling\n"
        "}\n\n"
        "// modelScopedQuotaError applies oauth.providers.devin.model-level-cooling to a\n"
        "// quota exhaustion error: the cooldown stays on the requested model, keeping its\n"
        "// reset-based RetryAfter, so models Devin does not meter remain selectable on\n"
        "// the same credential. Other errors are returned unchanged.\n"
        "func (e *DevinExecutor) modelScopedQuotaError(err statusErr) statusErr {\n"
        "\tif err.credentialScoped && e.modelLevelCooling() {\n"
        "\t\terr.credentialScoped = false\n"
        "\t}\n"
        "\treturn err\n"
        "}\n\n"
        "func (e *DevinExecutor) getSensitiveWords() []string {"
    )
    assert text.count(old_anchor) == 1, f"anchor count={text.count(old_anchor)}"
    text = text.replace(old_anchor, new_methods, 1)

    p.write_text(text, encoding="utf-8")
    print(f"Patched {p}.")


def patch_devin_test() -> None:
    p = pathlib.Path("internal/runtime/executor/devin_quota_cooldown_regression_test.go")
    text = p.read_text(encoding="utf-8")
    if "TestDevinModelScopedQuotaError" in text:
        print(f"{p} already patched.")
        return

    old_imp = '\t"github.com/router-for-me/CLIProxyAPI/v8/internal/runtime/executor/helps"'
    new_imp = (
        '\t"github.com/router-for-me/CLIProxyAPI/v8/internal/config"\n'
        '\t"github.com/router-for-me/CLIProxyAPI/v8/internal/runtime/executor/helps"'
    )
    assert text.count(old_imp) == 1, f"imp count={text.count(old_imp)}"
    text = text.replace(old_imp, new_imp, 1)

    old_helper = (
        "func devinStreamTrailerError(t *testing.T, auth *cliproxyauth.Auth, code, message string) error {\n"
        "\tt.Helper()\n"
        "\ttrailer := fmt.Sprintf(`{\"error\":{\"code\":%q,\"message\":%q}}`, code, message)\n"
        "\tvar buf bytes.Buffer\n"
        "\tbuf.Write(helps.WrapConnectEnvelopeWithFlag(helps.ConnectFlagEndStream, []byte(trailer)))\n\n"
        "\te := &DevinExecutor{}"
    )
    new_helper = (
        "// With oauth.providers.devin.model-level-cooling, quota exhaustion cools down\n"
        "// only the requested model, until the quota reset: Devin keeps serving the\n"
        "// models it does not meter, so they must stay selectable.\n"
        "func TestDevinQuotaExhaustedError_ModelLevelCoolingStaysModelScopedWithResetRetryAfter(t *testing.T) {\n"
        "\tnow := time.Now().UTC().Truncate(time.Second)\n"
        "\tauth := devinTestAuthWithQuotaResets(now.Add(24*time.Hour), now.Add(6*24*time.Hour))\n"
        "\te := &DevinExecutor{cfg: &config.Config{Devin: config.DevinConfig{ModelLevelCooling: true}}}\n\n"
        "\terr := devinStreamTrailerErrorWith(t, e, auth, \"failed_precondition\", \"Your weekly usage quota has been exhausted.\")\n\n"
        "\tse, ok := err.(statusErr)\n"
        "\tif !ok {\n"
        "\t\tt.Fatalf(\"stream error type = %T, want statusErr (err=%v)\", err, err)\n"
        "\t}\n"
        "\tif se.code != http.StatusTooManyRequests {\n"
        "\t\tt.Fatalf(\"code = %d, want 429\", se.code)\n"
        "\t}\n"
        "\tif se.IsCredentialScoped() {\n"
        "\t\tt.Fatalf(\"model-level cooling must keep quota exhaustion model-scoped, got credential-scoped: %+v\", se)\n"
        "\t}\n"
        "\tif se.RetryAfter() == nil {\n"
        "\t\tt.Fatal(\"model-scoped quota exhaustion must keep the reset-based RetryAfter, got nil\")\n"
        "\t}\n"
        "\twant := 6 * 24 * time.Hour\n"
        "\tif got := *se.RetryAfter(); got < want-time.Minute || got > want+time.Minute {\n"
        "\t\tt.Fatalf(\"RetryAfter = %v, want ~%v (weekly reset)\", got, want)\n"
        "\t}\n"
        "}\n\n"
        "func TestDevinModelScopedQuotaError(t *testing.T) {\n"
        "\tretryAfter := 3 * time.Hour\n"
        "\tquota := statusErr{code: http.StatusTooManyRequests, msg: \"Your daily usage quota has been exhausted.\", credentialScoped: true, retryAfter: &retryAfter}\n"
        "\ttransient := statusErr{code: http.StatusTooManyRequests, msg: \"resource exhausted\"}\n\n"
        "\toff := &DevinExecutor{cfg: &config.Config{}}\n"
        "\tif got := off.modelScopedQuotaError(quota); !got.IsCredentialScoped() {\n"
        "\t\tt.Fatal(\"default must keep quota exhaustion credential-scoped (issue #6690)\")\n"
        "\t}\n"
        "\tvar nilExecutor *DevinExecutor\n"
        "\tif got := nilExecutor.modelScopedQuotaError(quota); !got.IsCredentialScoped() {\n"
        "\t\tt.Fatal(\"nil executor must keep quota exhaustion credential-scoped\")\n"
        "\t}\n\n"
        "\ton := &DevinExecutor{cfg: &config.Config{Devin: config.DevinConfig{ModelLevelCooling: true}}}\n"
        "\tgot := on.modelScopedQuotaError(quota)\n"
        "\tif got.IsCredentialScoped() {\n"
        "\t\tt.Fatal(\"model-level cooling must clear the credential scope\")\n"
        "\t}\n"
        "\tif got.RetryAfter() == nil || *got.RetryAfter() != retryAfter {\n"
        "\t\tt.Fatalf(\"RetryAfter = %v, want %v\", got.RetryAfter(), retryAfter)\n"
        "\t}\n"
        "\tif got := on.modelScopedQuotaError(transient); got.IsCredentialScoped() || got.RetryAfter() != nil {\n"
        "\t\tt.Fatalf(\"a transient 429 must pass through unchanged, got %+v\", got)\n"
        "\t}\n"
        "}\n\n"
        "func devinStreamTrailerError(t *testing.T, auth *cliproxyauth.Auth, code, message string) error {\n"
        "\tt.Helper()\n"
        "\treturn devinStreamTrailerErrorWith(t, &DevinExecutor{}, auth, code, message)\n"
        "}\n\n"
        "func devinStreamTrailerErrorWith(t *testing.T, e *DevinExecutor, auth *cliproxyauth.Auth, code, message string) error {\n"
        "\tt.Helper()\n"
        "\ttrailer := fmt.Sprintf(`{\"error\":{\"code\":%q,\"message\":%q}}`, code, message)\n"
        "\tvar buf bytes.Buffer\n"
        "\tbuf.Write(helps.WrapConnectEnvelopeWithFlag(helps.ConnectFlagEndStream, []byte(trailer)))"
    )
    assert text.count(old_helper) == 1, f"helper count={text.count(old_helper)}"
    text = text.replace(old_helper, new_helper, 1)

    p.write_text(text, encoding="utf-8")
    print(f"Patched {p}.")


def patch_config_example() -> None:
    p = pathlib.Path("config.example.yaml")
    if not p.exists():
        return
    old = (
        "    # Devin provider behavior.\n"
        "    # devin:"
    )
    new = (
        "    # Devin provider behavior.\n"
        "    # devin:\n"
        "    #   # When true, scope daily/weekly usage quota cooldowns to the requested model rather than cooling\n"
        "    #   # down the entire credential. Devin keeps serving unmetered models after the quota is exhausted;\n"
        "    #   # each metered model still waits for the quota reset. Default: false\n"
        "    #   model-level-cooling: false"
    )
    replace_once(p, old, new, "Devin keeps serving unmetered models after the quota is exhausted")


def main() -> int:
    patch_config_types()
    patch_clone_test()
    patch_devin_executor()
    patch_devin_test()
    patch_config_example()
    return 0


if __name__ == "__main__":
    sys.exit(main())
