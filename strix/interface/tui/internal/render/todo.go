package render

import (
	"github.com/usestrix/strix/tui/internal/theme"
	"strings"

	"github.com/charmbracelet/lipgloss"
)

// ---------------------------------------------------------------------------
// Todos (todo_renderer.py)
// ---------------------------------------------------------------------------

var todoMarkers = map[string]string{"pending": "[ ]", "in_progress": "[~]", "done": "[•]"}

var todoTitles = map[string]struct {
	title   string
	color   lipgloss.AdaptiveColor
	loading string
	errMsg  string
}{
	"create_todo":       {"Todo", theme.Primary, "Creating...", "Failed to create todo"},
	"list_todos":        {"Todos", theme.Primary, "Loading...", "Unable to list todos"},
	"update_todo":       {"Todo Updated", theme.Primary, "Updating...", "Failed to update todo"},
	"mark_todo_done":    {"Todo Completed", theme.Primary, "Marking done...", "Failed to mark todo done"},
	"mark_todo_pending": {"Todo Reopened", theme.Medium, "Reopening...", "Failed to reopen todo"},
	"delete_todo":       {"Todo Removed", theme.Muted, "Removing...", "Failed to remove todo"},
}

func renderTodo(name string, result any) string {
	meta := todoTitles[name]
	var b strings.Builder
	b.WriteString("📋 " + Bold(meta.color).Render(meta.title))
	if s, ok := result.(string); ok && strings.TrimSpace(s) != "" {
		b.WriteString("\n  " + Dim().Render(strings.TrimSpace(s)))
		return b.String()
	}
	if m, ok := result.(map[string]any); ok {
		if truthy(m["success"]) {
			formatTodoLines(&b, m)
		} else {
			errMsg := StringValue(m["error"])
			if errMsg == "" {
				errMsg = meta.errMsg
			}
			b.WriteString("\n  " + Col(theme.Critical).Render(errMsg))
		}
	} else {
		b.WriteString("\n  " + Dim().Render(meta.loading))
	}
	return b.String()
}

func formatTodoLines(b *strings.Builder, result map[string]any) {
	todos, ok := result["todos"].([]any)
	if !ok || len(todos) == 0 {
		b.WriteString("\n  " + Dim().Render("No todos"))
		return
	}
	for _, t := range todos {
		todo, _ := t.(map[string]any)
		status := StringValue(todo["status"])
		marker := todoMarkers[status]
		if marker == "" {
			marker = todoMarkers["pending"]
		}
		title := strings.TrimSpace(StringValue(todo["title"]))
		if title == "" {
			title = "(untitled)"
		}
		b.WriteString("\n  " + marker + " ")
		switch status {
		case "done":
			b.WriteString(Dim().Strikethrough(true).Render(title))
		case "in_progress":
			b.WriteString(lipgloss.NewStyle().Italic(true).Render(title))
		default:
			b.WriteString(title)
		}
	}
}
