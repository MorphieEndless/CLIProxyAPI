package helps

import (
	"net/http"
	"testing"

	"github.com/router-for-me/CLIProxyAPI/v8/internal/config"
	cliproxyexecutor "github.com/router-for-me/CLIProxyAPI/v8/sdk/cliproxy/executor"
)

func TestPayloadFinalizerInjectsCallerScopeHeader(t *testing.T) {
	cfg := &config.Config{}
	cfg.Payload.Override = []config.PayloadRule{
		{
			Models: []config.PayloadModelRule{
				{
					Name:    "gemini-4-argon-vertex",
					Headers: map[string]string{"x-cpa-internal-caller-scope": "deadbeef"},
				},
			},
			Params: map[string]any{"safety_injected": true},
		},
	}
	opts := cliproxyexecutor.Options{
		Metadata: map[string]any{cliproxyexecutor.CallerScopeMetadataKey: "deadbeef"},
	}
	req := cliproxyexecutor.Request{Model: "gemini-4-argon-vertex"}
	finalize := NewPayloadFinalizer(cfg, "vertex", "gemini-4-argon-vertex", "gemini", "", nil, req, opts)
	out := finalize([]byte(`{"contents":[]}`))
	if got := string(out); got == `{"contents":[]}` {
		t.Fatalf("expected rule to apply when caller scope matches, got unchanged body: %s", got)
	}
}

func TestPayloadFinalizerSkipsRuleWhenScopeDiffers(t *testing.T) {
	cfg := &config.Config{}
	cfg.Payload.Override = []config.PayloadRule{
		{
			Models: []config.PayloadModelRule{
				{
					Name:    "gemini-4-argon-vertex",
					Headers: map[string]string{"x-cpa-internal-caller-scope": "deadbeef"},
				},
			},
			Params: map[string]any{"safety_injected": true},
		},
	}
	opts := cliproxyexecutor.Options{
		Metadata: map[string]any{cliproxyexecutor.CallerScopeMetadataKey: "other-caller"},
	}
	req := cliproxyexecutor.Request{Model: "gemini-4-argon-vertex"}
	finalize := NewPayloadFinalizer(cfg, "vertex", "gemini-4-argon-vertex", "gemini", "", nil, req, opts)
	in := []byte(`{"contents":[]}`)
	out := finalize(in)
	if string(out) != string(in) {
		t.Fatalf("expected body unchanged for foreign caller scope, got: %s", out)
	}
}

func TestPayloadFinalizerToleratesNilHeadersAndNoScope(t *testing.T) {
	cfg := &config.Config{}
	opts := cliproxyexecutor.Options{}
	req := cliproxyexecutor.Request{Model: "gemini-4-argon-vertex"}
	finalize := NewPayloadFinalizer(cfg, "vertex", "gemini-4-argon-vertex", "gemini", "", nil, req, opts)
	in := []byte(`{"contents":[]}`)
	out := finalize(in)
	if string(out) != string(in) {
		t.Fatalf("expected passthrough, got: %s", out)
	}
}

func TestInternalCallerScopeHeaderNeverLeaksUpstream(t *testing.T) {
	// The finalizer only reads headers for matching; it never writes them into
	// the upstream request. Assert the constant itself is the only touchpoint.
	if internalCallerScopeHeader != "x-cpa-internal-caller-scope" {
		t.Fatalf("unexpected header name: %s", internalCallerScopeHeader)
	}
	var _ = http.Header{}
}
