// Package render turns chat and tool events into styled terminal output,
// with one file per tool renderer.
package render

import (
	"github.com/usestrix/strix/tui/internal/theme"
	"strings"

	"github.com/charmbracelet/lipgloss"
)

// Style helpers over the theme colors.
func Col(c lipgloss.AdaptiveColor) lipgloss.Style { return lipgloss.NewStyle().Foreground(c) }
func Dim() lipgloss.Style                         { return Col(theme.Subtle) }
func Bold(c lipgloss.AdaptiveColor) lipgloss.Style {
	return lipgloss.NewStyle().Bold(true).Foreground(c)
}

// severityColor maps a severity string to the report renderer's color.
func SeverityColor(sev string) lipgloss.AdaptiveColor {
	switch strings.ToLower(sev) {
	case "critical":
		return theme.Critical
	case "high":
		return theme.High
	case "medium":
		return theme.Medium
	case "low":
		return theme.Low
	case "info":
		return theme.Muted
	}
	return theme.Subtle
}

func CVSSColor(score float64) lipgloss.AdaptiveColor {
	switch {
	case score >= 9.0:
		return theme.Critical
	case score >= 7.0:
		return theme.High
	case score >= 4.0:
		return theme.Medium
	case score >= 0.1:
		return theme.Low
	}
	return theme.Subtle
}
