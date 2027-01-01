// Package theme is the one place the TUI's colors are defined. Each has a light
// and a dark value; the TUI runs on a black background, so it uses the dark one.
package theme

import (
	"fmt"
	"io"

	"github.com/charmbracelet/lipgloss"
)

// OSC 11 sets the terminal's default background and OSC 111 restores it. This
// colors the whole window, which styling each rendered cell would not.
const (
	blackBackground   = "\x1b]11;#000000\x07"
	restoreBackground = "\x1b]111\x07"
)

// UseBlackBackground turns the terminal black and selects the dark palette. Call
// the returned function on exit to give the terminal its own background back.
func UseBlackBackground(terminal io.Writer) (restore func()) {
	lipgloss.SetHasDarkBackground(true)
	fmt.Fprint(terminal, blackBackground)
	return func() { fmt.Fprint(terminal, restoreBackground) }
}

func pair(light, dark string) lipgloss.AdaptiveColor {
	return lipgloss.AdaptiveColor{Light: light, Dark: dark}
}

var (
	Fg          = pair("#17212b", "#e8eef4")
	Muted       = pair("#4b5b6b", "#b4c0cc")
	Subtle      = pair("#5b6c7e", "#98a7b6")
	Line        = pair("#c5d3df", "#3a4a5c")
	Primary     = pair("#0e7490", "#7dd3e8")
	OnPrimary   = pair("#ffffff", "#0b2b35")
	PrimarySoft = pair("#e0f4f8", "#203a46")
	Critical    = pair("#9d2a6e", "#f0a6d2") // also errors and destructive states
	High        = pair("#a8490a", "#ffb07a")
	Medium      = pair("#7d5a00", "#f2d06b") // also warnings
	Low         = pair("#2563b8", "#93c0ff")
	Success     = pair("#17724a", "#7fd8a8")
)

// Hex resolves a color for libraries that cannot adapt on their own.
func Hex(c lipgloss.AdaptiveColor) string {
	if lipgloss.HasDarkBackground() {
		return c.Dark
	}
	return c.Light
}
