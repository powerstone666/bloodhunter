package theme

import (
	"strings"
	"testing"
)

func TestUseBlackBackgroundPaintsThenRestores(t *testing.T) {
	var terminal strings.Builder

	restore := UseBlackBackground(&terminal)
	if terminal.String() != blackBackground {
		t.Fatalf("expected black background sequence, got %q", terminal.String())
	}
	if Hex(Fg) != Fg.Dark {
		t.Fatalf("expected the dark palette, got %q", Hex(Fg))
	}

	restore()
	if !strings.HasSuffix(terminal.String(), restoreBackground) {
		t.Fatalf("expected restore sequence, got %q", terminal.String())
	}
}
